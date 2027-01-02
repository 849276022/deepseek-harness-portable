# -*- coding: utf-8 -*-
"""桌面操控（computer use）：截屏 / 鼠标 / 键盘 / 窗口 / 读屏文字。

纯 stdlib + ctypes（Windows）。不依赖 PIL / pyautogui / 任何第三方包：
- 截屏：GDI BitBlt 取 32 位位图 → 自己写 PNG（zlib）
- 鼠标/键盘：user32.mouse_event / SendInput（unicode 直输，中文也能打）
- 窗口：EnumWindows / SetForegroundWindow
- 读屏文字：OCR 走 tesseract（装了才用），或 UIA 走 PowerShell（读控件名）

所有函数只做一件事，失败抛异常，由 tools 层转成人话。
"""
import ctypes
import ctypes.wintypes as wt
import os
import pathlib
import struct
import subprocess
import time
import zlib

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32

try:  # 高 DPI 下不糊、坐标对得上
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

TESSERACT = os.environ.get("NYH_TESSERACT") or r"C:\Program Files\Tesseract-OCR\tesseract.exe"


# ------------------------------------------------------------------ 截屏
class _BMIH(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


class _BMI(ctypes.Structure):
    _fields_ = [("bmiHeader", _BMIH), ("bmiColors", ctypes.c_byte * 12)]


def screen_size():
    return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))


