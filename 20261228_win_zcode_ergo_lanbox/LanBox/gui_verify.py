import ctypes
import ctypes.wintypes as wt
import json
import os
import time
from pathlib import Path
from PIL import ImageGrab

user32 = ctypes.WinDLL('user32', use_last_error=True)
VK_MENU = 0x12
VK_G = 0x47
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B
VK_TAB = 0x09


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [('wVk', wt.WORD), ('wScan', wt.WORD),
                ('dwFlags', wt.DWORD), ('time', wt.DWORD),
                ('dwExtraInfo', ctypes.POINTER(ctypes.c_ulong))]


class INPUTunion(ctypes.Union):
    _fields_ = [('ki', KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [('type', wt.DWORD), ('union', INPUTunion)]


def key(vk, up=False):
    i = INPUT(type=1, union=INPUTunion(
        ki=KEYBDINPUT(vk, 0, 2 if up else 0, 0, None)))
    user32.SendInput(1, ctypes.byref(i), ctypes.sizeof(i))


def combo(*vks):
    for v in vks:
        key(v)
    for v in reversed(vks):
        key(v, True)


def type_text(text, delay=0.025):
    for ch in text:
        if ch == '\n':
            key(VK_RETURN)
            key(VK_RETURN, True)
            time.sleep(delay)
            continue
        vk = user32.VkKeyScanW(ord(ch))
        if vk == -1:
            continue
        shift = (vk & 0x100) != 0
        if shift:
            key(0x10)
        key(vk & 0xff)
        key(vk & 0xff, True)
        if shift:
            key(0x10, True)
        time.sleep(delay)


def find_window():
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, l):
        if not user32.IsWindowVisible(h):
            return True
        n = user32.GetWindowTextLengthW(h)
        if n:
            b = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(h, b, n + 1)
            if b.value == 'LanBox':
                found.append(h)
        return True
    user32.EnumWindows(cb, 0)
    return found[0] if found else None


def rect(h):
    r = wt.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return r


def shot(h, name):
    r = rect(h)
    im = ImageGrab.grab(bbox=(r.left, r.top, r.right, r.bottom))
    out = Path(r'D:\work\Code\FPC\LanBox\data')
    out.mkdir(parents=True, exist_ok=True)
    path = out / ('lanbox_cap_' + name + '.png')
    im.save(path)
    return path


def click(h, x, y):
    r = rect(h)
    user32.SetCursorPos(r.left + x, r.top + y)
    user32.mouse_event(2, 0, 0, 0, 0)
    user32.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.35)


def move_window(h, x, y):
    user32.SetWindowPos(h, 0, x, y, 0, 0, 0x0001 | 0x0004 | 0x0040)
    time.sleep(0.3)


def move_altrun2_away():
    found = []
    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hh, l):
        n = user32.GetWindowTextLengthW(hh)
        if n and user32.IsWindowVisible(hh):
            b = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hh, b, n + 1)
            if b.value in ('ALTRun2', 'altrun2'):
                found.append(hh)
        return True
    user32.EnumWindows(cb, 0)
    for hh in found:
        user32.SetWindowPos(hh, 0, 0, 0, 0, 0, 0x0001 | 0x0004 | 0x0040)


def main():
    h = find_window()
    assert h, 'LanBox window not found'
    move_altrun2_away()
    move_window(h, 820, 120)
    user32.ShowWindow(h, 9)
    user32.SetForegroundWindow(h)
    time.sleep(0.6)
    print('startup:', shot(h, 'startup'))

    # Alt+G hide, then show
    combo(VK_MENU, VK_G)
    time.sleep(0.7)
    print('after Alt+G hide visible =', user32.IsWindowVisible(h))
    combo(VK_MENU, VK_G)
    time.sleep(0.7)
    print('after Alt+G show visible =', user32.IsWindowVisible(h))
    print('reshown:', shot(h, 'reshown'))

    # search pinyin: click search area then type
    click(h, 120, 30)
    key(0x11); key(0x41); key(0x41, True); key(0x11, True)
    type_text('jianli')
    time.sleep(0.8)
    print('search jianli:', shot(h, 'search_jianli'))

    # Enter the resume tool
    key(VK_RETURN)
    key(VK_RETURN, True)
    time.sleep(0.8)
    print('resume tool:', shot(h, 'resume_empty'))

    # click Name field (right panel) then fill four fields by tabbing
    click(h, 700, 100)
    type_text('张三')
    key(VK_TAB); key(VK_TAB, True)
    type_text('28')
    key(VK_TAB); key(VK_TAB, True)
    type_text('杭州')
    key(VK_TAB); key(VK_TAB, True)
    type_text('喜欢做稳定、清晰、低功耗的桌面工具。')
    time.sleep(0.8)
    print('filled:', shot(h, 'resume_filled'))

    # color palette is painted in the configuration area; click third swatch
    click(h, 662 + 38 * 2 + 15, 493)
    time.sleep(0.5)
    print('colored:', shot(h, 'resume_colored'))

    # wait for 10s debounce and then inspect JSON
    time.sleep(11)
    data_dir = Path(r'D:\work\Code\FPC\LanBox\bin\data')
    files = sorted(data_dir.glob('Resume*.json'))
    print('saved files:', [str(f) for f in files])
    for f in files:
        print(f.name, f.read_text(encoding='utf-8'))

    # ESC returns to toolbox, ESC hides
    key(VK_ESCAPE); key(VK_ESCAPE, True)
    time.sleep(0.5)
    print('esc to toolbox:', shot(h, 'esc_toolbox'))
    key(VK_ESCAPE); key(VK_ESCAPE, True)
    time.sleep(0.5)
    print('after Esc hide visible =', user32.IsWindowVisible(h))
    combo(VK_MENU, VK_G)
    time.sleep(0.7)
    h = find_window() or h
    print('after Alt+G reopen visible =', user32.IsWindowVisible(h))

    # reopen and switch tool: search text must remain, no focus stealing
    click(h, 120, 30)
    key(0x11); key(0x41); key(0x41, True); key(0x11, True)
    type_text('简历')
    time.sleep(0.5)
    print('search chinese:', shot(h, 'search_chinese'))


if __name__ == '__main__':
    main()