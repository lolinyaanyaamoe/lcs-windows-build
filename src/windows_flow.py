"""Read one Windows Flow sample, using native coordinates throughout."""

import ctypes
from ctypes import wintypes

from PyQt5.QtCore import QPoint, QRect


WTS_CURRENT_SESSION = 0xFFFFFFFF
WTS_SESSION_INFO_EX = 25
WTS_ACTIVE = 0
WTS_SESSIONSTATE_UNLOCK = 1
MONITOR_DEFAULTTONULL = 0


class _SessionInfo(ctypes.Structure):
    # Prefix of WTSINFOEXW on Windows x64. The union starts at offset 8
    # because WTSINFOEX_LEVEL1_W includes LARGE_INTEGER fields.
    _fields_ = [
        ("level", ctypes.c_uint32),
        ("padding", ctypes.c_uint32),
        ("session_id", ctypes.c_uint32),
        ("state", ctypes.c_int32),
        ("flags", ctypes.c_int32),
    ]


class _MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work", wintypes.RECT),
        ("flags", wintypes.DWORD),
    ]


class WindowsDesktop:
    def __init__(self):
        wts = ctypes.WinDLL("wtsapi32")
        user = ctypes.WinDLL("user32")
        self.query = wts.WTSQuerySessionInformationW
        self.query.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, ctypes.c_int,
            ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD),
        ]
        self.query.restype = wintypes.BOOL
        self.free = wts.WTSFreeMemory
        self.free.argtypes = [ctypes.c_void_p]
        self.free.restype = None
        self.cursor = user.GetCursorPos
        self.cursor.argtypes = [ctypes.POINTER(wintypes.POINT)]
        self.cursor.restype = wintypes.BOOL
        self.monitor = user.MonitorFromPoint
        self.monitor.argtypes = [wintypes.POINT, wintypes.DWORD]
        self.monitor.restype = wintypes.HANDLE
        self.info = user.GetMonitorInfoW
        self.info.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MonitorInfo)]
        self.info.restype = wintypes.BOOL

    def unlocked(self):
        buffer = ctypes.c_void_p()
        size = wintypes.DWORD()
        if not self.query(None, WTS_CURRENT_SESSION, WTS_SESSION_INFO_EX,
                          ctypes.byref(buffer), ctypes.byref(size)):
            return False
        try:
            if not buffer.value or size.value < ctypes.sizeof(_SessionInfo):
                return False
            session = _SessionInfo.from_address(buffer.value)
            return (session.level == 1 and session.state == WTS_ACTIVE
                    and session.flags == WTS_SESSIONSTATE_UNLOCK)
        finally:
            if buffer.value:
                self.free(buffer)

    def sample(self):
        point = wintypes.POINT()
        if not self.unlocked() or not self.cursor(ctypes.byref(point)):
            return None
        handle = self.monitor(point, MONITOR_DEFAULTTONULL)
        info = _MonitorInfo()
        info.size = ctypes.sizeof(info)
        if not handle or not self.info(handle, ctypes.byref(info)):
            return None
        rect = info.monitor
        if not (rect.left <= point.x < rect.right and rect.top <= point.y < rect.bottom):
            return None
        # Win32 excludes the right and bottom boundaries, QRect includes them.
        return QPoint(point.x, point.y), QRect(
            rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
        )
