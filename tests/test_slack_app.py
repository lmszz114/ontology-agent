"""슬랙 승인 버튼 (apps/slack_app, 5단계 3-1, M7 PR 2). 슬랙을 부르지 않고 가짜 클라이언트로 본다."""

import asyncio
import json

import pytest

from apps.slack_app import messages
from apps.slack_app.approver import SlackApprover, SlackConfigError, read_settings

NAMES = {"A10": "보상 지급", "TM05": "게임사업PM팀", "TM09": "인프라운영팀", "C02": "원인 이름", "P6": "보상 지급 절차"}


class FakeSlack:
    """올린 메시지와 고친 메시지를 적어 둔다. on_post를 주면 메시지를 올릴 때마다 부른다 (버튼 누름 흉내)."""

    def __init__(self, on_post=None):
        self.posted, self.updated, self.on_post = [], [], on_post

    async def chat_postMessage(self, **kwargs):
        ts = f"{len(self.posted) + 1}.000"
        self.posted.append(kwargs | {"ts": ts})
        if self.on_post:
            self.on_post(kwargs)
        return {"ts": ts}

    async def chat_update(self, **kwargs):
        self.updated.append(kwargs)
        return {"ok": True}


def payload(*runs, errors=()):
    return {"incident_id": "INC-1", "pending": list(runs), "errors": list(errors),
            "summary": {"symptom": "S1", "severity": "SEV2", "root_cause": "C02", "primary_team": "TM05",
                        "procedures": ["P1", "P6"]}}


def run(run_id="AR-1", teams=("TM05",), approved=()):
    return {"run_id": run_id, "action_id": "A10", "required_approver_teams": list(teams),
            "approved_by_teams": list(approved)}


def click(run_id, team_id, action_id=messages.APPROVE, user="U1"):
    return {"user": {"id": user}, "actions": [{"action_id": action_id,
                                               "value": json.dumps({"run_id": run_id, "team_id": team_id})}]}


def buttons(post) -> list[dict]:
    return [e for block in post.get("blocks") or [] if block["type"] == "actions" for e in block["elements"]]


def test_request_message_names_what_is_approved_and_carries_the_decision_target():
    text = messages.request_text(payload(), run(teams=("TM05", "TM09")), "TM05", NAMES)
    assert "보상 지급 (A10)" in text and "승인권자: 게임사업PM팀 (TM05)" in text
    assert "함께 승인해야 하는 팀: 인프라운영팀 (TM09)" in text
    # 사건 정보는 요약 메시지에만 쓴다
    assert "INC-1" not in text and "SEV2" not in text
    summary = messages.summary_text(payload(), NAMES)
    assert "INC-1" in summary and "SEV2" in summary and "원인 이름 (C02)" in summary
    assert "보상 지급 절차 (P6)" in summary and "게임사업PM팀 (TM05)" in summary
    assert "INC-1" in messages.summary_text({"incident_id": "INC-1"}, {})
    approve, reject = buttons({"blocks": messages.request_blocks(payload(), run(), "TM05", NAMES)})
    assert (approve["action_id"], reject["action_id"]) == (messages.APPROVE, messages.REJECT)
    assert json.loads(approve["value"]) == json.loads(reject["value"]) == {"run_id": "AR-1", "team_id": "TM05"}
    # 이름을 모르는 ID는 ID만 쓴다. 요약이 없어도 만든다
    assert "승인권자: TM77" in messages.request_text({"incident_id": "INC-1"}, run(teams=("TM77",)), "TM77", {})


@pytest.mark.parametrize("body", [
    {}, {"actions": []}, {"actions": [{"action_id": "other", "value": "{}"}]},
    {"actions": [{"action_id": messages.APPROVE, "value": "깨진 값"}]},
    {"actions": [{"action_id": messages.APPROVE, "value": json.dumps({"run_id": 1, "team_id": "TM05"})}]},
    {"actions": [{"action_id": messages.APPROVE, "value": json.dumps(["AR-1"])}]},
])
def test_broken_click_is_not_a_decision(body):
    assert messages.parse_click(body) is None


