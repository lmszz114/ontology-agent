"""평가 리포트 생성 명령 (설계 6단계 3장).

실행: python -m eval.report [--out docs/report]

eval/report/sources.yaml에 적힌 결과 폴더를 읽어 <out>/index.html 한 파일을 만든다. LLM을 부르지 않는다.
리포트의 숫자는 채점기가 쓴 결과 파일의 값 그대로다. 결과 파일이 하나라도 없으면 빈 칸으로 채우지 않고 멈춘다.
커밋하지 않은 변경이 있으면 생성기 커밋 옆에 표시한다.
"""

import argparse
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from common.files import write_text_atomic
from eval.report.data import ROOT, ReportError, build
from eval.report.render import render

KST = timezone(timedelta(hours=9))


def _git(*args: str) -> str:
    # 끝의 줄바꿈만 뗀다. status --porcelain의 줄은 앞 두 칸이 상태 자리라 앞 공백을 떼면 경로가 한 글자 밀린다 (PR #48 리뷰)
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.rstrip("\n")


def dirty_paths(status: str, out_rel: str | None) -> list[str]:
    """git status --porcelain 출력에서 리포트 폴더 밖의 바뀐 경로. 줄은 '상태 두 칸, 공백, 경로'다."""
    changed = [line[3:] for line in status.splitlines() if line]
    # 폴더 경계까지 본다. 이름이 같은 글자로 시작할 뿐인 폴더 밖 파일(docs/report-notes.md)은 빼지 않는다 (PR #48 리뷰)
    inside = (lambda path: path == out_rel or path.startswith(out_rel + "/")) if out_rel else (lambda path: False)
    return [path for path in changed if not inside(path)]


def commit_label(out: Path) -> str:
    """생성기를 돌린 커밋. 리포트 폴더 밖에 커밋하지 않은 변경이 있으면 표시한다."""
    commit = _git("rev-parse", "--short", "HEAD")
    rel = out.resolve().relative_to(ROOT).as_posix() if out.resolve().is_relative_to(ROOT) else None
    return commit + (" (커밋하지 않은 변경 있음)" if dirty_paths(_git("status", "--porcelain"), rel) else "")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="평가 리포트 생성 (정적 HTML)")
    parser.add_argument("--out", default="docs/report", help="리포트 폴더 (기본 docs/report)")
    args = parser.parse_args(argv)
    out = (ROOT / args.out) if not Path(args.out).is_absolute() else Path(args.out)
    try:
        data = build()
    except ReportError as exc:
        print(f"리포트를 만들 수 없다: {exc}", file=sys.stderr)
        return 1
    html = render(data, generated_at=datetime.now(KST).strftime("%Y-%m-%d %H:%M"), commit=commit_label(out))
    out.mkdir(parents=True, exist_ok=True)
    write_text_atomic(out / "index.html", html)
    print(f"{out / 'index.html'}: {len(html.encode('utf-8')) // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
