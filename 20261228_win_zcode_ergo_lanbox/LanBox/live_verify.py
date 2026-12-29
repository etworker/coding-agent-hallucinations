import ctypes
import ctypes.wintypes as wt
import os
import time
from pathlib import Path

import win32api
import win32con
import win32gui
from PIL import ImageGrab

u = ctypes.WinDLL('user32', use_last_error=True)
ROOT = Path(r'D:\work\Code\FPC\LanBox')
OUT = ROOT / 'data'
OUT.mkdir(exist_ok=True)


def find_hwnd():
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, l):
        if win32gui.GetWindowText(h) == 'LanBox':
            r = win32gui.GetWindowRect(h)
            if r[2] - r[0] > 300:
                found.append(h)
        return True
    u.EnumWindows(cb, 0)
    return found[0] if found else None


def key(vk):
    win32api.keybd_event(vk, 0, 0, 0)
    time.sleep(0.03)
    win32api.keybd_event(vk, 0, win32con.KEYEVENTF_KEYUP, 0)
    time.sleep(0.05)


def text(s):
    for ch in s:
        vk = win32api.VkKeyScan(ch)
        shift = (vk & 0x100) != 0
        if shift:
            win32api.keybd_event(0x10, 0, 0, 0)
        key(vk & 0xff)
        if shift:
            win32api.keybd_event(0x10, 0, win32con.KEYEVENTF_KEYUP, 0)
        time.sleep(0.06)


def shot(name):
    h = find_hwnd()
    if not h:
        return None
    r = win32gui.GetWindowRect(h)
    path = OUT / ('lanbox_live_' + name + '.png')
    ImageGrab.grab(bbox=r).save(path)
    return path


def alt_t():
    win32api.keybd_event(0x12, 0, 0, 0)
    key(0x54)
    win32api.keybd_event(0x12, 0, win32con.KEYEVENTF_KEYUP, 0)
    time.sleep(0.8)


def click_client(h, x, y):
    cx, cy = win32gui.ClientToScreen(h, (0, 0))
    win32api.SetCursorPos((cx + x, cy + y))
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.3)


h = find_hwnd()
print('initial', h, 'visible', win32gui.IsWindowVisible(h))
alt_t()
print('after Alt+T hide', win32gui.IsWindowVisible(h))
alt_t()
h = find_hwnd()
print('after Alt+T show', win32gui.IsWindowVisible(h), shot('shown'))

text('jianli')
time.sleep(0.6)
print('search pinyin', shot('search_pinyin'))
key(0x0D)
time.sleep(0.6)
print('resume empty', shot('resume_empty'))

# Fill fields by clicking their actual child-control centers, in the
# order they are created (name, age, location, intro).
edits = []
def collect(c, _):
    if win32gui.GetClassName(c) == 'Edit':
        edits.append(c)
    return True
win32gui.EnumChildWindows(h, collect, None)
visible = [e for e in edits if win32gui.IsWindowVisible(e)]
print('visible edits', [win32gui.GetWindowRect(e) for e in visible])
# Child order is intro, location, age, name (reverse of creation order).
fields = list(reversed(visible[:4]))
print('field order', [win32gui.GetWindowRect(e) for e in fields])
for e, value in zip(fields, ['张三', '28', '杭州', '喜欢做稳定、清晰、低功耗的桌面工具。']):
    l, t, r, b = win32gui.GetWindowRect(e)
    win32api.SetCursorPos(((l + r) // 2, (t + b) // 2))
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.25)
    text(value)
    time.sleep(0.3)
time.sleep(0.8)
print('filled', shot('filled'))

cands = []


def cb2(c, _):
    r = win32gui.GetWindowRect(c)
    if win32gui.GetClassName(c) == 'Window' and 300 <= (r[2] - r[0]) and 38 <= (r[3] - r[1]) <= 60:
        cands.append((c, r))
    return True


win32gui.EnumChildWindows(h, cb2, None)
print('color candidates', cands)
if cands:
    r = cands[0][1]
    win32api.SetCursorPos((r[0] + 38 * 2 + 15, r[1] + 20))
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.5)
print('colored', shot('colored'))

time.sleep(11)
print('saved', shot('saved'))
print('saved files', [str(x) for x in (ROOT/'data').glob('Resume*.json')])