def test_posts_one_request_per_approver_team_and_returns_the_clicked_decision():
    async def go():
        slack = FakeSlack()
        approver = SlackApprover(slack, "C123", NAMES)
        waiting = asyncio.create_task(approver.decide(payload(run(teams=("TM05", "TM09"), approved=("TM09",)),
                                                              run("AR-2", teams=("TM05", "TM09")))))
        await asyncio.sleep(0)
        # 이미 승인한 팀(AR-1의 TM09)에는 올리지 않는다
        # 사건 요약을 먼저 올리고 요청은 그 스레드에 올린다
        head, *requests = slack.posted
        assert "INC-1" in head["text"] and not buttons(head) and "thread_ts" not in head
        assert [json.loads(buttons(p)[0]["value"]) for p in requests] == [
            {"run_id": "AR-1", "team_id": "TM05"}, {"run_id": "AR-2", "team_id": "TM05"},
            {"run_id": "AR-2", "team_id": "TM09"}]
        assert all(p["thread_ts"] == head["ts"] for p in requests)
        assert all(p["channel"] == "C123" for p in slack.posted)
        assert await approver.handle(click("AR-2", "TM09", messages.REJECT, user="U7"))
        decisions = await waiting
        assert decisions == [{"run_id": "AR-2", "team_id": "TM09", "decision": "reject"}]
        # 누른 메시지는 버튼이 사라지고 누가 무엇을 했는지 남는다
        # 반려라서 같은 조치(AR-2)의 다른 팀 버튼도 함께 뗀다
        update, other = slack.updated
        assert update["ts"] == "4.000" and not buttons(update)
        assert other["ts"] == "3.000" and "다른 승인권자가 반려했다" in other["text"] and not buttons(other)
        assert "인프라운영팀 (TM09) 반려" in update["text"] and "<@U7>" in update["text"]
        # 같은 버튼을 다시 누르거나 모르는 요청을 누르면 판단이 되지 않는다
        assert not await approver.handle(click("AR-2", "TM09"))
        assert not await approver.handle(click("AR-9", "TM05"))
        assert approver.clicks.empty()
        return approver, slack

    approver, slack = asyncio.run(go())
    assert set(approver.open) == {("AR-1", "TM05")}


