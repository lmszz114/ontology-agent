"""JSM 접수 (apps/jsm_intake, 1단계 4-1, M7 PR 3). Jira와 LLM을 부르지 않고 가짜 응답으로 본다."""

import json
from datetime import datetime
from pathlib import Path

import httpx
import pytest
import yaml

from apps.jsm_intake import __main__ as intake
from apps.jsm_intake import tickets
from apps.jsm_intake.client import PLACEHOLDER, JiraClient, JiraError
from mcp_servers.mock_tools.server import load_environment
from ontology.seed import load_seed

ROOT = Path(__file__).resolve().parents[1]
NAMES = {"S1": "결제 후 미지급", "C02": "우편함 지급 누락", "TM03": "서버개발팀", "TM05": "게임사업PM팀",
         "P6": "보상 지급", "A10": "보상 지급", "A01": "티켓 생성"}


def issue(key, created, summary="결제했는데 아이템이 없어요", labels=(), description=None, reporter="abc123"):
    return {"key": key, "fields": {"summary": summary, "created": created, "labels": list(labels),
                                   "description": description, "reporter": {"accountId": reporter}}}


def output(indexes, incident="INC-1", **over):
    return {"incident_id": incident, "symptom": "S1", "severity": "SEV3", "scope": "some_users",
            "report_ids": [f"RP-{i}" for i in indexes], "report_indexes": list(indexes),
            "root_cause": "C02", "primary_team": "TM03", "collaborators": [{"team_id": "TM05", "why": "보상"}],
            "procedures": ["P6"], "excluded_procedures": [], "needs_human": [],
            "hypotheses": [{"cause_id": "C02", "status": "confirmed", "findings": [
                {"check_id": "E02", "result": "confirm", "detail": "우편함 지급 기록이 없다"}]},
                {"cause_id": "C01", "status": "ruled_out", "findings": []}],
            "actions": [{"action_id": "A01", "status": "auto_done", "required_approver_teams": []},
                        {"action_id": "A10", "status": "done", "required_approver_teams": ["TM05"]}]} | over


def text_of(doc) -> str:
    return tickets.adf_text(doc)


