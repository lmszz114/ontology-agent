"""평가 리포트 생성기 (설계 6단계 3장). 리포트의 숫자가 결과 파일의 값 그대로인지, 파일 하나로 열리는지 본다."""

import json
import re

import pytest
import yaml

from eval.report import data as report_data
from eval.report.data import ROOT, ReportError, build, load_sources
from eval.report.render import render


@pytest.fixture(scope="module")
def built() -> dict:
    return build()


def test_numbers_are_the_graders_numbers(built):
    """지표는 채점기가 쓴 grades.json과 GRADE.yaml의 값이다. 생성기가 다시 계산하지 않는다 (4단계 G8)."""
    sources = load_sources()
    results = ROOT / sources["results_dir"]
    for group in ("final", "org_b", "dev", "ablation", "pilot"):
        for name, run in zip(sources[group]["runs"], built[group]["runs"]):
            grades = json.loads((results / name / "grades.json").read_text(encoding="utf-8"))
            assert run["summary"]["top1"] == grades["summary"]["top1"]
            assert run["summary"]["cost_usd"] == grades["summary"]["cost_usd"]
            assert run["meta"]["commit"] == grades["meta"]["git_commit"][:7]
            assert run["meta"]["repetitions"] == grades["meta"]["repetitions"]
    grade = yaml.safe_load((results / sources["extraction"]["final"] / "GRADE.yaml").read_text(encoding="utf-8"))
    assert built["extraction"]["final"]["summary"] == grade["summary"]


def test_every_figure_carries_its_run_conditions(built):
    """모든 표와 차트 옆에 실행 날짜, 모델, 시나리오 묶음, 반복 횟수를 적을 수 있어야 한다 (6단계 3-2)."""
    for group in ("final", "org_b", "dev", "ablation", "pilot"):
        for run in built[group]["runs"]:
            assert all(run["meta"][k] for k in ("date", "models", "prompt_version", "commit", "split", "repetitions"))
    for key in ("final", "dev", "pilot"):
        meta = built["extraction"][key]["meta"]
        assert all(meta[k] for k in ("date", "models", "prompt_version", "commit", "split", "documents", "repetitions"))


def test_compare_screen_has_every_final_run(built):
    """구성별 비교 화면: test 시나리오마다 네 구성, 세 반복의 출력과 채점이 있다."""
    compare = built["compare"]
    assert compare["configs"] == ["구성 A", "구성 B", "구성 C", "구성 C-ext"]
    assert len(compare["scenarios"]) == built["final"]["runs"][0]["meta"]["scenarios"]
    for scenario in compare["scenarios"]:
        assert scenario["reports"] and "expected" in scenario
        for config in compare["configs"]:
            assert set(scenario["runs"][config]) == {"r1", "r2", "r3"}
    # 화면의 맞음, 틀림은 채점 결과다. 틀린 실행 수가 채점 요약과 맞는다
    c_ext = built["final"]["runs"][3]
    wrong = sum(1 for s in compare["scenarios"] for r in s["runs"]["구성 C-ext"].values() if r["grade"]["top1"] is False)
    applicable = sum(v["applicable"]["top1"] for v in c_ext["per_scenario"].values())
    correct = sum(v["correct"]["top1"] for v in c_ext["per_scenario"].values())
    assert wrong == applicable - correct


def test_highlight_uses_the_document_text(built):
    docs = built["highlight"]["documents"]
    assert len(docs) == built["extraction"]["final"]["meta"]["documents"]
    spans = [(d, s) for d in docs for c in d["candidates"] for s in c["evidence_spans"]]
    assert spans and sum(1 for d, s in spans if s in d["text"]) / len(spans) > 0.9
    assert any(d["stale"] for d in docs)


def test_missing_result_stops_instead_of_leaving_a_blank(monkeypatch):
    sources = load_sources()
    sources["final"] = {"title": "x", "runs": ["no-such-run"]}
    with pytest.raises(ReportError, match="결과 파일이 없다"):
        build(sources)


