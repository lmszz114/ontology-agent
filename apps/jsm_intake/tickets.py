"""JSM 티켓과 진단 사이의 변환 (설계 1단계 4-1, 5단계 4-1 11단계, M7 PR 3). Jira를 부르지 않는 순수 함수다.

- 티켓 -> 제보: 제목과 본문을 제보 문장으로, 만든 시각을 접수 시각으로 쓴다. 채널은 JSM 티켓(CH04)이다
- 진단 결과 -> 댓글: 사건, 원인과 근거, 담당 팀, 절차, 조치 상태, 사람 확인 사유를 Jira 문서 형식(ADF)으로 만든다
범위: 댓글과 라벨만 쓴다. 티켓 생성과 하위 작업은 만들지 않는다 (2026-11-29 사용자 결정)
"""

from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
JSM_CHANNEL = "CH04"
PROCESSED = "agent-processed"
STATUS_WORDS = {"auto_done": "자동 실행 (시뮬레이션)", "done": "승인되어 완료 (시뮬레이션)", "approved": "승인",
                "rejected": "반려", "pending_approval": "승인 대기", "refused": "게이트 거부"}
RESULT_WORDS = {"confirm": "기대와 일치", "rule_out": "기대와 다름", "inconclusive": "불명확"}


BLOCKS = ("doc", "bulletList", "orderedList", "listItem", "blockquote", "panel")


def adf_text(node) -> str:
    """Jira 문서 형식(ADF)에서 글자만 꺼낸다. 문단과 목록 항목은 줄을 나눈다."""
    if not isinstance(node, dict):
        return node if isinstance(node, str) else ""
    if node.get("type") == "text":
        return node.get("text", "")
    if node.get("type") == "hardBreak":
        return "\n"
    parts = [adf_text(child) for child in node.get("content") or []]
    if node.get("type") in BLOCKS:
        return "\n".join(part for part in parts if part.strip())
    return "".join(parts)


def created_at(value: str) -> datetime:
    """Jira의 만든 시각(예: 2026-11-29T21:03:11.123+0900)을 한국 시간으로."""
    return datetime.fromisoformat(value).astimezone(KST)


def ticket_report(issue: dict) -> dict:
    fields = issue["fields"]
    summary = (fields.get("summary") or "").strip()
    body = adf_text(fields.get("description"))
    reporter = (fields.get("reporter") or {}).get("accountId") or "unknown"
    return {"channel": JSM_CHANNEL, "reporter": f"JSM-{reporter}", "at": created_at(fields["created"]).isoformat(),
            "text": f"{summary}\n{body}".strip()}


def situation_reports(situation: dict, base: datetime) -> list[dict]:
    """데모 상황 파일의 가상 채널 제보. 시각은 기준 시각(가장 이른 티켓)에서 minutes_before만큼 앞이다."""
    return [{"channel": r["channel"], "reporter": r["reporter"], "text": r["text"],
             "at": (base - timedelta(minutes=r["minutes_before"])).isoformat()}
            for r in situation.get("reports") or []]


def _named(names: dict, item_id) -> str:
    if not item_id:
        return "없음"
    name = names.get(item_id)
    return f"{name} ({item_id})" if name else str(item_id)


def _paragraph(text: str) -> dict:
    return {"type": "paragraph", "content": [{"type": "text", "text": text}]}


def _heading(text: str) -> dict:
    return {"type": "heading", "attrs": {"level": 3}, "content": [{"type": "text", "text": text}]}


def _bullets(lines: list[str]) -> dict:
    return {"type": "bulletList", "content": [{"type": "listItem", "content": [_paragraph(line)]} for line in lines]}


def _doc(blocks: list[dict]) -> dict:
    return {"type": "doc", "version": 1, "content": blocks}


FOOTER = "진단 에이전트가 자동으로 쓴 댓글이다. 조치 실행은 시뮬레이션이고, 고위험 조치는 승인권자가 승인한 것만 실행한다."


