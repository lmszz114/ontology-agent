"""파일 쓰기 도움 함수."""

import os
import tempfile
from pathlib import Path


def write_text_atomic(path: str | Path, text: str) -> None:
    """같은 폴더의 임시 파일에 다 쓴 뒤 이름을 바꾼다.

    중간에 멈춰도 원래 파일이 반쯤 쓴 상태로 남지 않는다. 결과 파일과 채점 파일이 깨지면
    비용을 낸 실행을 다시 읽을 수 없기 때문이다.
    줄바꿈은 운영체제와 상관없이 LF로 쓴다. 저장소 파일은 LF이고 시드와 라벨은 바이트 해시로 확인하므로,
    윈도우에서 CRLF로 쓰면 내용이 같아도 모든 줄이 바뀐 파일이 된다.
    """
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