def test_html_is_one_self_contained_file(built):
    html = render(built, generated_at="2026-11-30 22:00", commit="abc1234")
    assert html.count('<script type="application/json" id="report-data">') == 1
    # 바깥 주소를 부르지 않는다. SVG 이름공간 문자열만 http로 시작한다
    urls = set(re.findall(r"https?://[^\s\"'<>)]+", html.split('id="report-data">')[0] + html.split("</script>", 1)[1]))
    assert urls <= {"http://www.w3.org/2000/svg"}
    assert "<link" not in html and "src=" not in html
    payload = html.split('id="report-data">', 1)[1].split("</script>", 1)[0]
    assert "</" not in payload and json.loads(payload)["compare"]["configs"]
    for mark in ("/*__CSS__*/", "/*__JS__*/", "/*__DATA__*/", "__GENERATED_AT__", "__COMMIT__"):
        assert mark not in html


def test_sections_follow_the_design(built):
    """6단계 3-1의 13개 구역이 모두 있고, 비워 둔 구역이 없다."""
    html = render(built, generated_at="x", commit="y")
    for section in ("summary", "design", "compare", "results", "highlight", "graph", "extraction", "retrieval", "safety",
                    "ablation", "pilot", "failures", "checklist"):
        assert f'<section id="{section}">' in html
    assert "마친 뒤 싣습니다" not in html
    assert 'class="card pending"' not in html
    assert report_data.SOURCES_PATH.exists()


def test_dirty_check_ignores_only_the_report_folder(tmp_path):
    """리포트 폴더 안의 변경만 뺀다. 경로는 git이 가른다 (PR #48 리뷰)."""
    import subprocess

    from eval.report.__main__ import dirty_outside

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=tmp_path, check=True,
                       capture_output=True)

    git("init", "-q")
    (tmp_path / "docs" / "report").mkdir(parents=True)
    (tmp_path / "docs" / "report" / "index.html").write_text("a", encoding="utf-8")
    (tmp_path / "code.py").write_text("a", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "init")
    assert dirty_outside("docs/report", tmp_path) is False
    # 스테이징하지 않은 변경, 새 파일, 한글 이름: 리포트 폴더 안이면 변경으로 세지 않는다
    (tmp_path / "docs" / "report" / "index.html").write_text("b", encoding="utf-8")
    (tmp_path / "docs" / "report" / "새 파일.txt").write_text("b", encoding="utf-8")
    assert dirty_outside("docs/report", tmp_path) is False
    assert dirty_outside(None, tmp_path) is True
    # 이름이 같은 글자로 시작할 뿐인 폴더 밖 파일은 변경이다
    (tmp_path / "docs" / "report-notes.md").write_text("b", encoding="utf-8")
    assert dirty_outside("docs/report", tmp_path) is True
    (tmp_path / "docs" / "report-notes.md").unlink()
    assert dirty_outside("docs/report", tmp_path) is False
    # 폴더 이름에 패턴 글자가 있어도 이름 그대로의 폴더만 뺀다. 다른 변경이 없는 상태에서 추적 중인 'docs/report1'만
    # 고쳐, 'docs/report[1]'을 패턴으로 풀면 이 파일이 빠져 변경을 놓치는 경우를 본다 (PR #48 리뷰)
    (tmp_path / "docs" / "report" / "index.html").write_text("a", encoding="utf-8")
    (tmp_path / "docs" / "report" / "새 파일.txt").unlink()
    (tmp_path / "docs" / "report1").write_text("a", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "report1")
    assert dirty_outside(None, tmp_path) is False
    (tmp_path / "docs" / "report1").write_text("b", encoding="utf-8")
    assert dirty_outside("docs/report[1]", tmp_path) is True
    (tmp_path / "docs" / "report1").write_text("a", encoding="utf-8")
    (tmp_path / "docs" / "report[1]").mkdir()
    (tmp_path / "docs" / "report[1]" / "index.html").write_text("b", encoding="utf-8")
    assert dirty_outside("docs/report[1]", tmp_path) is False
    (tmp_path / "docs" / "report[1]" / "index.html").unlink()
    # 폴더 안의 파일을 밖으로 옮겨 스테이징하면 밖에 새 파일이 생긴 것이다
    git("mv", "docs/report/index.html", "elsewhere.html")
    assert dirty_outside("docs/report", tmp_path) is True


