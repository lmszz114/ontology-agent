"""JSM 접수 (설계 1단계 4-1, 5단계 8-1 데모 모드, M7 PR 3).

실행: python -m apps.jsm_intake --site 이름.atlassian.net --project 키 --situation demo/situations/파일.yaml
      [--approve slack] [--interval 30] [--max-runs 1] [--include-existing]

JSM 프로젝트를 주기적으로 조회해 새 티켓을 제보로 넣고 진단을 돌린 뒤, 결과를 티켓에 댓글과 라벨로 남긴다.
웹훅 대신 조회를 쓴다. 클라우드 작업 환경은 바깥에서 들어오는 요청을 받을 수 없다 (M7 결정).
한 번의 조회에서 찾은 새 티켓들을 한 번의 진단 실행에 함께 넣는다. 모의 도구는 데모 상황 파일의 environment로 답하고,
상황 파일의 가상 채널 제보(공식 커뮤니티, 1:1 문의)도 함께 넣는다.

LLM을 부르므로 비용이 든다. --max-runs(기본 1)만큼 진단을 돌리면 끝난다. 진단이나 쓰기가 실패하면 다시 돌지 않고 끝낸다
(같은 티켓으로 비용을 되풀이해 쓰지 않는다). 실행마다 사건 계층을 비우므로 앞 실행의 사건과는 중복 판정을 하지 않는다.
"""

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

from agents.diagnosis.demo import load_names, run_demo
from agents.diagnosis.run import KNOWLEDGE
from apps.jsm_intake import tickets
from apps.jsm_intake.client import JiraClient, JiraError, site_host
from apps.slack_app.approver import SlackConfigError
from common.packages import PackageError
from ontology.db import get_driver

FIELDS = ["summary", "description", "created", "reporter", "labels"]
# 한 번의 진단에 넣는 제보 수의 한도 (가상 채널 제보 포함). 그래프의 실행 단계 한도(run_demo의 recursion_limit 200)
# 안에서 끝나게 한다. 승인 대기로 멈추기 전까지 한 번의 호출이 제보마다 접수 5단계, 사건마다 최대 10단계
# (next_incident, rank, check 최대 3회, owner, procedures, approval_gate, await_approval, record)를 쓰고 끝에 1단계를 쓴다.
# 제보가 모두 다른 사건이 되는 가장 나쁜 경우로 잡는다. 제보가 많을수록 LLM 비용도 늘어서 한도를 늘리지 않고 입력을 제한한다.
# 넘는 티켓은 남겨 두고, 다음 실행이 다시 찾도록 기준 시각을 파일에 남긴다 (PR #43 리뷰)
STEP_LIMIT, STEPS_PER_REPORT, STEPS_PER_INCIDENT = 200, 5, 10
MAX_REPORTS = (STEP_LIMIT - 1) // (STEPS_PER_REPORT + STEPS_PER_INCIDENT)
STATE = Path(__file__).resolve().parents[2] / ".cache" / "demo" / "jsm_intake.json"

def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="JSM 새 티켓을 조회해 진단하고 결과를 댓글로 남긴다 (데모 모드)")
    p.add_argument("--site", required=True, help="Jira 사이트 호스트 (예: 이름.atlassian.net)")
    p.add_argument("--project", required=True, help="JSM 프로젝트 키")
    p.add_argument("--situation", required=True, help="데모 상황 파일 (모의 도구의 environment와 가상 채널 제보)")
    p.add_argument("--org", default="org-a")
    p.add_argument("--config", default="C", choices=sorted(KNOWLEDGE))
    p.add_argument("--approve", default="terminal", choices=["terminal", "slack"])
    p.add_argument("--interval", type=int, default=30, help="조회 간격(초)")
    p.add_argument("--max-runs", type=int, default=1, help="진단을 돌릴 횟수. 채우면 끝난다")
    p.add_argument("--max-tickets", type=int, default=10, help="한 번의 진단에 넣을 티켓 수 (이른 것부터)")
    p.add_argument("--include-existing", action="store_true", help="시작 전에 만든 티켓도 처리한다")
    return p.parse_args(argv)


def new_tickets(client: JiraClient, project: str, *, since: datetime | None, done: set[str]) -> list[dict]:
    """아직 처리하지 않은 티켓을 만든 시각 순서로. 조회 결과가 라벨 반영보다 늦을 수 있어 처리한 키는 따로 거른다."""
    if not project.replace("_", "").isalnum():
        raise JiraError(f"프로젝트 키가 올바르지 않다: {project!r}")
    jql = (f'project = "{project}" AND (labels is EMPTY OR labels not in ("{tickets.PROCESSED}")) '
           f"ORDER BY created ASC")
    found = [i for i in client.search(jql, FIELDS)
             if i["key"] not in done and tickets.PROCESSED not in (i["fields"].get("labels") or [])]
    if since is not None:
        found = [i for i in found if tickets.created_at(i["fields"]["created"]) >= since]
    return sorted(found, key=lambda i: tickets.created_at(i["fields"]["created"]))