def test_next_pause_keeps_open_requests_closes_stale_ones_and_reports_errors():
    async def go():
        slack = FakeSlack()
        approver = SlackApprover(slack, "C123", NAMES)
        first = asyncio.create_task(approver.decide(payload(run(teams=("TM05", "TM09")))))
        await asyncio.sleep(0)
        await approver.handle(click("AR-1", "TM09", messages.REJECT))
        await first
        # TM09가 반려해 AR-1은 끝났고, 다시 고른 조치 AR-2가 승인 대기다. 앞 판단 오류도 함께 온다
        second = asyncio.create_task(approver.decide(payload(run("AR-2"), errors=["승인권자가 아니다"])))
        await asyncio.sleep(0)
        # 같은 사건이면 요약을 다시 올리지 않고, 오류도 스레드에 올린다
        assert sum("승인 요청*" in p["text"] and "thread_ts" not in p for p in slack.posted) == 1
        error = next(p for p in slack.posted if "앞 판단을 처리하지 못했다: 승인권자가 아니다" in p["text"])
        assert error["thread_ts"] == slack.posted[0]["ts"]
        stale = slack.updated[-1]
        assert stale["ts"] == "2.000" and "더 받지 않는다" in stale["text"] and not buttons(stale)
        assert set(approver.open) == {("AR-2", "TM05")}
        await approver.handle(click("AR-2", "TM05"))
        assert await second == [{"run_id": "AR-2", "team_id": "TM05", "decision": "approve"}]
        # 같은 요청이 그대로 다시 오면(다른 팀 판단을 기다리는 중) 새로 올리지 않는다
        third = asyncio.create_task(approver.decide(payload(run("AR-3", teams=("TM05", "TM09")))))
        await asyncio.sleep(0)
        await approver.handle(click("AR-3", "TM05"))
        await third
        count = len(slack.posted)
        fourth = asyncio.create_task(approver.decide(payload(run("AR-3", teams=("TM05", "TM09"), approved=("TM05",)))))
        await asyncio.sleep(0)
        assert len(slack.posted) == count and set(approver.open) == {("AR-3", "TM09")}
        fourth.cancel()
        output = {"incident_id": "INC-1", "needs_human": ["대안을 사람이 정한다"], "actions": [
            {"action_id": "A01", "status": "auto_done", "required_approver_teams": []},
            {"action_id": "A10", "status": "rejected", "required_approver_teams": ["TM05"]},
            {"action_id": "A15", "status": "done", "required_approver_teams": ["TM02"]}]}
        await approver.finish([output, {"incident_id": "INC-없음", "actions": [], "needs_human": []}])
        assert not approver.open and "더 받지 않는다" in slack.updated[-2]["text"]
        # 끝나면 사건 요약에 승인이 필요했던 조치의 결과와 사람 확인 사유를 붙인다. 올린 적 없는 사건은 건너뛴다
        result = slack.updated[-1]
        assert result["ts"] == slack.posted[0]["ts"] and "INC-1" in result["text"]
        assert "보상 지급 (A10): 반려" in result["text"] and "A15: 승인되어 완료" in result["text"]
        assert "A01" not in result["text"] and "사람 확인: 대안을 사람이 정한다" in result["text"]

    asyncio.run(go())


def test_request_that_failed_at_the_gate_is_posted_again():
    """누른 판단을 게이트가 거부하면(오류로 돌아옴) 그 요청은 여전히 승인 대기다. 버튼을 다시 올린다."""
    async def go():
        slack = FakeSlack()
        approver = SlackApprover(slack, "C123", NAMES)
        first = asyncio.create_task(approver.decide(payload(run())))
        await asyncio.sleep(0)
        await approver.handle(click("AR-1", "TM05"))
        await first
        second = asyncio.create_task(approver.decide(payload(run(), errors=["기록하지 못했다"])))
        await asyncio.sleep(0)
        assert buttons(slack.posted[-1]) and set(approver.open) == {("AR-1", "TM05")}
        second.cancel()

    asyncio.run(go())