def test_failure_cases_are_real_failures(built, tmp_path):
    """실패 사례의 틀린 횟수와 단계는 채점 결과에서 온다. 틀리지 않은 실행을 사례로 적으면 멈춘다."""
    from eval.report.data import failures

    cases = built["failures"]["cases"]
    assert len(cases) >= 3
    by_id = {s["id"]: s for s in built["compare"]["scenarios"]}
    for case in cases:
        for run in case["runs"]:
            graded = {rep: r["grade"]["first_failure"] for rep, r in by_id[case["scenario"]]["runs"][run["config"]].items()}
            assert run["first_failures"] == graded and any(graded.values())
    passed = next(s for s in built["compare"]["scenarios"]
                  if not any(r["grade"]["first_failure"] for r in s["runs"]["구성 C"].values()))
    fake = tmp_path / "failures.yaml"
    case = {"id": "F1", "title": "t", "scenario": passed["id"], "config": "구성 C", "analysis": "a"}
    fake.write_text(yaml.safe_dump({"selection": "x", "cases": [case]}, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ReportError, match="실패 사례가 아니다"):
        failures(fake, built["compare"])


def test_graph_change_comes_from_the_recorded_run(built):
    """그래프 반영 전후: 검수 판단, 승인, 변경 내역이 실제 실행 기록과 같다."""
    change = built["graph_change"]
    record = json.loads((ROOT / change["folder"] / "3-execute.json").read_text(encoding="utf-8"))
    recorded = {":".join(key.rsplit(":", 2)[1:]): status for key, (status, _) in record["candidates"].items()}
    assert {c["id"]: c["status"] for c in change["candidates"]} == recorded
    assert change["run"]["status"] == record["runs"][0]["status"] == "done"
    assert set(change["run"]["approved_by_teams"]) == set(change["run"]["required_approver_teams"])
    assert change["diff"].startswith("diff --git") and "+      - 경매장" in change["diff"]
    run = yaml.safe_load((ROOT / change["extraction"] / "run.yaml").read_text(encoding="utf-8"))
    meta = change["extraction_meta"]
    assert meta["models"] == sorted(set(run["models"].values())) and meta["repetitions"] == run["reps"]
    assert meta["split"] == run["split"] and meta["used_reps"] == ["r1"]


def test_checklist_sources_exist_and_bad_status_stops(built, tmp_path):
    """점검표: 근거 파일이 저장소에 있고, 판단 값이 정해진 것이 아니면 멈춘다."""
    from eval.report.data import checklist

    items = built["checklist"]["items"]
    assert [i["id"] for i in items] == [f"G{n}" for n in range(1, 10)]
    assert all((ROOT / s).exists() for i in items for s in i["sources"])
    spec = yaml.safe_load((ROOT / "eval/report/checklist.yaml").read_text(encoding="utf-8"))
    spec["items"][0]["status"] = "done"
    fake = tmp_path / "checklist.yaml"
    fake.write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ReportError, match="status"):
        checklist(fake)
    spec["items"][0]["status"] = "met"
    spec["items"][0]["sources"] = ["eval/results/없는-폴더"]
    fake.write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ReportError, match="저장소에 없다"):
        checklist(fake)


def test_readme_key_results_match_result_files(built):
    """README의 핵심 결과 표는 결과 파일에서 만든 것과 같다. 손으로 고친 숫자가 남지 않는다."""
    from eval.report.readme import README, key_results, split_readme

    _, block, _ = split_readme(README.read_text(encoding="utf-8"))
    assert block == key_results(built)
    for run in built["final"]["runs"]:
        assert f"| {run['label']} | {run['summary']['top1']['mean']:.4f} |" in block
