"""Stop the backend when the app that started it is gone.

Normally the app stops it when it quits. But a crash, Task Manager's "End task" or the Mac's "Force Quit" gives the
app no chance to: the backend would stay behind, invisible, holding a lot of memory and (on Windows) the files a
newer version has to replace. So it keeps an eye on the app itself.

Do not "simplify" this to a pipe on standard input that breaks when the app ends. On Windows, while one thread waits
for something to read there, another that loads a library (numpy or torch, at the first scan) can hang for ever.
"""
import os
import threading
import time


def _ended_on_windows(pid: int) -> bool:
    """Waits until the process has ended. False when it cannot be watched."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    may_wait, forever, happened, no_such_process = 0x00100000, 0xFFFFFFFF, 0, 87

    handle = kernel32.OpenProcess(may_wait, False, pid)
    if not handle:
        return ctypes.get_last_error() == no_such_process
    return kernel32.WaitForSingleObject(handle, forever) == happened


def _ended_elsewhere(pid: int) -> bool:
    while True:
        try:
            os.kill(pid, 0)  # sends nothing, only asks whether it is there (never do this on Windows: it ends the process)
        except OSError:
            return True
        time.sleep(0.5)


def _watch(pid: int) -> None:
    ended = _ended_on_windows if os.name == "nt" else _ended_elsewhere
    if ended(pid):
        os._exit(0)  # at once: a document being read is picked up again at the next start


def stop_with_the_app() -> None:
    pid = os.environ.get("FASTDOCS_APP_PID", "")  # set by the app; not there when this is started by hand
    if pid.isdigit():
        threading.Thread(target=_watch, args=(int(pid),), name="lifeline", daemon=True).start()