def test_missing_settings_are_named_without_values():
    with pytest.raises(SlackConfigError, match="SLACK_APP_TOKEN, SLACK_APPROVAL_CHANNEL"):
        read_settings({"SLACK_BOT_TOKEN": "x"})
    assert set(read_settings({"SLACK_BOT_TOKEN": "a", "SLACK_APP_TOKEN": "b", "SLACK_APPROVAL_CHANNEL": "c"})) == {
        "SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "SLACK_APPROVAL_CHANNEL"}


def test_decision_is_kept_when_the_message_update_fails():
    """버튼 누름 뒤 메시지 고치기가 실패해도 판단은 넘긴다. 잃으면 같은 버튼을 다시 눌러도 받지 않아 계속 기다린다 (PR #42 리뷰)."""
    class UpdateFails(FakeSlack):
        async def chat_update(self, **kwargs):
            raise RuntimeError("슬랙 오류")

    async def go():
        approver = SlackApprover(UpdateFails(), "C123", NAMES)
        waiting = asyncio.create_task(approver.decide(payload(run())))
        await asyncio.sleep(0)
        assert await approver.handle(click("AR-1", "TM05"))
        assert await asyncio.wait_for(waiting, 1) == [{"run_id": "AR-1", "team_id": "TM05", "decision": "approve"}]
        assert not await approver.handle(click("AR-1", "TM05"))  # 같은 요청의 중복 판단은 여전히 막는다
        await approver.finish([{"incident_id": "INC-1", "actions": [], "needs_human": []}])  # 결과 붙이기가 실패해도 끝낸다

    asyncio.run(go())


def test_closing_a_request_that_a_click_already_closed_is_skipped():
    """남은 요청을 닫는 도중(메시지 고치기를 기다리는 사이) 다른 요청의 버튼이 눌려 먼저 닫힌 경우 (PR #42 리뷰)."""
    async def go():
        slack = FakeSlack()
        approver = SlackApprover(slack, "C123", NAMES)
        first = asyncio.create_task(approver.decide(payload(run("AR-1"), run("AR-2"))))
        await asyncio.sleep(0)
        update = slack.chat_update

        async def click_while_closing(**kwargs):
            slack.chat_update = update
            await approver.handle(click("AR-2", "TM05"))  # AR-1을 닫는 사이에 AR-2가 눌린다
            return await update(**kwargs)

        slack.chat_update = click_while_closing
        await approver.finish()
        assert not approver.open
        assert sorted(u["ts"] for u in slack.updated) == ["2.000", "3.000"]  # 요청마다 한 번씩만 고친다
        first.cancel()

    asyncio.run(go())


def test_reject_closes_the_other_teams_buttons_and_late_clicks_are_dropped():
    """한 팀이 반려하면 같은 조치의 다른 팀 버튼을 바로 뗀다. 큐에 남은 지난 판단은 다음 대기에서 버린다 (M7 점검)."""
    async def go():
        slack = FakeSlack()
        approver = SlackApprover(slack, "C123", NAMES)
        first = asyncio.create_task(approver.decide(payload(run(teams=("TM05", "TM09")))))
        await asyncio.sleep(0)
        assert await approver.handle(click("AR-1", "TM05", messages.REJECT))
        assert await first == [{"run_id": "AR-1", "team_id": "TM05", "decision": "reject"}]
        assert not approver.open and "다른 승인권자가 반려했다" in slack.updated[-1]["text"]
        assert not await approver.handle(click("AR-1", "TM09"))  # 뗀 버튼의 누름은 받지 않는다
        # 다른 경로로 큐에 남은 지난 판단이 있어도, 지금 기다리는 요청의 판단이 올 때까지 기다린다
        await approver.clicks.put({"run_id": "AR-1", "team_id": "TM09", "decision": "approve"})
        second = asyncio.create_task(approver.decide(payload(run("AR-2"))))
        await asyncio.sleep(0.01)
        assert not second.done()
        await approver.handle(click("AR-2", "TM05"))
        assert await asyncio.wait_for(second, 1) == [{"run_id": "AR-2", "team_id": "TM05", "decision": "approve"}]

    asyncio.run(go())


def test_reject_closes_other_teams_before_any_wait():
    """반려한 메시지를 고치는 사이에 다른 팀이 눌러도 받지 않는다 (PR #44 리뷰)."""
    async def go():
        slack = FakeSlack()
        approver = SlackApprover(slack, "C123", NAMES)
        waiting = asyncio.create_task(approver.decide(payload(run(teams=("TM05", "TM09")))))
        await asyncio.sleep(0)
        update, late = slack.chat_update, []

        async def click_during_update(**kwargs):
            slack.chat_update = update
            late.append(await approver.handle(click("AR-1", "TM09")))  # TM05의 반려를 표시하는 사이에 TM09가 누른다
            return await update(**kwargs)

        slack.chat_update = click_during_update
        assert await approver.handle(click("AR-1", "TM05", messages.REJECT))
        assert late == [False]
        assert await waiting == [{"run_id": "AR-1", "team_id": "TM05", "decision": "reject"}]
        assert approver.clicks.empty() and not approver.open
        assert not any("승인. 누른 사람" in u["text"] for u in slack.updated)

    asyncio.run(go())