def grab(region=None):
    """抓屏 → (w, h, [RGB 行 bytes])。region=(x, y, w, h) 可选。"""
    if region:
        x, y, w, h = [int(v) for v in region]
    else:
        x, y = 0, 0
        w, h = screen_size()
    if w <= 0 or h <= 0:
        raise ValueError(f"截屏区域不合法：{region}")
    hdc = user32.GetDC(0)
    memdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(memdc, bmp)
    gdi32.BitBlt(memdc, 0, 0, w, h, hdc, x, y, 0x00CC0020)  # SRCCOPY
    bi = _BMI()
    bi.bmiHeader.biSize = ctypes.sizeof(_BMIH)
    bi.bmiHeader.biWidth = w
    bi.bmiHeader.biHeight = -h  # 负数 = 自上而下
    bi.bmiHeader.biPlanes = 1
    bi.bmiHeader.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(memdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(memdc)
    user32.ReleaseDC(0, hdc)
    raw = buf.raw
    rows = []
    for yy in range(h):
        row = raw[yy * w * 4:(yy + 1) * w * 4]
        rgb = bytearray(w * 3)
        rgb[0::3] = row[2::4]  # R
        rgb[1::3] = row[1::4]  # G
        rgb[2::3] = row[0::4]  # B
        rows.append(bytes(rgb))
    return w, h, rows


def png_bytes(w, h, rows):
    raw = b"".join(b"\x00" + r for r in rows)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def screenshot(path=None, region=None):
    """截屏存 PNG，返回绝对路径。path 为空则落到 <HOME>/uploads/shot_<ts>.png。"""
    w, h, rows = grab(region)
    if path is None:
        try:
            from . import config
            base = config.HOME / "uploads"
        except Exception:
            base = pathlib.Path(os.path.expanduser("~")) / ".nyh" / "uploads"
        base.mkdir(parents=True, exist_ok=True)
        path = base / f"shot_{time.strftime('%Y%m%d-%H%M%S')}.png"
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(png_bytes(w, h, rows))
    return str(p.resolve())


# ------------------------------------------------------------------ 鼠标
_DOWN = {"left": 0x0002, "right": 0x0008, "middle": 0x0020}
_UP = {"left": 0x0004, "right": 0x0010, "middle": 0x0040}


def position():
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def move(x, y, duration=0.0):
    x, y = int(x), int(y)
    if duration and duration > 0:
        x0, y0 = position()
        steps = 12
        for i in range(1, steps + 1):
            user32.SetCursorPos(round(x0 + (x - x0) * i / steps), round(y0 + (y - y0) * i / steps))
            time.sleep(duration / steps)
    else:
        user32.SetCursorPos(x, y)
    return position()


def click(button="left", double=False, x=None, y=None):
    if button not in _DOWN:
        raise ValueError(f"button 只支持 left/right/middle：{button}")
    if x is not None and y is not None:
        move(x, y)
        time.sleep(0.05)
    for _ in range(2 if double else 1):
        user32.mouse_event(_DOWN[button], 0, 0, 0, 0)
        time.sleep(0.02)
        user32.mouse_event(_UP[button], 0, 0, 0, 0)
        time.sleep(0.06)
    return position()


def scroll(amount):
    """滚轮：正数向上滚，负数向下（单位是 120 的倍数，传 ±120/±240）。"""
    user32.mouse_event(0x0800, 0, 0, int(amount), 0)


def drag(x1, y1, x2, y2, button="left", steps=12, duration=0.4):
    move(x1, y1)
    time.sleep(0.05)
    user32.mouse_event(_DOWN[button], 0, 0, 0, 0)
    for i in range(1, steps + 1):
        user32.SetCursorPos(round(x1 + (x2 - x1) * i / steps), round(y1 + (y2 - y1) * i / steps))
        time.sleep(max(0.01, duration / steps))
    user32.mouse_event(_UP[button], 0, 0, 0, 0)


# ------------------------------------------------------------------ 键盘
VK = {
    "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B,
    "enter": 0x0D, "esc": 0x1B, "tab": 0x09, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "insert": 0x2D,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "home": 0x24, "end": 0x23, "pgup": 0x21, "pgdn": 0x22,
    "capslock": 0x14, "printscreen": 0x2C,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
    "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
}
for _c in "abcdefghijklmnopqrstuvwxyz0123456789":
    VK[_c] = ord(_c.upper())


class _KI(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _MI(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _IU(ctypes.Union):
    _fields_ = [("ki", _KI), ("mi", _MI), ("pad", ctypes.c_byte * 32)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _IU)]


def _send(inputs):
    arr = (_INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), ctypes.byref(arr), ctypes.sizeof(_INPUT))


def _ki(vk=0, scan=0, flags=0):
    return _INPUT(type=1, u=_IU(ki=_KI(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)))


def type_text(text, delay=0.012):
    """逐字符直输（KEYEVENTF_UNICODE），中文/emoji 都能打。"""
    for ch in str(text):
        code = ord(ch)
        if code > 0xFFFF:  # 非 BMP 字符拆代理对
            code -= 0x10000
            codes = [0xD800 + (code >> 10), 0xDC00 + (code & 0x3FF)]
        else:
            codes = [code]
        for c in codes:
            _send([_ki(scan=c, flags=0x0004)])
            _send([_ki(scan=c, flags=0x0004 | 0x0002)])
        time.sleep(delay)


def press(combo, delay=0.03):
    """组合键：'enter' / 'ctrl+c' / 'alt+tab' / 'ctrl+shift+esc'。"""
    keys = [k.strip().lower() for k in str(combo).replace(" ", "").split("+") if k.strip()]
    if not keys:
        raise ValueError("空组合键")
    vks = []
    for k in keys:
        if k not in VK:
            raise ValueError(f"不认识的键：{k}（支持 ctrl/alt/shift/win、字母数字、enter/esc/tab/space/backspace/delete/方向键/f1-f12）")
        vks.append(VK[k])
    for vk in vks:
        _send([_ki(vk=vk)])
        time.sleep(delay)
    for vk in reversed(vks):
        _send([_ki(vk=vk, flags=0x0002)])
        time.sleep(delay)


def hotkey(*keys):
    press("+".join(keys))


# ------------------------------------------------------------------ 窗口
def windows(only_visible=True):
    out = []
    cb_t = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def _cb(hwnd, lparam):
        try:
            if only_visible and not user32.IsWindowVisible(hwnd):
                return True
            n = user32.GetWindowTextLengthW(hwnd)
            if n <= 0:
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            out.append({"hwnd": int(hwnd), "title": buf.value, "pid": int(pid.value)})
        except Exception:
            pass
        return True

    user32.EnumWindows(cb_t(_cb), 0)
    return out


def find(title):
    t = str(title or "").lower()
    for w in windows():
        if t and t in w["title"].lower():
            return w
    return None


def focus(title):
    """把标题含 title 的窗口提到前台。返回该窗口信息，找不到返回 None。"""
    w = find(title)
    if not w:
        return None
    hwnd = w["hwnd"]
    user32.ShowWindow(hwnd, 9 if user32.IsIconic(hwnd) else 5)  # SW_RESTORE / SW_SHOW
    fg = user32.GetForegroundWindow()
    tid_fg = user32.GetWindowThreadProcessId(fg, None)
    tid_me = kernel32.GetCurrentThreadId()
    try:
        user32.AttachThreadInput(tid_me, tid_fg, True)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        user32.AttachThreadInput(tid_me, tid_fg, False)
    except Exception:
        pass
    time.sleep(0.25)
    return w


def foreground():
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return {"hwnd": int(hwnd), "title": buf.value, "pid": int(pid.value)}


# ------------------------------------------------------------------ 读屏文字
def ocr(path, lang="chi_sim+eng", timeout=60):
    """对图片跑 tesseract，返回文字。没装 tesseract 就抛 FileNotFoundError。"""
    exe = TESSERACT if os.path.exists(TESSERACT) else "tesseract"
    r = subprocess.run([exe, str(path), "stdout", "-l", lang],
                       capture_output=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or b"").decode("utf-8", "replace")[:300] or f"tesseract exit {r.returncode}")
    return r.stdout.decode("utf-8", "replace").strip()


