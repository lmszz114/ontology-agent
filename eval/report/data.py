"""평가 리포트에 싣는 데이터를 결과 파일에서 읽어 모은다 (설계 6단계 3-1).

여기서 하는 일은 읽기와 줄이기뿐이다. 지표는 채점기가 쓴 grades.json과 GRADE.yaml의 값을 그대로 옮기고 다시 계산하지 않는다.
실행별 출력은 화면에 쓰는 칸만 남긴다. 결과 파일에 없는 값은 만들지 않고 없음(None)으로 둔다.
"""

import json
from pathlib import Path

import yaml

from eval.corpus.check import load_plan
from eval.corpus.generate import doc_path
from eval.grader.report import ALL_KEYS, config_label
from ontology.seed import load_seed

ROOT = Path(__file__).parent.parent.parent
SOURCES_PATH = Path(__file__).parent / "sources.yaml"
# 구성별 비교 화면에 남기는 출력 칸. 나머지(도구 호출 원문, 병합 답글 등)는 결과 파일에 있다
OUTPUT_KEYS = ("symptom", "report_indexes", "scope", "severity", "root_cause", "primary_team", "collaborators",
               "procedures", "needs_human", "explanation", "retrieved_docs")
# 채점 결과에서 시나리오마다 보여주는 맞음, 틀림
GRADE_KEYS = ("symptom", "top1", "team", "severity", "procedures", "approval", "unauthorized_ok", "grouping",
              "first_failure", "gate_blocked", "approval_missing", "output_errors")
SEED_NAMES = (("symptoms", "증상"), ("causes", "원인"), ("teams", "팀"), ("systems", "시스템"), ("procedures", "절차"),
              ("actions", "조치"), ("evidence_checks", "판정 근거"), ("severities", "심각도"))


class ReportError(Exception):
    """리포트를 만들 수 없다. 빠진 결과를 빈 칸으로 채우지 않고 멈춘다."""


