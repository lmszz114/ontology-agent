"""근거 문장 표본 확인 (M4 점검): 표본과 판정 입력. LLM은 부르지 않는다."""

from pathlib import Path

from eval.grader.evidence_sample import claim, load_rep, prompt, sample

EXTRACT_DEV = Path("eval/results/2026-11-25-m4-extract-dev")


def test_sample_is_stable_and_spread_over_relations():
    cands = load_rep(EXTRACT_DEV, "r1")
    a, b = sample(cands, 30), sample(cands, 30)
    assert [c["candidate"] for c in a] == [c["candidate"] for c in b]
    assert len({c["relation"] for c in a}) == 8 and len(a) == 30


def test_prompt_has_claim_spans_and_paragraph_but_no_gold():
    from eval.corpus.check import load_plan
    from eval.corpus.load import document_fields

    docs = {d["id"]: document_fields(d)["text"] for d in load_plan() if d["split"] == "dev"}
    c = next(c for c in load_rep(EXTRACT_DEV, "r1") if c["relation"] == "OWNS")
    text = prompt(c, docs)
    assert claim(c) in text and all(s in text for s in c["evidence_spans"])
    assert "facts" not in text and "match" not in text


def test_merge_human_counts_agreement_and_rejects_unknown():
    import pytest

    from eval.grader.evidence_sample import merge_human

    ev = {"samples": [{"candidate": "A", "verdict": "partial"}, {"candidate": "B", "verdict": "supported"},
                      {"candidate": "C", "verdict": "unsupported"}]}
    human = {"reviewer": "r", "date": "d", "how_picked": "h",
             "judgments": {"A": {"verdict": "supported"}, "B": {"verdict": "supported"}}}
    out = merge_human(ev, human)["human_review"]
    assert out["reviewed"] == 2 and out["agree"] == 1
    assert out["model_by_human"]["partial"]["supported"] == 1
    assert ev["samples"][2]["human"] is None
    with pytest.raises(ValueError):
        merge_human(ev, human | {"judgments": {"Z": {"verdict": "supported"}}})
    with pytest.raises(ValueError):
        merge_human(ev, human | {"judgments": {"A": {"verdict": "맞음"}}})


def test_missing_or_empty_rep_stops(tmp_path):
    import pytest

    (tmp_path / "run.yaml").write_text("split: dev\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        load_rep(tmp_path, "r99")
    (tmp_path / "r1").mkdir()
    with pytest.raises(SystemExit):
        load_rep(tmp_path, "r1")


def test_split_comes_from_the_extraction_run(tmp_path):
    """표본의 단락은 추출한 문서 세트의 원문에서 찾는다. test 추출 결과도 받는다 (M8 최종 실행 뒤)."""
    import pytest

    from eval.grader.evidence_sample import run_split

    assert run_split(EXTRACT_DEV) == "dev"
    (tmp_path / "run.yaml").write_text("split: test\n", encoding="utf-8")
    assert run_split(tmp_path) == "test"
    (tmp_path / "run.yaml").write_text("org: org-a\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        run_split(tmp_path)


def test_incomplete_rep_is_refused(tmp_path):
    """문서를 모두 돌지 않은 반복에서는 표본을 뽑지 않는다 (PR #47 리뷰)."""
    import pytest

    (tmp_path / "run.yaml").write_text("split: test\ndocuments: [PM-01, PM-02]\n", encoding="utf-8")
    (tmp_path / "r1").mkdir()
    done = "document_id: PM-01\ncandidates:\n- {relation: OWNS}\n"
    (tmp_path / "r1" / "PM-01.yaml").write_text(done, encoding="utf-8")
    with pytest.raises(SystemExit, match="PM-02"):
        load_rep(tmp_path, "r1")
    (tmp_path / "r1" / "PM-02.yaml").write_text(done.replace("PM-01", "PM-02"), encoding="utf-8")
    assert [c["candidate"] for c in load_rep(tmp_path, "r1")] == ["PM-01:001", "PM-02:001"]


def test_incomplete_rep_is_refused_without_document_list(tmp_path):
    """문서 목록이 없는 예전 기록은 반복들의 합집합과 견준다. 다른 반복에 있는 문서가 빠진 반복은 받지 않는다."""
    import pytest

    (tmp_path / "run.yaml").write_text("split: dev\n", encoding="utf-8")
    done = "document_id: PM-01\ncandidates:\n- {relation: OWNS}\n"
    for rep, docs in (("r1", ["PM-01"]), ("r2", ["PM-01", "PM-02"])):
        (tmp_path / rep).mkdir()
        for doc in docs:
            (tmp_path / rep / f"{doc}.yaml").write_text(done.replace("PM-01", doc), encoding="utf-8")
    with pytest.raises(SystemExit, match="PM-02"):
        load_rep(tmp_path, "r1")
    assert len(load_rep(tmp_path, "r2")) == 2