def take_batch(found: list[dict], situation: dict, max_tickets: int) -> list[dict]:
    """이번 진단에 넣을 티켓. 이른 것부터 한도까지 고른다."""
    room = MAX_REPORTS - len(situation.get("reports") or [])
    limit = min(max_tickets, room)
    if limit < 1:
        raise JiraError(f"한 번에 넣을 티켓 수가 1보다 작다 (--max-tickets {max_tickets}, 남는 자리 {room})")
    return found[:limit]


def state_key(site: str, project: str) -> str:
    """남긴 티켓의 기준 시각을 적는 키. 사이트가 다르면 프로젝트 키가 같아도 섞이지 않는다 (PR #43 리뷰)."""
    return f"{site_host(site)}/{project}"


def read_pending(key: str, path: Path = STATE) -> datetime | None:
    """앞 실행이 한도 때문에 남긴 티켓 가운데 가장 이른 것의 만든 시각. 없으면 None. key는 state_key의 값."""
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get(key)
        return datetime.fromisoformat(value) if value else None
    except (OSError, ValueError, AttributeError):
        return None


def write_pending(key: str, left: list[dict], path: Path = STATE) -> None:
    """남긴 티켓이 있으면 가장 이른 만든 시각을 적고, 없으면 지운다. 다음 실행이 이 시각부터 다시 찾는다."""
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        state = state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        state = {}
    if left:
        state[key] = min(tickets.created_at(i["fields"]["created"]) for i in left).isoformat()
    else:
        state.pop(key, None)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8", newline="\n")


def start_since(key: str, now: datetime, include_existing: bool, path: Path = STATE) -> datetime | None:
    """조회 기준 시각. 시작 전에 만든 티켓은 보지 않되, 앞 실행이 남긴 티켓은 다시 찾는다."""
    if include_existing:
        return None
    pending = read_pending(key, path)
    return min(now, pending) if pending else now


def build_scenario(situation: dict, found: list[dict]) -> tuple[dict, int]:
    """진단에 넣을 입력(제보와 environment)과 제보 목록에서 첫 티켓의 번호."""
    base = tickets.created_at(found[0]["fields"]["created"])
    virtual = tickets.situation_reports(situation, base)
    reports = virtual + [tickets.ticket_report(i) for i in found]
    return {"id": situation["id"], "reports": reports, "environment": situation["environment"]}, len(virtual)


def process(client: JiraClient, situation: dict, path: Path, found: list[dict], *, org: str, config: str,
            approve: str, run=run_demo, names: dict | None = None) -> dict:
    scenario, offset = build_scenario(situation, found)
    result = asyncio.run(run(scenario, path, org=org, config=config, approve=approve))
    if names is None:
        with get_driver() as driver:
            names = load_names(driver)
    writes = tickets.plan_writes(found, offset, result["outputs"], result["unclassified"], names)
    for write in writes:
        client.add_comment(write["key"], write["comment"])
        client.add_labels(write["key"], write["labels"])
    return result | {"written": [w["key"] for w in writes]}


def main(argv=None) -> int:
    args = parse_args(argv)
    path = Path(args.situation)
    situation = yaml.safe_load(path.read_text(encoding="utf-8"))
    if situation.get("org", args.org) != args.org:
        print(f"실행할 수 없다: 상황 파일의 조직({situation.get('org')})과 --org가 다르다", file=sys.stderr)
        return 1
    done: set[str] = set()
    runs = 0
    try:
        client = JiraClient(args.site)
        key = state_key(args.site, args.project)
        since = start_since(key, datetime.now(tickets.KST), args.include_existing)
        first_poll = True
        print(f"JSM 프로젝트 {args.project}를 {args.interval}초마다 조회한다. 새 티켓을 기다린다", flush=True)
        while runs < args.max_runs:
            found = new_tickets(client, args.project, since=since, done=done)
            if not found and first_poll:
                # 앞 실행이 남긴 티켓을 사람이 처리했으면 기준 시각이 쓸모없다. 지워서 다음 실행이 옛 시각부터 찾지 않게 한다 (M7 점검)
                write_pending(key, [])
            first_poll = False
            if not found:
                time.sleep(args.interval)
                continue
            batch = take_batch(found, situation, args.max_tickets)
            if len(batch) < len(found):
                print(f"\n새 티켓 {len(found)}건 가운데 이른 {len(batch)}건만 이번 진단에 넣는다. 나머지는 남겨 두고 "
                      "다음 실행에서 다시 찾는다")
            write_pending(key, found[len(batch):])
            found = batch
            keys = [i["key"] for i in found]
            print(f"\n새 티켓 {len(found)}건: {', '.join(keys)}. 진단을 시작한다", flush=True)
            done.update(keys)  # 실패해도 같은 티켓으로 다시 돌지 않는다
            runs += 1
            result = process(client, situation, path, found, org=args.org, config=args.config, approve=args.approve)
            for out in result["outputs"]:
                print(f"사건 {out['incident_id']}: 원인 {out['root_cause']}, 담당 {out['primary_team']}, "
                      f"절차 {out['procedures']}")
            print(f"댓글을 남긴 티켓: {', '.join(result['written']) or '없음'}. 비용 ${result['cost_usd']:.5f}", flush=True)
    except (JiraError, PackageError, SlackConfigError) as exc:
        print(f"실행할 수 없다: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n멈췄다")
    return 0


if __name__ == "__main__":
    sys.exit(main())