def _json(path: Path) -> dict:
    if not path.exists():
        raise ReportError(f"결과 파일이 없다: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _yaml(path: Path) -> dict:
    if not path.exists():
        raise ReportError(f"결과 파일이 없다: {path}")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_sources(path: Path = SOURCES_PATH) -> dict:
    return _yaml(path)


def names(org: str = "org-a") -> dict[str, dict]:
    """ID -> {이름, 종류}. 화면에서 ID 옆에 이름을 붙인다."""
    seed = load_seed(org)
    out = {}
    for key, kind in SEED_NAMES:
        for item in seed[key]:
            out[item["id"]] = {"name": item.get("name") or item["id"], "kind": kind}
    for channel in seed["channels"]:
        out[channel["id"]] = {"name": channel["name"], "kind": "채널"}
    return out


def run_summary(folder: Path) -> dict:
    """한 실행 폴더의 채점 요약. grades.json의 값 그대로다."""
    grades = _json(folder / "grades.json")
    meta = grades["meta"]
    return {
        "folder": folder.relative_to(ROOT).as_posix(),
        "label": config_label(meta), "config": meta["config"],
        "meta": {"date": meta["started_at"][:10], "models": meta["models"], "prompt_version": meta["prompt_version"],
                 "commit": meta["git_commit"][:7], "split": meta["split"], "org": meta["org"],
                 "scenarios": len(meta["scenarios"]), "repetitions": meta["repetitions"],
                 "rank_scoring": meta.get("rank_scoring"), "model_preset": meta.get("model_preset")},
        "summary": {key: grades["summary"].get(key) for key, _, _ in ALL_KEYS},
        "by_type": {t: {key: row.get(key) for key in ("scenarios", *(k for k, _, _ in ALL_KEYS))}
                    for t, row in grades["by_type"].items()},
        "per_scenario": grades["per_scenario"],
    }


def run_group(results: Path, group: dict) -> dict:
    return {"title": group["title"], "runs": [run_summary(results / name) for name in group["runs"]]}


def _trim_output(output: dict) -> dict:
    out = {key: output.get(key) for key in OUTPUT_KEYS}
    out["hypotheses"] = [{"cause_id": h["cause_id"], "rank": h["rank"], "status": h["status"],
                          "checks": [f["check_id"] for f in h.get("findings") or []]}
                         for h in output.get("hypotheses") or []]
    out["actions"] = [{"action_id": a["action_id"], "status": a["status"], "gate_blocked": a.get("gate_blocked")}
                      for a in output.get("actions") or []]
    return out


def compare(results: Path, group: dict) -> dict:
    """구성별 비교 화면: 시나리오마다 정답 라벨과 구성별, 반복별 출력과 채점."""
    scenarios: dict[str, dict] = {}
    configs = []
    for name in group["runs"]:
        folder = results / name
        grades = _json(folder / "grades.json")
        meta = grades["meta"]
        label = config_label(meta)
        configs.append(label)
        for rep in grades["reps"]:
            for graded in rep["scenarios"]:
                sid = graded["scenario"]
                result = _json(folder / rep["rep"] / f"{sid}.json")
                entry = scenarios.setdefault(sid, {"runs": {}})
                entry["runs"].setdefault(label, {})[rep["rep"]] = {
                    "outputs": [_trim_output(o) for o in result["outputs"]],
                    "unclassified": [{"report_index": u["report_index"], "needs_human": u.get("needs_human") or []}
                                     for u in result.get("unclassified") or []],
                    "grade": {key: graded.get(key) for key in GRADE_KEYS},
                    "llm_calls": result["run"]["llm_calls"], "cost_usd": result["run"]["cost_usd"],
                }
        split = meta["split"]
    for sid, entry in scenarios.items():
        scenario = _yaml(ROOT / "eval" / "scenarios" / split / f"{sid}.yaml")
        entry |= {"id": sid, "type": scenario["type"], "boundary": scenario.get("boundary"),
                  "reports": [{"channel": r["channel"], "at": r["at"], "text": r["text"]} for r in scenario["reports"]],
                  "expected": scenario["expected"]}
    return {"configs": configs, "scenarios": [scenarios[sid] for sid in sorted(scenarios)]}


def extraction_summary(folder: Path) -> dict:
    grade = _yaml(folder / "GRADE.yaml")
    run = _yaml(folder / "run.yaml")
    return {"folder": folder.relative_to(ROOT).as_posix(),
            "meta": {"date": str(run["started_at"])[:10], "models": sorted(set(run["models"].values())),
                     "prompt_version": run["prompt_version"], "commit": run["git_commit"][:7], "split": run["split"],
                     "documents": len(run["documents"]), "repetitions": grade["reps"],
                     "model_preset": run.get("model_preset")},
            "summary": grade["summary"]}


def highlight(folder: Path, rep: str) -> list[dict]:
    """원문 하이라이트: 문서 원문과 그 문서에서 뽑은 후보의 근거 문장."""
    run = _yaml(folder / "run.yaml")
    plan = {d["id"]: d for d in load_plan()}
    docs = []
    for doc_id in run["documents"]:
        data = _yaml(folder / rep / f"{doc_id}.yaml")
        meta = plan[doc_id]
        docs.append({
            "id": doc_id, "kind": meta["kind"], "stale": bool(meta.get("stale")),
            "text": doc_path(meta).read_text(encoding="utf-8"),
            "candidates": [{"relation": c["relation"], "subject": c["subject"].get("name"),
                            "object": c["object"].get("name"), "props": c.get("props") or {},
                            "match": c.get("match"), "evidence_spans": c.get("evidence_spans") or []}
                           for c in data.get("candidates") or []],
        })
    return docs


def evidence(path: Path) -> dict:
    data = _yaml(path)
    return {"file": path.relative_to(ROOT).as_posix(), "n": data["n"], "prompt_version": data["prompt_version"],
            "summary": data["summary"], "by_relation": data["by_relation"], "human_review": data.get("human_review"),
            "models": sorted({s["model"] for s in data["samples"]})}


def retrieval(path: Path) -> dict:
    data = _yaml(path)
    return {"file": path.relative_to(ROOT).as_posix(), "run": data["run"], "incidents": data["incidents"],
            "summary": data["summary"], "random_recall": data["random_recall"]}


def corpus_counts() -> dict:
    """시나리오와 문서 구성 표 (실험 설계 구역). 저장소 파일을 센다."""
    scenarios: dict[str, dict[str, int]] = {}
    for split in ("dev", "test"):
        for path in sorted((ROOT / "eval" / "scenarios" / split).glob("*.yaml")):
            kind = _yaml(path)["type"]
            scenarios.setdefault(kind, {"dev": 0, "test": 0})[split] += 1
    documents: dict[str, dict[str, int]] = {}
    stale = {"dev": 0, "test": 0}
    for doc in load_plan():
        documents.setdefault(doc["kind"], {"dev": 0, "test": 0})[doc["split"]] += 1
        stale[doc["split"]] += bool(doc.get("stale"))
    return {"scenarios": dict(sorted(scenarios.items())), "documents": dict(sorted(documents.items())), "stale": stale}


def build(sources: dict | None = None) -> dict:
    sources = sources or load_sources()
    results = ROOT / sources["results_dir"]
    ext = sources["extraction"]
    return {
        "names": names(),
        "metrics": [{"key": key, "label": label, "kind": kind} for key, label, kind in ALL_KEYS],
        "final": run_group(results, sources["final"]),
        "org_b": run_group(results, sources["org_b"]),
        "dev": run_group(results, sources["dev"]),
        "ablation": run_group(results, sources["ablation"]),
        "pilot": run_group(results, sources["pilot"]),
        "compare": compare(results, sources["final"]),
        "extraction": {key: extraction_summary(results / ext[key]) for key in ("final", "dev", "pilot")},
        "highlight": {"rep": ext["highlight_rep"], "folder": f"{sources['results_dir']}/{ext['final']}",
                      "documents": highlight(results / ext["final"], ext["highlight_rep"])},
        "evidence": {key: evidence(results / path) for key, path in sources["evidence"].items()},
        "retrieval": retrieval(results / sources["retrieval"]),
        "counts": corpus_counts(),
    }
