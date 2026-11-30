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
    """6단계 3-1의 13개 구역이 모두 있다. 아직 싣지 않은 구역은 싣지 않았다고 적는다."""
    html = render(built, generated_at="x", commit="y")
    for section in ("summary", "design", "compare", "results", "highlight", "graph", "extraction", "retrieval", "safety",
                    "ablation", "pilot", "failures", "checklist"):
        assert f'<section id="{section}">' in html
    assert html.count("아직 싣지 않았습니다") == 2
    assert report_data.SOURCES_PATH.exists()


def test_dirty_check_ignores_only_the_report_folder():
    """git status의 줄은 앞 두 칸이 상태 자리다. 스테이징하지 않은 변경(' M')의 경로가 한 글자 밀리면 안 된다 (PR #48 리뷰)."""
    from eval.report.__main__ import dirty_paths

    status = " M docs/report/index.html\nM  docs/report/extra.css\n?? docs/report/new.txt"
    assert dirty_paths(status, "docs/report") == []
    assert dirty_paths(status + "\n M eval/report/data.py", "docs/report") == ["eval/report/data.py"]
    assert dirty_paths("", "docs/report") == []
    assert dirty_paths(" M docs/report/index.html", None) == ["docs/report/index.html"]
    # 폴더 밖인데 이름이 같은 글자로 시작하는 경로는 바뀐 것으로 센다. 추적하지 않는 폴더는 'docs/report/'로 나온다
    assert dirty_paths("?? docs/report-notes.md\n?? docs/report/", "docs/report") == ["docs/report-notes.md"]
