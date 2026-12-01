"""파일 잠금과 줄바꿈 (common/filelock, common/files). 리눅스, 맥, 윈도우에서 같은 테스트를 돌린다."""

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from common.filelock import lock, locked, unlock

ROOT = Path(__file__).resolve().parents[1]


def test_second_handle_cannot_lock_until_released(tmp_path):
    path = tmp_path / "x.lock"
    with open(path, "w") as a, open(path, "w") as b:
        with locked(a), pytest.raises(BlockingIOError):
            lock(b, blocking=False)
        lock(b, blocking=False)  # 풀린 뒤에는 잠근다
        unlock(b)


def test_lock_is_released_when_the_block_raises(tmp_path):
    path = tmp_path / "x.lock"
    with open(path, "w") as a, open(path, "w") as b:
        with pytest.raises(RuntimeError), locked(a):
            raise RuntimeError("중간 실패")
        lock(b, blocking=False)
        unlock(b)


def test_other_process_cannot_lock_while_held(tmp_path):
    path = tmp_path / "x.lock"
    child = textwrap.dedent(f"""
        import sys
        from common.filelock import lock
        with open({str(path)!r}, "w") as f:
            try:
                lock(f, blocking=False)
            except BlockingIOError:
                sys.exit(3)
        sys.exit(0)
    """)
    with open(path, "w") as f, locked(f):
        held = subprocess.run([sys.executable, "-c", child], cwd=ROOT, check=False)
    free = subprocess.run([sys.executable, "-c", child], cwd=ROOT, check=False)
    assert (held.returncode, free.returncode) == (3, 0)


def test_append_and_read_positions_are_kept(tmp_path):
    """잠금이 첫 바이트를 잠그려고 위치를 옮겨도 덧붙여 쓰기와 처음부터 읽기는 그대로다 (임베딩 캐시의 쓰임새)."""
    path = tmp_path / "cache.jsonl"
    path.write_text("one\n", encoding="utf-8")
    with open(path, "a", encoding="utf-8", newline="\n") as f, locked(f):
        f.write("two\n")
    with open(path, "a", encoding="utf-8", newline="\n") as f, locked(f):
        f.write("three\n")
    with open(path, "r+b") as f, locked(f):
        assert f.read() == b"one\ntwo\nthree\n"


def test_text_files_are_written_with_lf(tmp_path):
    """윈도우에서도 LF로 쓴다. 저장소 파일은 LF이고 시드와 라벨은 바이트 해시로 확인한다."""
    from common.files import write_text_atomic

    path = tmp_path / "a.yaml"
    write_text_atomic(path, "one\ntwo\n")
    assert path.read_bytes() == b"one\ntwo\n"
