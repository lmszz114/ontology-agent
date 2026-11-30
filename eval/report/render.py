"""데이터와 화면 틀을 HTML 한 파일로 합친다. 바깥 주소(CDN, 글꼴)를 부르지 않아 파일 하나로 열린다."""

import json
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"


def render(data: dict, *, generated_at: str, commit: str) -> str:
    template = (ASSETS / "template.html").read_text(encoding="utf-8")
    # script 안의 JSON이 태그를 닫지 못하게 '</'를 바꾼다. JSON.parse는 '<\/'를 '</'로 읽는다
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    parts = {
        "/*__CSS__*/": (ASSETS / "report.css").read_text(encoding="utf-8"),
        "/*__JS__*/": (ASSETS / "report.js").read_text(encoding="utf-8"),
        "/*__DATA__*/": payload,
        "__GENERATED_AT__": generated_at,
        "__COMMIT__": commit,
    }
    for mark, value in parts.items():
        if template.count(mark) != 1:
            raise ValueError(f"화면 틀에 {mark} 자리가 하나가 아니다")
        template = template.replace(mark, value)
    return template
