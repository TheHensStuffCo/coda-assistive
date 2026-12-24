"""Throwaway Win32 text-box windows for the live checks (classic Edit / RichEdit with RTF).

Run:  python scripts/win_textbox_app.py classic|rich
Shows one small window with throwaway text; close it or kill the process when done.
This is a test helper only; it is not part of Coda Assistive.
"""
import ctypes
import sys
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                             wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH), ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR)]


user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

kernel32.GetModuleHandleW.restype = ctypes.c_void_p
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
user32.LoadCursorW.restype = ctypes.c_void_p
user32.LoadCursorW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.RegisterClassW.argtypes = [ctypes.c_void_p]
user32.RegisterClassW.restype = wintypes.ATOM
user32.CreateWindowExW.restype = wintypes.HWND
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                   wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                   ctypes.c_void_p, ctypes.c_void_p]
user32.SendMessageW.restype = ctypes.c_ssize_t
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UpdateWindow.argtypes = [wintypes.HWND]
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.GetMessageW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.TranslateMessage.argtypes = [ctypes.c_void_p]
user32.DispatchMessageW.argtypes = [ctypes.c_void_p]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

WM_DESTROY = 0x0002
WM_USER = 0x0400
EM_SETSEL = 0x00B1
EM_SETCHARFORMAT = WM_USER + 68
EM_GETCHARFORMAT = WM_USER + 58
SCF_SELECTION = 0x0001
CFM_BOLD, CFE_BOLD = 0x00000001, 0x00000001

WS_OVERLAPPEDWINDOW = 0x00CF0000
WS_CHILD, WS_VISIBLE, WS_VSCROLL, WS_BORDER = 0x40000000, 0x10000000, 0x00200000, 0x00800000
ES_MULTILINE, ES_AUTOVSCROLL, ES_WANTRETURN = 0x0004, 0x0040, 0x1000

CLASSTEXT = "Line one\r\nLine two\r\n"
# RichEdit takes \r as paragraph marks; cp positions match Python indexes exactly.
RICHTEXT = "Line one\rBold line\rLine three\r"
BOLD_RANGE = (RICHTEXT.index("Bold line"), RICHTEXT.index("Bold line") + len("Bold line"))


class CHARFORMATW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwMask", wintypes.DWORD),
                ("dwEffects", wintypes.DWORD), ("yHeight", wintypes.LONG),
                ("yOffset", wintypes.LONG), ("crTextColor", wintypes.DWORD),
                ("bCharSet", ctypes.c_byte), ("bPitchAndFamily", ctypes.c_byte),
                ("szFaceName", wintypes.WCHAR * 32)]


def set_bold(edit_hwnd, start, end):
    cf = CHARFORMATW()
    cf.cbSize = ctypes.sizeof(CHARFORMATW)
    cf.dwMask = CFM_BOLD
    cf.dwEffects = CFE_BOLD
    user32.SendMessageW(edit_hwnd, EM_SETSEL, start, end)
    user32.SendMessageW(edit_hwnd, EM_SETCHARFORMAT, SCF_SELECTION, ctypes.addressof(cf))
    user32.SendMessageW(edit_hwnd, EM_SETSEL, 0, 0)


def get_text(edit_hwnd):
    buf = ctypes.create_unicode_buffer(4096)
    user32.SendMessageW(edit_hwnd, 0x000D, 4096, ctypes.addressof(buf))
    return buf.value


def cp_text(edit_hwnd):
    """RichEdit character positions: each "\r\n" counts as one paragraph mark."""
    return get_text(edit_hwnd).replace("\r\n", "\r")


def set_sel(edit_hwnd, start, end):
    user32.SendMessageW(edit_hwnd, EM_SETSEL, start, end)


def char_bold(edit_hwnd, pos):
    """True when the character at cp position `pos` is bold."""
    cf = CHARFORMATW()
    cf.cbSize = ctypes.sizeof(CHARFORMATW)
    user32.SendMessageW(edit_hwnd, EM_SETSEL, pos, pos + 1)
    user32.SendMessageW(edit_hwnd, EM_GETCHARFORMAT, SCF_SELECTION, ctypes.addressof(cf))
    return bool(cf.dwEffects & CFE_BOLD)


def wndproc(hwnd, msg, wparam, lparam):
    if msg == WM_DESTROY:
        user32.PostQuitMessage(0)
        return 0
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


_WNDPROC = WNDPROC(wndproc)


def create(kind):
    """Create the window; returns (top_hwnd, edit_hwnd). Call from the thread that will pump."""
    rich = kind == "rich"
    hinst = kernel32.GetModuleHandleW(None)
    cls = "CodaRichBox" if rich else "CodaClassicBox"
    title = "Coda rich text box" if rich else "Coda classic text box"
    wc = WNDCLASSW()
    wc.lpfnWndProc = _WNDPROC
    wc.hInstance = hinst
    wc.hCursor = user32.LoadCursorW(None, 32512)
    wc.hbrBackground = 6
    wc.lpszClassName = cls
    if not user32.RegisterClassW(ctypes.byref(wc)):
        err = ctypes.get_last_error()
        if err not in (0, 1410):
            raise OSError(f"RegisterClassW failed: {err}")
    top = user32.CreateWindowExW(0, cls, title, WS_OVERLAPPEDWINDOW,
                                 120, 120, 640, 360, None, None, hinst, None)
    child_cls = "RICHEDIT50W" if rich else "Edit"
    if rich:
        ctypes.WinDLL("msftedit.dll")
    style = WS_CHILD | WS_VISIBLE | WS_VSCROLL | WS_BORDER | ES_MULTILINE | ES_AUTOVSCROLL
    if not rich:
        style |= ES_WANTRETURN
    edit = user32.CreateWindowExW(0, child_cls, "", style, 10, 10, 600, 280, top, None, hinst, None)
    if not edit:
        raise OSError(f"could not create {child_cls}: {ctypes.get_last_error()}")
    if rich:
        buf = ctypes.create_unicode_buffer(RICHTEXT)
        user32.SendMessageW(edit, 0x000C, 0, ctypes.addressof(buf))
        set_bold(edit, BOLD_RANGE[0], BOLD_RANGE[1])
    else:
        buf = ctypes.create_unicode_buffer(CLASSTEXT)
        user32.SendMessageW(edit, 0x000C, 0, ctypes.addressof(buf))
    user32.ShowWindow(top, 5)
    user32.UpdateWindow(top)
    return int(top), int(edit)


def pump():
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


def run_in_thread(kind):
    """Create the window in a daemon thread that pumps its messages; returns handles."""
    import threading
    box = {}
    ready = threading.Event()

    def worker():
        try:
            box["top"], box["edit"] = create(kind)
        except Exception as e:                      # pragma: no cover - live helper
            box["err"] = e
        ready.set()
        if "err" not in box:
            pump()

    threading.Thread(target=worker, daemon=True).start()
    ready.wait(10)
    if "err" in box:
        raise box["err"]
    return box["top"], box["edit"]


def main(kind):
    create(kind)
    pump()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "classic"))