def read_screen(lang="chi_sim+eng", region=None):
    """截屏 + OCR，返回识别到的文字（给文本模型当眼睛用）。"""
    p = screenshot(region=region)
    return ocr(p, lang=lang)


_UIA_PS = r"""
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$sig = '[DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();'
$u = Add-Type -MemberDefinition $sig -Name W -Namespace N -PassThru
$h = $u::GetForegroundWindow()
$el = [System.Windows.Automation.AutomationElement]::FromHandle($h)
if ($el -eq $null) { exit 0 }
$out = New-Object System.Collections.Generic.List[string]
$cond = [System.Windows.Automation.Condition]::TrueCondition
$els = $el.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
$n = 0
foreach ($e in $els) {
  if ($n -ge 120) { break }
  $name = $e.Current.Name
  $val = ''
  try {
    $vp = $e.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
    if ($vp -ne $null) { $val = $vp.Current.Value }
  } catch {}
  if ($name -or $val) {
    $line = $name
    if ($val) { $line = if ($line) { "$line = $val" } else { $val } }
    $out.Add($line)
    $n++
  }
}
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$out -join "`n"
"""


def uia_text(timeout=25):
    """用 UIA 读前台窗口控件名/值（可编辑框里的内容能读到）。"""
    r = subprocess.run(["powershell", "-NoProfile", "-Command", _UIA_PS],
                       capture_output=True, timeout=timeout)
    return r.stdout.decode("utf-8", "replace").strip()


# ------------------------------------------------------------------ 说话
def speak(text, rate=0, voice="", timeout=180):
    """用系统 SAPI 语音读出来（中文是 Microsoft Huihui）。会阻塞到读完。"""
    t = str(text or "").strip()
    if not t:
        raise ValueError("没有要读的文字")
    safe = t.replace("'", "''")
    lines = ["Add-Type -AssemblyName System.Speech",
             "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer",
             f"$s.Rate = {max(-10, min(10, int(rate)))}"]
    if voice:
        lines.append("$s.SelectVoice('" + str(voice).replace("'", "''") + "')")
    lines.append(f"$s.Speak('{safe}')")
    import base64
    enc = base64.b64encode("; ".join(lines).encode("utf-16-le")).decode("ascii")
    r = subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", enc],
                       capture_output=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or b"").decode("utf-8", "replace")[:300] or "SAPI 朗读失败")
    return len(t)


def voices(timeout=25):
    """列出系统装了的语音名。"""
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Add-Type -AssemblyName System.Speech; "
                        "(New-Object System.Speech.Synthesis.SpeechSynthesizer)"
                        ".GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name }"],
                       capture_output=True, timeout=timeout)
    return [x.strip() for x in r.stdout.decode("utf-8", "replace").splitlines() if x.strip()]
