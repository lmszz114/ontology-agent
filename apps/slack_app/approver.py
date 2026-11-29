"""슬랙 승인 버튼 (설계 5단계 3-1, 8-1, M7 PR 2).

데모 모드의 진단 그래프가 승인 대기로 멈추면 승인 채널에 요청을 올리고, 버튼 누름을 Socket Mode로 받아 승인 판단으로
돌려준다. Socket Mode는 앱이 먼저 슬랙에 연결하므로 바깥에서 들어오는 요청을 받을 수 없는 환경에서도 돈다.

여기서는 승인 여부를 정하지 않는다. 누른 판단을 그래프에 넘길 뿐이고, 승인권자 확인과 기록은 승인 게이트가 한다.
비밀값은 환경 변수로만 받는다: SLACK_BOT_TOKEN(xoxb), SLACK_APP_TOKEN(xapp, connections:write),
SLACK_APPROVAL_CHANNEL(채널 ID). 저장소와 문서에 값을 적지 않는다.
"""

import asyncio
import logging
import os
import re
from contextlib import asynccontextmanager

from apps.slack_app import messages

log = logging.getLogger(__name__)

ENV_NAMES = ("SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "SLACK_APPROVAL_CHANNEL")


class SlackConfigError(Exception):
    """슬랙 연결에 필요한 설정이 없다."""


class SlackApprover:
    """승인 요청을 올리고 버튼 누름을 승인 판단으로 바꾼다. client는 chat_postMessage, chat_update를 가진 슬랙 클라이언트."""

    def __init__(self, client, channel: str, names: dict | None = None):
        self.client, self.channel, self.names = client, channel, names or {}
        self.clicks: asyncio.Queue = asyncio.Queue()
        # 버튼이 살아 있는 요청. (실행 기록 ID, 팀 ID) -> 메시지 시각(ts)과 본문
        self.open: dict[tuple[str, str], dict] = {}
        # 사건마다 채널에 올린 요약 메시지. 사건 ID -> 메시지 시각(ts)과 본문. 요청은 이 메시지의 스레드에 올린다
        self.threads: dict[str, dict] = {}

    async def decide(self, payload: dict) -> list[dict]:
        """멈춘 내용(interrupt)을 받아 승인 판단 목록을 돌려준다. 판단이 하나 이상 올 때까지 기다린다."""
        thread = self.threads.get(payload["incident_id"])
        if thread is None:
            text = messages.summary_text(payload, self.names)
            sent = await self.client.chat_postMessage(channel=self.channel, text=text)
            thread = self.threads[payload["incident_id"]] = {"ts": sent["ts"], "text": text}
        for error in payload.get("errors") or []:
            await self.client.chat_postMessage(channel=self.channel, thread_ts=thread["ts"],
                                               text=f"앞 판단을 처리하지 못했다: {error}")
        wanted = {(run["run_id"], team): run for run in payload["pending"]
                  for team in run["required_approver_teams"] if team not in (run.get("approved_by_teams") or [])}
        # 더 받을 필요가 없어진 요청(다른 팀이 반려한 조치 등)은 버튼을 뗀다
        for key in [k for k in self.open if k not in wanted]:
            await self._close(key, "더 받지 않는다. 조치가 이미 반려되었거나 끝났다")
        for key, run in wanted.items():
            if key in self.open:
                continue
            text = messages.request_text(payload, run, key[1], self.names)
            sent = await self.client.chat_postMessage(
                channel=self.channel, thread_ts=thread["ts"], text=text,
                blocks=messages.request_blocks(payload, run, key[1], self.names))
            self.open[key] = {"ts": sent["ts"], "text": text}
        # 이번에 기다리는 요청의 판단만 돌려준다. 앞 사건에서 늦게 눌린 판단이 큐에 남아 있으면 버린다 (M7 점검)
        decisions: list[dict] = []
        while not decisions:
            batch = [await self.clicks.get()]
            while not self.clicks.empty():
                batch.append(self.clicks.get_nowait())
            decisions = [d for d in batch if (d["run_id"], d["team_id"]) in wanted]
        return decisions

    async def handle(self, body: dict) -> bool:
        """버튼 누름 하나를 처리한다. 살아 있는 요청의 누름이면 메시지를 고치고 판단을 넘긴다."""
        click = messages.parse_click(body)
        if click is None:
            return False
        key = (click["run_id"], click["team_id"])
        if key not in self.open:
            return False  # 이미 처리한 요청을 다시 눌렀거나 이 실행의 요청이 아니다
        # 판단을 먼저 넘긴다. 메시지 고치기가 실패해도 판단을 잃지 않는다. 요청은 여기서 닫혀 중복 누름을 막는다 (PR #42 리뷰)
        message = self.open.pop(key)
        # 한 팀이 반려하면 그 조치는 끝난다. 다른 팀의 요청도 기다리는 일(await) 없이 바로 닫아, 메시지를 고치는 사이에
        # 들어온 뒤늦은 누름을 받지 않는다 (M7 점검, PR #44 리뷰)
        others = ([self.open.pop(k) for k in [k for k in self.open if k[0] == click["run_id"]]]
                  if click["decision"] == "reject" else [])
        await self.clicks.put({k: click[k] for k in ("run_id", "team_id", "decision")})
        await self._mark(message, messages.decision_note(click["decision"], click["team_id"], click["user_id"],
                                                         self.names))
        for other in others:
            await self._mark(other, "더 받지 않는다. 다른 승인권자가 반려했다")
        return True

    async def finish(self, outputs=()) -> None:
        """진단이 끝났다. 남은 요청의 버튼을 떼고, 사건 요약 메시지에 처리 결과를 붙인다."""
        for key in list(self.open):
            await self._close(key, "더 받지 않는다. 조치가 이미 반려되었거나 끝났다")
        for output in outputs:
            thread = self.threads.get(output.get("incident_id"))
            if thread is None:
                continue  # 승인 대기 없이 끝난 사건은 채널에 올린 것이 없다
            try:
                await self.client.chat_update(
                    channel=self.channel, ts=thread["ts"],
                    text=f"{thread['text']}\n\n{messages.result_text(output, self.names)}")
            except Exception:
                log.warning("슬랙 사건 요약에 결과를 붙이지 못했다 (ts %s)", thread["ts"], exc_info=True)

    async def _close(self, key: tuple[str, str], note: str) -> None:
        message = self.open.pop(key, None)
        if message is None:
            return  # 메시지 고치기를 기다리는 사이에 버튼 누름이 먼저 닫았다 (PR #42 리뷰)
        await self._mark(message, note)

    async def _mark(self, message: dict, note: str) -> None:
        """닫힌 요청의 메시지에서 버튼을 떼고 결과를 붙인다. 화면 표시일 뿐이라 실패해도 진행을 막지 않는다."""
        try:
            await self.client.chat_update(channel=self.channel, ts=message["ts"], text=f"{message['text']}\n{note}",
                                          blocks=messages.closed_blocks(message["text"], note))
        except Exception:
            log.warning("슬랙 메시지를 고치지 못했다 (ts %s)", message["ts"], exc_info=True)


def read_settings(env=None) -> dict:
    env = os.environ if env is None else env
    missing = [name for name in ENV_NAMES if not env.get(name)]
    if missing:
        raise SlackConfigError(f"슬랙 설정이 없다: {', '.join(missing)}. 클라우드 환경의 환경 변수로 등록한다")
    return {name: env[name] for name in ENV_NAMES}


@asynccontextmanager
async def slack_approver(names: dict | None = None, env=None):
    """Socket Mode로 연결한 SlackApprover. 블록을 나가면 연결을 닫는다."""
    from slack_bolt.adapter.socket_mode.async_handler import AsyncSocketModeHandler
    from slack_bolt.async_app import AsyncApp

    settings = read_settings(env)
    app = AsyncApp(token=settings["SLACK_BOT_TOKEN"])
    approver = SlackApprover(app.client, settings["SLACK_APPROVAL_CHANNEL"], names)

    @app.action(re.compile(f"^({messages.APPROVE}|{messages.REJECT})$"))
    async def on_click(ack, body):
        await ack()
        await approver.handle(body)

    handler = AsyncSocketModeHandler(app, settings["SLACK_APP_TOKEN"])
    await handler.connect_async()
    try:
        yield approver
    finally:
        await handler.close_async()
