"""파일 잠금과 줄바꿈 (common/filelock, common/files). 리눅스, 맥, 윈도우에서 같은 테스트를 돌린다."""

import errno
import os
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
    path.write_bytes(b"one\n")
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


@pytest.fixture
def win(monkeypatch):
    """윈도우 쪽 잠금(msvcrt)을 가짜 msvcrt로 불러온다. 리눅스에서도 재시도와 오류 처리를 확인하려는 것이다."""
    import importlib
    import types

    from common import filelock

    fake = types.SimpleNamespace(LK_NBLCK=2, LK_UNLCK=0, outcomes=[], calls=[])

    def locking(fd, mode, nbytes):
        fake.calls.append((mode, os.lseek(fd, 0, os.SEEK_CUR), nbytes))
        outcome = fake.outcomes.pop(0) if fake.outcomes else None
        if outcome:
            raise outcome

    fake.locking = locking
    monkeypatch.setitem(sys.modules, "msvcrt", fake)
    monkeypatch.setattr(sys, "platform", "win32")
    module = importlib.reload(filelock)
    module._RETRY_SECONDS = 0
    yield module, fake
    monkeypatch.undo()
    importlib.reload(filelock)


def test_windows_retries_only_while_another_handle_holds_the_lock(win, tmp_path):
    module, fake = win
    with open(tmp_path / "x.lock", "a", encoding="utf-8", newline="\n") as f:
        f.write("data\n")
        fake.outcomes = [OSError(errno.EACCES, "busy"), OSError(errno.EDEADLK, "busy")]
        module.lock(f)
        assert [c[:2] for c in fake.calls] == [(fake.LK_NBLCK, 0)] * 3  # 첫 바이트를 잠근다
        assert f.tell() == 5  # 위치는 원래대로


def test_windows_busy_without_blocking_is_blocking_io_error(win, tmp_path):
    module, fake = win
    with open(tmp_path / "x.lock", "w") as f:
        fake.outcomes = [OSError(errno.EACCES, "busy")]
        with pytest.raises(BlockingIOError):
            module.lock(f, blocking=False)


def test_windows_other_errors_are_raised_as_they_are(win, tmp_path):
    module, fake = win
    with open(tmp_path / "x.lock", "w") as f:
        fake.outcomes = [OSError(errno.EIO, "disk")]
        with pytest.raises(OSError) as info:
            module.lock(f)  # 기다리는 잠금이어도 다시 시도하지 않는다
        assert info.value.errno == errno.EIO and not isinstance(info.value, BlockingIOError)
        assert len(fake.calls) == 1


def test_windows_flush_error_is_not_turned_into_busy(win, tmp_path):
    """버퍼 비우기가 EACCES를 내도 잠금 경합으로 보지 않는다."""
    module, fake = win

    class Broken:
        def flush(self):
            raise OSError(errno.EACCES, "flush")

    with pytest.raises(OSError) as info:
        module.lock(Broken(), blocking=False)
    assert not isinstance(info.value, BlockingIOError) and fake.calls == []


def test_windows_seek_error_is_not_turned_into_busy(win, tmp_path, monkeypatch):
    """위치 옮기기가 EACCES를 내도 잠금 경합으로 보지 않는다."""
    module, fake = win

    def broken(fd, pos, how):
        raise OSError(errno.EACCES, "seek")

    monkeypatch.setattr(module.os, "lseek", broken)
    with open(tmp_path / "x.lock", "w") as f, pytest.raises(OSError) as info:
        module.lock(f, blocking=False)
    assert not isinstance(info.value, BlockingIOError) and fake.calls == []
