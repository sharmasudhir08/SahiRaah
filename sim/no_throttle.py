"""Windows only: switch off power throttling (EcoQoS) for the current process so Windows does not confine it to the efficiency cores (D-99)."""
import sys
def disable():
    if sys.platform != "win32": return False
    try:
        import ctypes
        class S(ctypes.Structure): _fields_ = [("V", ctypes.c_ulong), ("C", ctypes.c_ulong), ("M", ctypes.c_ulong)]
        k = ctypes.windll.kernel32; k.GetCurrentProcess.restype = ctypes.c_void_p
        return bool(k.SetProcessInformation(ctypes.c_void_p(k.GetCurrentProcess()), 4, ctypes.byref(S(1, 1, 0)), ctypes.sizeof(S)))
    except Exception: return False