def diagnosis_comment(output: dict, names: dict, bundled: list[str]) -> dict:
    """사건의 대표 티켓에 남기는 진단 결과. bundled는 같은 사건으로 묶인 다른 티켓의 키."""
    blocks = [_heading(f"자동 진단 결과: 사건 {output['incident_id']}")]
    lines = [f"증상: {_named(names, output['symptom'])}", f"심각도: {output['severity']}, 범위: {output['scope']}",
             f"묶인 제보: {len(output['report_ids'])}건" + (f" (같은 사건의 티켓: {', '.join(bundled)})" if bundled else "")]
    blocks.append(_bullets(lines))

    blocks.append(_heading("원인과 근거"))
    cause = output.get("root_cause")
    if cause:
        blocks.append(_paragraph(f"확정한 원인: {_named(names, cause)}"))
    else:
        top = [h["cause_id"] for h in output.get("hypotheses") or [] if h.get("status") == "candidate"]
        blocks.append(_paragraph("원인을 확정하지 못했다. 남은 가설: " + (", ".join(_named(names, c) for c in top) or "없음")))
    # 확정했으면 그 원인의 근거를, 확정하지 못했으면 남은 가설마다 조회한 근거를 남긴다. 넘겨받은 사람이 조회 결과를 볼 수 있다
    shown = [h for h in output.get("hypotheses") or []
             if (h["cause_id"] == cause if cause else h.get("status") == "candidate") and h.get("findings")]
    lines = [(f"{_named(names, h['cause_id'])} 가설, " if not cause else "")
             + f"{f['check_id']} ({RESULT_WORDS.get(f['result'], f['result'])}): {f['detail']}"
             for h in shown for f in h["findings"]]
    if lines:
        blocks.append(_bullets(lines))
    ruled_out = [h["cause_id"] for h in output.get("hypotheses") or [] if h.get("status") == "ruled_out"]
    if ruled_out:
        blocks.append(_paragraph("배제한 원인: " + ", ".join(_named(names, c) for c in ruled_out)))

    blocks.append(_heading("담당과 절차"))
    collaborators = ", ".join(_named(names, c["team_id"]) for c in output.get("collaborators") or [])
    # 출력의 절차 목록은 고른 절차를 그대로 둔다. 반려로 뺀 절차는 따로 보여 준다 (실제 데모에서 같은 절차가 두 줄에 나왔다)
    excluded = output.get("excluded_procedures") or []
    kept = [p for p in output.get("procedures") or [] if p not in excluded]
    blocks.append(_bullets([f"담당 팀: {_named(names, output.get('primary_team'))}"]
                           + ([f"협업 팀: {collaborators}"] if collaborators else [])
                           + ["절차: " + (", ".join(_named(names, p) for p in kept) or "없음")]
                           + (["반려로 뺀 절차: " + ", ".join(_named(names, p) for p in excluded)] if excluded else [])))

    blocks.append(_heading("조치"))
    actions = []
    for action in output.get("actions") or []:
        word = STATUS_WORDS.get(action.get("status"), str(action.get("status")))
        approvers = action.get("required_approver_teams") or []
        suffix = f" (승인권자: {', '.join(_named(names, t) for t in approvers)})" if approvers else ""
        actions.append(f"{_named(names, action['action_id'])}: {word}{suffix}")
    blocks.append(_bullets(actions) if actions else _paragraph("요청한 조치가 없다"))

    if output.get("needs_human"):
        blocks.append(_heading("사람 확인이 필요한 것"))
        blocks.append(_bullets(list(output["needs_human"])))
    blocks.append(_paragraph(FOOTER))
    return _doc(blocks)


def bundled_comment(output: dict, primary: str) -> dict:
    """같은 사건으로 묶인 티켓에 남기는 댓글. 진단 결과는 대표 티켓에만 쓴다."""
    return _doc([_paragraph(f"이미 처리 중인 사건 {output['incident_id']}과 같은 문제로 묶었다. "
                            f"진단 결과와 조치는 대표 티켓 {primary}에 있다."), _paragraph(FOOTER)])


def unclassified_comment(item: dict) -> dict:
    return _doc([_heading("자동 진단 결과: 분류하지 못했다"),
                 _bullets(list(item.get("needs_human") or ["사람이 확인한다"])),
                 _paragraph("진단 에이전트가 자동으로 쓴 댓글이다.")])


def plan_writes(tickets: list[dict], offset: int, outputs: list[dict], unclassified: list[dict], names: dict) -> list[dict]:
    """티켓마다 쓸 댓글과 라벨. tickets는 만든 시각 순서이고, 제보 목록에서 티켓 i의 번호는 offset + i다."""
    index_of = {offset + i: t["key"] for i, t in enumerate(tickets)}
    writes = []
    for output in outputs:
        keys = [index_of[i] for i in output["report_indexes"] if i in index_of]
        if not keys:
            continue  # 가상 채널 제보만으로 열린 사건. 댓글을 쓸 티켓이 없다
        primary, rest = keys[0], keys[1:]
        team = output.get("primary_team")
        writes.append({"key": primary, "comment": diagnosis_comment(output, names, rest),
                       "labels": [PROCESSED] + ([f"team-{team}"] if team else [])})
        writes += [{"key": key, "comment": bundled_comment(output, primary), "labels": [PROCESSED]} for key in rest]
    for item in unclassified:
        if item["report_index"] in index_of:
            writes.append({"key": index_of[item["report_index"]], "comment": unclassified_comment(item),
                           "labels": [PROCESSED]})
    return writes
