"""여러 프로세스가 같은 파일을 함께 쓰지 못하게 잠근다. 리눅스, 맥, 윈도우에서 같은 방식으로 쓴다.

리눅스와 맥은 fcntl.flock으로 파일 전체를 잠근다. 윈도우에는 fcntl이 없어서 msvcrt.locking으로 파일의 첫 바이트를
잠근다. 잠금을 쓰는 모든 곳이 같은 자리(첫 바이트)를 잠그므로 파일 전체 잠금과 같은 효과를 낸다. 파일 끝 위치는
계속 바뀌므로 지금 위치가 아니라 첫 바이트를 잠근다.

윈도우 잠금은 강제 잠금이라 잠금을 쥔 핸들 말고는 그 바이트를 읽고 쓰지 못한다. 이 저장소에서 잠그는 파일은 모두
잠금을 얻은 뒤에만 읽고 쓰므로 문제가 없다.
"""

import errno
import os
import sys
import time
from contextlib import contextmanager

if sys.platform == "win32":
    import msvcrt

    _RETRY_SECONDS = 0.05
    # 다른 핸들이 잠가서 못 잠근 경우의 오류 번호. 이것만 기다렸다 다시 시도하고 나머지 오류는 그대로 낸다.
    _BUSY = {errno.EACCES, errno.EDEADLK}

    def _locking(f, mode: int, *, retry: bool) -> None:
        """파일 첫 바이트에 mode를 건다. 파이썬 쪽 버퍼를 비우고, 파일 위치는 원래대로 돌려 둔다.

        retry가 True이면 다른 핸들이 잠근 동안(_BUSY) 잠깐씩 다시 시도한다. 버퍼 비우기, 위치 옮기기,
        잠금 경합이 아닌 오류는 다시 시도하지 않고 그대로 낸다.
        """
        f.flush()
        fd = f.fileno()
        pos = os.lseek(fd, 0, os.SEEK_CUR)
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            while True:
                try:
                    msvcrt.locking(fd, mode, 1)
                    return
                except OSError as e:
                    if not retry or e.errno not in _BUSY:
                        raise
                    time.sleep(_RETRY_SECONDS)
        finally:
            os.lseek(fd, pos, os.SEEK_SET)

    def lock(f, *, blocking: bool = True) -> None:
        """f를 배타적으로 잠근다. blocking이 False이면 이미 잠겨 있을 때 BlockingIOError를 낸다.

        msvcrt의 기다리는 잠금(LK_LOCK)은 10초 뒤 포기하므로 쓰지 않고, 바로 돌아오는 잠금을 잠깐씩 다시 시도한다.
        """
        try:
            _locking(f, msvcrt.LK_NBLCK, retry=blocking)
        except OSError as e:
            if blocking or e.errno not in _BUSY:
                raise
            raise BlockingIOError(e.errno, "파일이 이미 잠겨 있다") from e

    def unlock(f) -> None:
        _locking(f, msvcrt.LK_UNLCK, retry=False)

else:
    import fcntl

    def lock(f, *, blocking: bool = True) -> None:
        """f를 배타적으로 잠근다. blocking이 False이면 이미 잠겨 있을 때 BlockingIOError를 낸다."""
        fcntl.flock(f, fcntl.LOCK_EX if blocking else fcntl.LOCK_EX | fcntl.LOCK_NB)

    def unlock(f) -> None:
        fcntl.flock(f, fcntl.LOCK_UN)


@contextmanager
def locked(f):
    """with 블록 동안 f를 배타적으로 잠근다. 예외가 나도 잠금을 푼다."""
    lock(f)
    try:
        yield f
    finally:
        unlock(f)
