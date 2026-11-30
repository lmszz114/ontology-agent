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


def _git(*args: str, root: Path = ROOT) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()


def dirty_outside(out_rel: str | None, root: Path = ROOT) -> bool:
    """리포트 폴더 밖에 커밋하지 않은 변경이 있는가.

    상태 출력의 경로를 직접 풀지 않고 git의 경로 지정으로 리포트 폴더를 뺀다. 이름 바꾸기 줄('R  a -> b')이나 따옴표로 감싼
    경로(한글 파일 이름)를 손으로 풀다가 틀리는 일을 없앤다 (PR #48 리뷰). 폴더 안의 파일을 밖으로 옮기면 밖의 새 파일이
    남아 변경으로 잡힌다. 남는 줄이 하나라도 있으면 변경이 있는 것이다
    """
    # literal: 폴더 이름의 [ ] * 같은 글자를 패턴으로 풀지 않는다. 그 이름 그대로의 폴더만 뺀다
    spec = ["--", ".", f":(exclude,literal){out_rel}"] if out_rel else []
    return bool(_git("status", "--porcelain", *spec, root=root))


def commit_label(out: Path) -> str:
    """생성기를 돌린 커밋. 리포트 폴더 밖에 커밋하지 않은 변경이 있으면 표시한다."""
    commit = _git("rev-parse", "--short", "HEAD")
    rel = out.resolve().relative_to(ROOT).as_posix() if out.resolve().is_relative_to(ROOT) else None
    return commit + (" (커밋하지 않은 변경 있음)" if dirty_outside(rel) else "")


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
