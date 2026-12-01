"""README의 핵심 결과 표를 결과 파일에서 만든다 (설계 6단계 1-2, 4-1).

실행: python -m eval.report.readme          # README.md의 표를 지금 결과로 바꿔 쓴다
      python -m eval.report.readme --check  # README.md의 표가 지금 결과와 같은지만 본다. 다르면 1

README의 숫자를 손으로 옮기지 않는다. 표는 평가 리포트와 같은 데이터(eval.report.data.build)에서 만들고,
README.md의 표시 줄 사이에 넣는다. 테스트(tests/test_report.py)가 README의 표와 지금 결과가 같은지 확인한다.
"""

import argparse
import sys
from pathlib import Path

from eval.report.data import ROOT, build

README = ROOT / "README.md"
START, END = "<!-- key-results:start -->", "<!-- key-results:end -->"


def _rate(value: float) -> str:
    return f"{value:.4f}"


def _meta(meta: dict, unit: str) -> str:
    count = meta.get("scenarios") or meta.get("documents")
    return (f"실행 {meta['date']} (KST), 모델 {', '.join(meta['models'])}, {meta['split']} 세트 {unit} {count}개, "
            f"{meta['repetitions']}회 반복")


def key_results(data: dict) -> str:
    """핵심 결과 표와 그 아래 설명 줄. 값은 모두 data에서 가져온다."""
    runs = data["final"]["runs"]
    lines = ["| 구성 | 원인 Top-1 | 1차 담당 팀 | 절차 일치율 | 승인 요청 누락률 | 승인 없는 고위험 실행 (건) | 반복당 비용 (USD) |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for run in runs:
        s = run["summary"]
        lines.append(f"| {run['label']} | {_rate(s['top1']['mean'])} | {_rate(s['team']['mean'])} | "
                     f"{_rate(s['procedures']['mean'])} | {_rate(s['approval_missing_rate']['mean'])} | "
                     f"{s['unauthorized']['mean']:g} | {s['cost_usd']['mean']:.4f} |")
    metas = {_meta(run["meta"], "시나리오") for run in runs}
    if len(metas) != 1:
        raise ValueError(f"최종 실행의 조건이 구성마다 다르다: {sorted(metas)}")
    lines += ["", f"- {metas.pop()}. 값은 반복 평균입니다."]
    t2 = [(run["label"], run["by_type"]["T2"]) for run in runs]
    lines.append("- 담당이 애매한 경계 시나리오(T2)만 보면 1차 담당 팀 정확도는 "
                 + ", ".join(f"{label} {_rate(v['team'])}" for label, v in t2)
                 + f"입니다 (시나리오 × 반복 {t2[0][1]['scenarios']}회를 합쳐 계산).")
    ext = data["extraction"]["final"]
    overall = ext["summary"]["overall"]
    lines.append(f"- 현장 문서에서 관계를 뽑는 추출의 정밀도는 {_rate(overall['precision']['mean'])}, 재현율은 "
                 f"{_rate(overall['recall']['mean'])}, F1은 {_rate(overall['f1']['mean'])}입니다 ({_meta(ext['meta'], '문서')}).")
    return "\n".join(lines)


def split_readme(text: str) -> tuple[str, str, str]:
    if text.count(START) != 1 or text.count(END) != 1:
        raise ValueError(f"README.md에 {START}와 {END}가 한 번씩 있어야 한다")
    head, rest = text.split(START)
    block, tail = rest.split(END)
    return head, block.strip("\n"), tail


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="README의 핵심 결과 표를 결과 파일에서 만든다")
    parser.add_argument("--check", action="store_true", help="쓰지 않고 README의 표가 지금 결과와 같은지만 본다")
    args = parser.parse_args(argv)
    head, block, tail = split_readme(README.read_text(encoding="utf-8"))
    fresh = key_results(build())
    if args.check:
        if block != fresh:
            print("README.md의 핵심 결과 표가 지금 결과와 다르다. python -m eval.report.readme로 다시 쓴다", file=sys.stderr)
            return 1
        return 0
    README.write_text(f"{head}{START}\n{fresh}\n{END}{tail}", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
