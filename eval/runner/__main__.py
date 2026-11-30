"""평가 실행기.

실행: python -m eval.runner --config C --split dev --reps 3 --out eval/results/2026-11-24-m3-dev-C
      python -m eval.runner --config C --scenario eval/scenarios/dev/SC-S1-01.yaml --out 결과폴더

- --config: 비교 구성 (등록된 구성만, agents/diagnosis/run.py의 KNOWLEDGE)
- --reps: 반복 횟수 (기본 1). 결과는 <out>/r1 ... rN에 쓴다
- --out: eval/results 아래 폴더만 받는다
- --resume: 결과 폴더에 이미 있는 시나리오를 건너뛴다. 커밋, 구성, 프롬프트, 시드가 같아야 한다
- --allow-dirty: 커밋하지 않은 변경이 있어도 돌린다. 결과에 git_dirty: true가 남는다. --resume과 함께 쓸 수 없다
- 개발용 그래프에 적재한 시드가 지금 시드 파일과 다르면 돌리지 않는다 (python -m ontology.load로 다시 적재)
- --cext-from: 구성 C-ext의 추출 결과 폴더. 반복 N은 추출 반복 rN의 후보로 만든 그래프로 진단한다 (M4 PR 6 결정 1).
  그래프는 반복을 시작할 때 C-ext DB(NEO4J_EXT_URI, 7689)에 다시 적재한다. 개발용 DB는 건드리지 않는다
- --split: 그 세트에서 --org 조직 설정의 시나리오만 돈다. test 세트에는 가상 회사 B의 T7이 섞여 있어 조직마다 따로 돌린다
- --allow-test: test 세트는 최종 실행(M8)에만 쓴다 (4단계 4-2). 이 옵션 없이는 막는다. 결과를 본 뒤 프롬프트나 코드를
  고쳐 다시 돌리지 않는다. 중간에 끊기면 같은 커밋에서 --resume으로 잇는다 (M8 계획, 사용자 결정)
- --rank-scoring: 원인 점수에 넣는 요소 (both, prior, change, none). R4 제거 실험이다 (4단계 6장)
- --models: 모델 파일럿 설정 (eval/pilot/models.yaml의 sonnet, routing). 작업별 모델만 바꾼다 (4단계 2-3)
  두 옵션은 구성 C의 dev 실행에만 쓴다. test는 본 실험 4개 구성에만 쓴다 (M8 계획 결정 1)
실행 전에 비용 승인 지점(CLAUDE.md 5장)을 확인한다.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

import yaml

from agents.diagnosis.prompts import PROMPT_VERSION
from agents.diagnosis.run import EXT_CONFIGS, KNOWLEDGE, SEARCH_CONFIGS, _b_settings, prompt_uses, run_scenario
from common.models import LLM, make_anthropic_client
from common.packages import PackageError, load_package
from common.tracing import Tracer
from eval.pilot import pilot_model_config, preset_names
from eval.runner.runner import (
    ROOT,
    RunnerError,
    check_split,
    check_out_dir,
    git_state,
    plan,
    run_all,
)
from eval.labels import scenario_org
from eval.validate import load_scenarios
from mcp_servers.ontology_query.queries import SCORINGS
from ontology import cext
from ontology.db import get_driver
from ontology.load import loaded_seed
from ontology.seed import load_seed, seed_hash


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="진단 에이전트 평가 실행기")
    parser.add_argument("--config", required=True, choices=sorted(KNOWLEDGE), help="비교 구성")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--scenario", nargs="+", help="시나리오 파일")
    target.add_argument("--split", choices=["dev", "test"], help="이 세트의 시나리오 전체")
    parser.add_argument("--reps", type=int, default=1, help="반복 횟수 (기본 1)")
    parser.add_argument("--out", required=True, help="결과 폴더")
    parser.add_argument("--org", default="org-a")
    parser.add_argument("--resume", action="store_true", help="결과가 있는 시나리오는 건너뛴다")
    parser.add_argument("--allow-dirty", action="store_true", help="커밋하지 않은 변경이 있어도 돌린다")
    parser.add_argument("--cext-from", help="구성 C-ext의 추출 결과 폴더 (eval/results 아래)")
    parser.add_argument("--allow-test", action="store_true", help="test 세트 실행 (M8 최종 실행에서만)")
    parser.add_argument("--rank-scoring", default="both", choices=list(SCORINGS),
                        help="원인 점수에 넣는 요소 (R4 제거 실험, 구성 C와 dev에서만)")
    parser.add_argument("--models", choices=preset_names(), help="모델 파일럿 설정 (구성 C와 dev에서만)")
    args = parser.parse_args(argv)
    if (args.rank_scoring != "both" or args.models) and (args.config != "C" or args.split == "test"):
        # 부가 실험은 구성 C, dev로만 한다 (4단계 2-3, 6장, M8 계획 결정 1). test는 본 실험 4개 구성에만 쓴다
        parser.error("--rank-scoring과 --models는 구성 C의 dev 실행에만 쓴다")
    if (args.config in EXT_CONFIGS) != bool(args.cext_from):
        parser.error("--cext-from은 구성 C-ext에만, C-ext에는 반드시 준다")
    if args.split == "test" and not args.allow_test:
        # test 세트는 최종 실행(M8)에만 쓴다 (4단계 4-2). 실수로 돌리지 않게 막는다
        parser.error("test 세트는 최종 실행에서만 쓴다. 최종 실행이면 --allow-test를 준다")
    return args


def prepare(args: argparse.Namespace):
    """LLM을 부르기 전에 할 수 있는 확인을 모두 한다. 돌릴 목록과 Git 상태를 돌려준다."""
    if args.scenario:
        paths = [Path(p) for p in args.scenario]
    else:
        # 세트 전체를 줄 때는 이 조직 설정의 시나리오만 고른다. test 세트에는 가상 회사 B의 T7이 섞여 있고,
        # 한 번의 실행은 한 조직의 시드와 배포 패키지로 돈다 (M6, M8 준비)
        load_scenarios(args.split)  # 형식이 틀린 파일이 있으면 여기서 멈춘다
        paths = [p for p in sorted((ROOT / "eval" / "scenarios" / args.split).glob("*.yaml"))
                 if scenario_org(yaml.safe_load(p.read_text(encoding="utf-8"))) == args.org]
        if not paths:
            raise RunnerError(f"{args.split} 세트에 조직 설정 {args.org}의 시나리오가 없다")
    split = check_split(paths, allow_test=args.allow_test)
    check_orgs(paths, args.org)
    out = Path(args.out)
    check_out_dir(out)
    if args.resume and args.allow_dirty:
        # 같은 커밋 위의 다른 미커밋 코드로 이어 돌리면 한 폴더에 섞여도 조건이 같아 보인다 (M3 점검 2)
        raise RunnerError("--resume과 --allow-dirty는 함께 쓸 수 없다. 커밋하고 이어 돌린다")
    git = git_state(out, inputs=paths)
    if git.dirty and not args.allow_dirty:
        # 커밋하지 않은 변경으로 돌리면 결과의 커밋으로 코드를 재현할 수 없다
        raise RunnerError("커밋하지 않은 변경이 있다. 커밋하고 돌리거나 --allow-dirty를 준다:\n  "
                          + "\n  ".join(git.changed))
    # 배포 패키지: 이 실행이 쓰는 프롬프트 버전이 패키지에 적힌 것과 같아야 한다 (5단계 3장, M6)
    try:
        package = load_package(args.org, uses=prompt_uses(args.config))
    except (PackageError, ValueError) as exc:
        raise RunnerError(f"배포 패키지를 쓸 수 없다: {exc}") from exc
    seed = seed_hash(package.seed)
    expected = {"config": args.config, "org": args.org, "split": split, "prompt_version": PROMPT_VERSION,
                "git_commit": git.commit, "git_dirty": git.dirty, "seed_hash": seed, "package": package.record()}
    if split == "test" and (args.rank_scoring != "both" or args.models):
        raise RunnerError("부가 실험(--rank-scoring, --models)은 dev로만 한다")
    # 부가 실험의 조건. 기본값(both, 파일럿 없음)도 적어 본 실험 결과와 한 폴더에 섞이지 않게 한다
    expected |= {"rank_scoring": args.rank_scoring, "model_preset": args.models}
    if args.cext_from:
        check_cext(args, out, split)
        expected["cext_from"] = Path(args.cext_from).as_posix()
    if args.config in SEARCH_CONFIGS:
        # 검색 설정이 다른 결과가 한 폴더에 섞이지 않게 이어 돌리기 조건에 넣는다 (M5 PR 3)
        try:
            expected["search_settings"] = _b_settings().as_dict()
        except ValueError as exc:
            raise RunnerError(str(exc)) from exc
    todo = plan(paths, out=out, reps=args.reps, resume=args.resume, expected=expected)
    return out, git, todo, seed


def check_orgs(paths: list[Path], org: str) -> None:
    """시나리오마다 적힌 조직 설정(org, 없으면 가상 회사 A)으로만 돌린다 (M6).

    다른 조직으로 돌리면 채널이 없거나 1차 처리 팀이 달라 정답 라벨과 맞지 않는 실행이 된다
    """
    orgs = {p: scenario_org(yaml.safe_load(p.read_text(encoding="utf-8"))) for p in paths}
    other = sorted(f"{p.name}({o})" for p, o in orgs.items() if o != org)
    if other:
        raise RunnerError(f"--org {org}와 조직 설정이 다른 시나리오다. 시나리오의 org로 돌린다: {other}")


def check_cext(args: argparse.Namespace, out: Path | None = None, split: str = "dev") -> None:
    """C-ext 실행 전 확인 (LLM 호출 전).

    - C-ext DB가 개발용 DB와 다른 서버인지
    - 추출 반복이 진단 반복 수만큼 있고 모두 온전한지, 추출한 문서의 세트가 시나리오의 세트(split)와 같은지
    - 이어서 돌릴 때 결과 폴더의 반복 rN에 이미 있는 결과가 지금 추출 결과로 만든 그래프와 같은지. 다르면 한 반복에
      두 그래프의 결과가 섞인다 (PR #32 리뷰). 섞지 않고 멈춘다. 새 폴더에 다시 돌린다
    """
    try:
        cext.check_ext_uri()
    except cext.CextError as exc:
        raise RunnerError(str(exc)) from exc
    seed = load_seed(args.org)
    for rep in range(1, args.reps + 1):
        try:
            _, source = cext.load_candidates(Path(args.cext_from), f"r{rep}", split)
        except (cext.CextError, OSError) as exc:
            raise RunnerError(f"C-ext 추출 결과를 쓸 수 없다: {exc}") from exc
        if source["extraction_seed_hash"] != seed_hash(seed):
            raise RunnerError(f"{args.cext_from}: 추출 때의 시드와 지금 시드가 다르다")
        if out is None or not (out / f"r{rep}").is_dir():
            continue
        now = cext.cext_hash(seed, source)
        for path in sorted((out / f"r{rep}").glob("*.json")):
            if path.name == "grades.json":
                continue
            graph = (json.loads(path.read_text(encoding="utf-8"))["run"].get("knowledge_graph") or {})
            if graph.get("hash") != now:
                raise RunnerError(f"{path}: 앞 결과의 C-ext 그래프({str(graph.get('hash'))[:12]})와 지금 추출 결과로 만든 "
                                  f"그래프({now[:12]})가 다르다. 한 반복에 섞지 않는다. 새 결과 폴더에 다시 돌린다")


def check_loaded_seed(driver, org: str, expected_hash: str) -> None:
    """개발용 그래프의 시드가 지금 시드 파일과 같은지 본다 (M3 점검 2).

    구성 A는 시드 파일에서, 구성 C와 승인 게이트는 그래프에서 지식을 읽는다. 다시 적재하지 않으면 둘이 갈린다
    """
    loaded = loaded_seed(driver)
    if loaded is None or loaded["hash"] != expected_hash or loaded["org"] != org:
        raise RunnerError(f"그래프에 적재한 시드가 지금 시드 파일({org})과 다르다. python -m ontology.load {org}로 다시 "
                          f"적재한다 (적재 기록: {loaded})")


async def main_async(args: argparse.Namespace) -> int:
    out, git, todo, seed = prepare(args)
    package_record = load_package(args.org, uses=prompt_uses(args.config)).record()  # prepare에서 이미 확인했다
    print(f"구성 {args.config}, 반복 {args.reps}, 실행 {len(todo)}건, 커밋 {git.commit[:7]}"
          + (" (커밋하지 않은 변경 있음)" if git.dirty else ""))
    if not todo:
        return 0
    ext = args.config in EXT_CONFIGS
    split = check_split([path for _, path in todo], allow_test=args.allow_test)  # prepare에서 이미 확인했다
    uri = cext.ext_uri() if ext else None
    with get_driver(uri) as driver:
        if not ext:
            check_loaded_seed(driver, args.org, seed)
        index_info = None
        if args.config in SEARCH_CONFIGS:
            # 검색 색인이 지금 시드와 문서로 만든 것인지 LLM을 부르기 전에 본다
            from common.retrieval.chunking import all_chunks
            from common.retrieval.index import IndexError_, check_index
            from eval.corpus.check import load_plan

            try:
                meta = check_index(driver, all_chunks(load_seed(args.org), load_plan()))
            except IndexError_ as exc:
                raise RunnerError(str(exc)) from exc
            index_info = {"corpus_hash": meta["corpus_hash"], "model": meta["model"]}
        tracer = Tracer.from_env()
        llm = LLM(pilot_model_config(args.org, args.models), tracer, make_anthropic_client())
        try:
            # 반복마다 그 반복의 그래프로 돈다. C와 A는 반복 구분 없이 같은 그래프다
            for rep in sorted({r for r, _ in todo}):
                graph_info = None
                if ext:
                    graph_info = cext.load_cext(driver, load_seed(args.org), Path(args.cext_from), f"r{rep}", split)
                    print(f"r{rep} C-ext 그래프 적재: {graph_info['source']['run_id']} {graph_info['hash'][:12]} "
                          f"{graph_info['stats']['relationships']}")

                async def run_one(scenario: dict, path: Path, info=graph_info) -> dict:
                    result = await run_scenario(scenario, path, config=args.config, org=args.org, tracer=tracer,
                                                llm=llm, driver=driver, neo4j_uri=uri,
                                                rank_scoring=args.rank_scoring)
                    result["run"]["package"] = package_record
                    result["run"]["model_preset"] = args.models
                    if index_info:
                        # 검색 색인: 조각 목록 해시와 임베딩 모델 (채점기가 지금 문서로 같은 해시가 나오는지 본다)
                        result["run"]["retrieval_index"] = index_info
                    if info:
                        # 실행에 쓴 그래프: 추출 결과 반복, 그래프 해시, 빌더 버전, 채운 기본값 수 (채점기가 해시를 다시 본다)
                        result["run"] |= {"cext_from": Path(args.cext_from).as_posix(), "knowledge_graph": info}
                    return result
                await run_all([t for t in todo if t[0] == rep], out=out, git=git, run_one=run_one,
                              prices=llm.config.price_record, seed_hash=seed)
        finally:
            tracer.flush()
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        return asyncio.run(main_async(args))
    except RunnerError as exc:
        print(f"실행할 수 없다: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
