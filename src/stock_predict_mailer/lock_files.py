"""Open single-owner workspace lock files without touching a linked target."""
import os
import stat


class UnsafeLockFile(RuntimeError):
    """The lock path cannot be bound to one ordinary file."""


def _regular(info):
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise UnsafeLockFile("工作区锁必须是独立的普通文件")


def _opener(path, flags):
    return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0), 0o600)


def _stream(path, read_only):
    try:
        _regular(path.lstat())
    except FileNotFoundError:
        if read_only:
            raise
        try:
            return open(path, "x+b", opener=_opener)
        except FileExistsError:
            # A competing writer may have created the file after lstat.
            _regular(path.lstat())
    return open(path, "rb" if read_only else "r+b", opener=_opener)


def open_lock_file(path, *, read_only=False):
    """Check the descriptor and its name before a caller initializes or locks a byte."""
    try:
        handle = _stream(path, read_only)
        try:
            opened, current = os.fstat(handle.fileno()), path.lstat()
            _regular(opened)
            _regular(current)
            if not os.path.samestat(opened, current):
                raise UnsafeLockFile("打开工作区锁时文件已改变")
            return handle
        except BaseException:
            handle.close()
            raise
    except OSError as exc:
        raise UnsafeLockFile("无法安全打开工作区锁") from exc


def initialize_lock_byte(handle):
    """Write the probe marker only after acquiring the exclusive lock at offset zero."""
    # Windows can lock a range past EOF. Writing before locking races another
    # writer's mandatory byte lock, including when a buffered write is flushed.
    if os.fstat(handle.fileno()).st_size == 0:
        handle.seek(0)
        handle.write(b"0")
        handle.flush()
        handle.seek(0)