def test_ticket_becomes_a_jsm_report_in_korean_time():
    description = {"type": "doc", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": "캐시는 빠졌습니다."}]},
        {"type": "bulletList", "content": [{"type": "listItem", "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "2월드"}]}]}]}]}
    report = tickets.ticket_report(issue("DEMO-1", "2026-11-29T12:03:11.123+0000", description=description))
    assert report == {"channel": "CH04", "reporter": "JSM-abc123", "at": "2026-11-29T21:03:11.123000+09:00",
                      "text": "결제했는데 아이템이 없어요\n캐시는 빠졌습니다.\n2월드"}
    # 본문이 없는 티켓은 제목만 쓴다
    assert tickets.ticket_report(issue("DEMO-2", "2026-11-29T21:00:00.000+0900"))["text"] == "결제했는데 아이템이 없어요"


def test_demo_situation_file_is_usable():
    """데모 상황 파일: 모의 도구가 읽을 수 있고, 가상 채널 제보가 티켓보다 앞 시각으로 들어간다."""
    path = ROOT / "demo" / "situations" / "payment-not-delivered.yaml"
    situation = yaml.safe_load(path.read_text(encoding="utf-8"))
    load_environment(load_seed(), path)
    scenario, offset = intake.build_scenario(situation, [issue("DEMO-1", "2026-11-29T21:00:00.000+0900"),
                                                         issue("DEMO-2", "2026-11-29T21:05:00.000+0900")])
    assert offset == 2 and [r["channel"] for r in scenario["reports"]] == ["CH01", "CH02", "CH04", "CH04"]
    assert [r["at"] for r in scenario["reports"][:2]] == ["2026-11-29T20:35:00+09:00", "2026-11-29T20:50:00+09:00"]
    assert scenario["environment"] == situation["environment"] and scenario["id"] == situation["id"]


def test_writes_full_result_on_the_first_ticket_and_a_pointer_on_bundled_ones():
    found = [issue("DEMO-1", "2026-11-29T21:00:00.000+0900"), issue("DEMO-2", "2026-11-29T21:05:00.000+0900"),
             issue("DEMO-3", "2026-11-29T21:06:00.000+0900"), issue("DEMO-4", "2026-11-29T21:07:00.000+0900")]
    unclassified = [{"report_index": 4, "needs_human": ["증상 8개에 해당하지 않아 사람에게 넘긴다"]}]
    # 제보 번호 0, 1은 가상 채널 제보다. 2~5가 티켓이다. 번호 1만으로 열린 사건에는 쓸 티켓이 없다
    writes = tickets.plan_writes(found, 2, [output([0, 2, 3]), output([1], "INC-2"),
                                            output([5], "INC-3", root_cause=None, primary_team=None,
                                                   needs_human=["원인이 확정되지 않았다"])], unclassified, NAMES)
    assert [(w["key"], w["labels"]) for w in writes] == [
        ("DEMO-1", ["agent-processed", "team-TM03"]), ("DEMO-2", ["agent-processed"]),
        ("DEMO-4", ["agent-processed"]), ("DEMO-3", ["agent-processed"])]
    full = text_of(writes[0]["comment"])
    for expected in ("사건 INC-1", "결제 후 미지급 (S1)", "SEV3", "묶인 제보: 3건", "DEMO-2",
                     "확정한 원인: 우편함 지급 누락 (C02)", "E02 (기대와 일치): 우편함 지급 기록이 없다", "배제한 원인: C01",
                     "담당 팀: 서버개발팀 (TM03)", "협업 팀: 게임사업PM팀 (TM05)", "보상 지급 (P6)",
                     "보상 지급 (A10): 승인되어 완료 (시뮬레이션) (승인권자: 게임사업PM팀 (TM05))",
                     "티켓 생성 (A01): 자동 실행 (시뮬레이션)", "조치 실행은 시뮬레이션"):
        assert expected in full, expected
    assert "사람 확인" not in full
    assert "INC-1" in text_of(writes[1]["comment"]) and "대표 티켓 DEMO-1" in text_of(writes[1]["comment"])
    unconfirmed = text_of(writes[2]["comment"])
    assert "원인을 확정하지 못했다" in unconfirmed and "사람 확인이 필요한 것" in unconfirmed
    # 원인을 확정하지 못했으면 남은 가설의 조회 근거를 남긴다 (PR #43 리뷰). 배제한 가설의 근거는 쓰지 않는다
    open_case = output([0], root_cause=None, hypotheses=[
        {"cause_id": "C02", "status": "candidate", "findings": [
            {"check_id": "E02", "result": "inconclusive", "detail": "지급 기록 조회가 늦는다"}]},
        {"cause_id": "C01", "status": "ruled_out", "findings": [
            {"check_id": "E01", "result": "rule_out", "detail": "결제 승인은 정상이다"}]}])
    text = text_of(tickets.diagnosis_comment(open_case, NAMES, []))
    assert "우편함 지급 누락 (C02) 가설, E02 (불명확): 지급 기록 조회가 늦는다" in text
    assert "결제 승인은 정상이다" not in text and "배제한 원인: C01" in text
    assert "분류하지 못했다" in text_of(writes[3]["comment"]) and "증상 8개" in text_of(writes[3]["comment"])
    assert writes[0]["comment"]["type"] == "doc" and writes[0]["comment"]["version"] == 1
    # 반려로 뺀 절차는 절차 줄에서 빼고 따로 쓴다
    rejected = text_of(tickets.diagnosis_comment(output([0], procedures=["P1", "P6"], excluded_procedures=["P6"]),
                                                  NAMES | {"P1": "장애 접수와 분류"}, []))
    assert "절차: 장애 접수와 분류 (P1)\n" in rejected and "반려로 뺀 절차: 보상 지급 (P6)" in rejected


def fake_jira(handler) -> JiraClient:
    http = httpx.Client(base_url="https://example.atlassian.net", transport=httpx.MockTransport(handler))
    return JiraClient("example.atlassian.net", http=http)


def test_new_tickets_are_filtered_and_ordered_and_pages_are_followed():
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        if "nextPageToken" not in body:
            return httpx.Response(200, json={"nextPageToken": "t2", "issues": [
                issue("DEMO-3", "2026-11-29T21:10:00.000+0900"), issue("DEMO-1", "2026-11-29T20:00:00.000+0900")]})
        return httpx.Response(200, json={"isLast": True, "issues": [
            issue("DEMO-2", "2026-11-29T21:05:00.000+0900"),
            issue("DEMO-4", "2026-11-29T21:20:00.000+0900", labels=["agent-processed"]),
            issue("DEMO-5", "2026-11-29T21:30:00.000+0900")]})

    since = datetime.fromisoformat("2026-11-29T21:00:00+09:00")
    found = intake.new_tickets(fake_jira(handler), "DEMO", since=since, done={"DEMO-5"})
    # 시작 전에 만든 티켓(1), 라벨이 붙은 티켓(4), 이미 처리한 티켓(5)은 뺀다. 만든 시각 순서로 돌려준다
    assert [i["key"] for i in found] == ["DEMO-2", "DEMO-3"]
    assert len(calls) == 2 and calls[1]["nextPageToken"] == "t2"
    assert 'project = "DEMO"' in calls[0]["jql"] and "labels is EMPTY" in calls[0]["jql"]
    assert [i["key"] for i in intake.new_tickets(fake_jira(handler), "DEMO", since=None, done=set())] == [
        "DEMO-1", "DEMO-2", "DEMO-3", "DEMO-5"]
    with pytest.raises(JiraError, match="프로젝트 키"):
        intake.new_tickets(fake_jira(handler), 'X" OR project = "Y', since=None, done=set())


def test_process_runs_diagnosis_once_and_writes_comment_then_labels():
    sent = []

    def handler(request):
        sent.append((request.method, request.url.path, json.loads(request.content)))
        return httpx.Response(204 if request.method == "PUT" else 201, json=None if request.method == "PUT" else {})

    seen = {}

    async def fake_run(scenario, path, *, org, config, approve):
        seen.update(scenario=scenario, path=path, approve=approve)
        return {"outputs": [output([0, 1])], "unclassified": [], "cost_usd": 0.001, "thread": "t"}

    situation = {"id": "DEMO", "reports": [{"channel": "CH01", "reporter": "U1", "minutes_before": 5, "text": "글"}],
                 "environment": {"checks": []}}
    found = [issue("DEMO-7", "2026-11-29T21:00:00.000+0900")]
    result = intake.process(fake_jira(handler), situation, Path("demo.yaml"), found, org="org-a", config="C",
                            approve="slack", run=fake_run, names=NAMES)
    assert result["written"] == ["DEMO-7"] and seen["approve"] == "slack"
    assert [r["channel"] for r in seen["scenario"]["reports"]] == ["CH01", "CH04"]
    assert [(m, p) for m, p, _ in sent] == [("POST", "/rest/api/3/issue/DEMO-7/comment"),
                                           ("PUT", "/rest/api/3/issue/DEMO-7")]
    assert sent[0][2]["body"]["type"] == "doc"
    assert sent[1][2] == {"update": {"labels": [{"add": "agent-processed"}, {"add": "team-TM03"}]}}


def test_client_reports_refusals_and_reads_credentials_only_from_env():
    client = fake_jira(lambda request: httpx.Response(401, text="Unauthorized"))
    with pytest.raises(JiraError, match="401"):
        client.search("project = X", ["summary"])
    with pytest.raises(JiraError, match="호스트 이름"):
        JiraClient("https://example.atlassian.net/jira")
    # 환경 변수가 없으면 자리표시 값을 보낸다 (클라우드 환경의 네트워크 시크릿이 인증을 넣는다)
    assert JiraClient("example.atlassian.net", env={}).http.auth._auth_header == httpx.BasicAuth(*PLACEHOLDER)._auth_header
    real = JiraClient("https://example.atlassian.net/", env={"JSM_EMAIL": "a@b.c", "JSM_API_TOKEN": "t"})
    assert real.http.auth._auth_header == httpx.BasicAuth("a@b.c", "t")._auth_header
    assert str(real.http.base_url) == "https://example.atlassian.net"


def test_batch_is_capped_so_one_run_stays_within_the_graph_step_limit():
    """한 번의 진단에 넣는 티켓 수를 제한한다 (PR #43 리뷰). 제보가 모두 다른 사건이 돼도 그래프 실행 단계 한도 안이다."""
    from agents.diagnosis.graph import MAX_HYPOTHESES

    assert intake.STEPS_PER_INCIDENT == 7 + MAX_HYPOTHESES  # check 말고 사건마다 도는 노드가 7개다
    worst = intake.MAX_REPORTS * (intake.STEPS_PER_REPORT + intake.STEPS_PER_INCIDENT) + 1
    assert worst <= intake.STEP_LIMIT < worst + intake.STEPS_PER_REPORT + intake.STEPS_PER_INCIDENT
    found = [issue(f"DEMO-{n}", f"2026-11-29T21:{n:02d}:00.000+0900") for n in range(1, 31)]
    situation = {"reports": [{}, {}]}
    assert [i["key"] for i in intake.take_batch(found, situation, 10)] == [f"DEMO-{n}" for n in range(1, 11)]
    assert len(intake.take_batch(found, situation, 50)) == intake.MAX_REPORTS - 2  # 가상 제보 2건을 뺀 자리
    assert len(intake.take_batch(found[:3], situation, 10)) == 3
    with pytest.raises(JiraError, match="1보다 작다"):
        intake.take_batch(found, {"reports": [{}] * intake.MAX_REPORTS}, 10)


def test_tickets_left_over_by_the_cap_are_found_by_the_next_run(tmp_path):
    """한도 때문에 남긴 티켓은 다음 실행이 다시 찾는다. 시작 전부터 있던 다른 티켓은 여전히 보지 않는다 (PR #43 리뷰)."""
    state = tmp_path / "state" / "jsm_intake.json"
    now = datetime.fromisoformat("2026-11-29T22:00:00+09:00")
    key = intake.state_key("https://Example.atlassian.net/", "DEMO")
    assert key == intake.state_key("example.atlassian.net", "DEMO") == "example.atlassian.net/DEMO"
    other_site = intake.state_key("other.atlassian.net", "DEMO")
    assert intake.start_since(key, now, False, state) == now  # 남긴 것이 없으면 시작 시각부터
    left = [issue("DEMO-12", "2026-11-29T21:12:00.000+0900"), issue("DEMO-11", "2026-11-29T21:11:00.000+0900")]
    intake.write_pending(key, left, state)
    since = intake.start_since(key, now, False, state)
    assert since == datetime.fromisoformat("2026-11-29T21:11:00+09:00")
    # 사이트와 프로젝트마다 따로 둔다. 프로젝트 키가 같은 다른 사이트가 끝나도 이 사이트의 기준은 남는다
    assert intake.start_since(other_site, now, False, state) == now
    assert intake.start_since(intake.state_key("example.atlassian.net", "OTHER"), now, False, state) == now
    intake.write_pending(other_site, [], state)
    assert intake.start_since(key, now, False, state) == since
    assert intake.start_since(key, now, True, state) is None

    def handler(request):
        return httpx.Response(200, json={"issues": left + [issue("DEMO-3", "2026-11-29T20:00:00.000+0900")]})

    found = intake.new_tickets(fake_jira(handler), "DEMO", since=since, done=set())
    assert [i["key"] for i in found] == ["DEMO-11", "DEMO-12"]  # 더 앞에 만든 DEMO-3은 뺀다
    intake.write_pending(key, [], state)  # 남긴 것 없이 끝나면 지운다
    assert intake.start_since(key, now, False, state) == now
    state.write_text("깨진 파일", encoding="utf-8")
    assert intake.start_since(key, now, False, state) == now


def test_stale_leftover_mark_is_cleared_when_the_first_poll_finds_nothing(tmp_path, monkeypatch):
    """남긴 티켓을 사람이 처리해 첫 조회가 비면 기준 시각을 지운다. 다음 실행이 옛 시각부터 찾지 않는다 (M7 점검)."""
    state = tmp_path / "jsm_intake.json"
    monkeypatch.setattr(intake, "STATE", state)
    monkeypatch.setattr(intake.write_pending, "__defaults__", (state,))
    monkeypatch.setattr(intake.read_pending, "__defaults__", (state,))
    monkeypatch.setattr(intake.start_since, "__defaults__", (state,))
    key = intake.state_key("example.atlassian.net", "DEMO")
    intake.write_pending(key, [issue("DEMO-11", "2026-11-29T21:11:00.000+0900")])
    monkeypatch.setattr(intake, "JiraClient", lambda site: fake_jira(lambda request: httpx.Response(200, json={"issues": []})))

    def stop(seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(intake.time, "sleep", stop)
    situation = tmp_path / "situation.yaml"
    situation.write_text(yaml.safe_dump({"id": "D", "org": "org-a", "reports": [], "environment": {"checks": []}}))
    assert intake.main(["--site", "example.atlassian.net", "--project", "DEMO", "--situation", str(situation)]) == 0
    assert intake.read_pending(key) is None
