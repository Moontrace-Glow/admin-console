# -*- coding: utf-8 -*-
"""
管理员控制台（网页版，单文件）
- 启动自动 UAC 提权；浏览器打开 http://127.0.0.1:8765
- 前端：路径输入框 + 操作按钮组（打开/删除/复制路径）+ CMD 指令区
- 后端：stdlib http.server，仅监听 127.0.0.1，无第三方依赖
运行：python admin_console_web.py
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST, PORT = "127.0.0.1", 8765
LAST_SEEN = time.time()   # 前端心跳时间戳，用于"关闭页面即退出后端"


def safe_print(msg: str) -> None:
    """--windowed 打包后 sys.stdout 为 None，print 需保护。"""
    if sys.stdout:
        print(msg)


def log_path() -> str:
    """日志文件位置：exe 同目录（frozen）或脚本目录。"""
    base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) \
        else os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "admin_console.log")


def log_to_file(msg: str) -> None:
    """错误落盘，便于用户复制给开发者排查。"""
    try:
        with open(log_path(), "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
    except Exception:
        pass


class BROWSEINFO(ctypes.Structure):
    _fields_ = [("hwndOwner", ctypes.c_void_p), ("pidlRoot", ctypes.c_void_p),
                ("pszDisplayName", ctypes.c_wchar_p), ("lpszTitle", ctypes.c_wchar_p),
                ("ulFlags", ctypes.c_uint), ("lpfn", ctypes.c_void_p),
                ("lpdata", ctypes.c_void_p), ("iImage", ctypes.c_int)]


class BROWSEINFO(ctypes.Structure):
    _fields_ = [("hwndOwner", ctypes.c_void_p), ("pidlRoot", ctypes.c_void_p),
                ("pszDisplayName", ctypes.c_void_p), ("lpszTitle", ctypes.c_wchar_p),
                ("ulFlags", ctypes.c_uint), ("lpfn", ctypes.c_void_p),
                ("lpdata", ctypes.c_void_p), ("iImage", ctypes.c_int)]


def select_folder_dialog() -> str:
    """弹出 Windows 原生文件夹选择对话框，返回所选路径；取消返回空串。"""
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    # x64 下必须显式声明 argtypes，否则 HWND 被按 32 位截断/扩展
    user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    ctypes.windll.shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    ctypes.windll.shell32.SHBrowseForFolderW.argtypes = [ctypes.c_void_p]
    ctypes.windll.shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    ctypes.windll.ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    try:
        ctypes.windll.ole32.CoInitializeEx(None, 0x2)   # STA：Shell 对话框要求单线程套间
    except Exception:
        pass
    owner = user32.GetForegroundWindow() or 0
    log_to_file(f"selectfolder: showing dialog (owner={owner})")
    bi = BROWSEINFO()
    # 父窗口设为当前前台窗口（浏览器），对话框显示在最前
    bi.hwndOwner = owner
    bi.lpszTitle = "选择要移动到的文件夹"
    bi.ulFlags = 0x40  # BIF_NEWDIALOGSTYLE
    buf = ctypes.create_unicode_buffer(260)
    bi.pszDisplayName = ctypes.cast(buf, ctypes.c_void_p)  # c_wchar_p 字段不能直接收 buffer
    pidl_box = {}

    # 后台线程把对话框强制置顶并拉回前台，避免被浏览器/其他窗口压住
    my_pid = os.getpid()
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def find_dialog():
        hit = []
        def cb(hwnd, _):
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value != my_pid or not user32.IsWindowVisible(hwnd):
                return True
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            if cls.value == "#32770":   # 系统对话框类，与语言无关
                hit.append(hwnd)
            return True
        user32.EnumWindows(EnumProc(cb), 0)
        return hit[0] if hit else None

    def raise_dialog():
        for _ in range(40):
            time.sleep(0.25)
            hwnd = find_dialog()
            if hwnd:
                pidl_box["hwnd"] = hwnd
                user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)  # TOPMOST, NOSIZE
                user32.ShowWindow(hwnd, 5)
                user32.SetForegroundWindow(hwnd)
                return
    threading.Thread(target=raise_dialog, daemon=True).start()

    pidl = ctypes.windll.shell32.SHBrowseForFolderW(ctypes.byref(bi))
    log_to_file(f"selectfolder: pidl={pidl!r}")
    if not pidl:
        return ""
    path = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetPathFromIDListW(pidl, path)
    ctypes.windll.ole32.CoTaskMemFree(pidl)
    return path.value


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def elevate_and_restart() -> None:
    # 打包后 sys.executable 即 exe 自身；脚本模式则传脚本路径
    target = sys.executable if getattr(sys, "frozen", False) else f'"{sys.executable}" "{os.path.abspath(__file__)}"'
    params = target
    ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
    if ret <= 32:
        if getattr(sys, "frozen", False):  # windowed exe：无控制台，用系统弹窗（零依赖）
            ctypes.windll.user32.MessageBoxW(
                None, "无法获取管理员权限，请右键以管理员身份运行。", "提权失败", 0x10)
        else:
            safe_print("提权失败，请右键以管理员身份运行。")
    sys.exit(0)


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="glass">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>管理员控制台</title>
<style>
/* ============ 尺寸变量（全局放大） ============ */
:root {
  --radius: 18px;      /* 全局圆角 */
  --btn-h: 46px;       /* 主按钮高度 */
  --fs: 14px;          /* 正文基准字号 */
  --pad: 26px;         /* 页面内边距 */
}

/* ============ 主题一：柔光玻璃（默认） ============ */
[data-theme="glass"] {
  --bg-0: linear-gradient(160deg, #EEF3FA 0%, #E4EBF6 45%, #EDF0F9 100%);
  --bg-1: rgba(255,255,255,.72);
  --bg-2: rgba(255,255,255,.58);
  --accent: #4F7DF9;
  --ok: #22A06B;
  --warn: #C98A12;
  --danger: #E5484D;
  --text: #1F2A3A;
  --text-dim: #5B6B82;
  --border: rgba(255,255,255,.65);
  --shadow: 0 10px 34px rgba(31,56,100,.14);
  --glass: blur(14px) saturate(1.4);
}

/* ============ 主题二：暗黑霓虹 ============ */
[data-theme="cyber"] {
  --bg-0: radial-gradient(1100px 500px at 85% -10%, #14213D 0%, #0A0E17 55%, #070A11 100%);
  --bg-1: rgba(16,23,38,.82);
  --bg-2: rgba(24,34,56,.85);
  --accent: #00E5FF;
  --ok: #00FF9D;
  --warn: #FFD166;
  --danger: #FF4D6D;
  --text: #E8F1FF;
  --text-dim: #7C8DB0;
  --border: rgba(0,229,255,.28);
  --shadow: 0 0 0 rgba(0,0,0,0);
  --glow: 0 0 18px rgba(0,229,255,.35);
  --glass: none;
}

/* ============ 主题三：渐变流体 ============ */
[data-theme="mesh"] {
  --bg-0: linear-gradient(-45deg, #7F7FD5, #91EAF4, #FBC2EB, #A6C1EE, #7F7FD5);
  --bg-size: 400% 400%;
  --bg-1: rgba(255,255,255,.74);
  --bg-2: rgba(255,255,255,.58);
  --accent: #6C5CE7;
  --ok: #00B894;
  --warn: #E17055;
  --danger: #D63031;
  --text: #2D2A4A;
  --text-dim: #6B6789;
  --border: rgba(255,255,255,.6);
  --shadow: 0 10px 34px rgba(108,92,231,.22);
  --glass: blur(12px);
}

/* ============ 主题四：深色终端 ============ */
[data-theme="terminal"] {
  --bg-0: #0E1116;
  --bg-1: #151A21;
  --bg-2: #1C232C;
  --accent: #38BDF8;
  --ok: #4ADE80;
  --warn: #FACC15;
  --danger: #F87171;
  --text: #E6EDF3;
  --text-dim: #8B949E;
  --border: rgba(255,255,255,.08);
  --shadow: 0 4px 16px rgba(0,0,0,.35);
  --glass: none;
}

* { box-sizing: border-box; margin: 0; padding: 0; }
html, body { height: 100%; }
body {
  background: var(--bg-0);
  background-size: var(--bg-size, 100% 100%);
  color: var(--text);
  font-family: "Segoe UI", "Microsoft YaHei", system-ui, sans-serif;
  font-size: var(--fs);
  display: flex; flex-direction: column;
  min-width: 1080px;
  transition: background .4s, color .25s;
}
[data-theme="mesh"] body { animation: meshFlow 22s ease infinite; }
@keyframes meshFlow {
  0%   { background-position: 0% 50%; }
  50%  { background-position: 100% 50%; }
  100% { background-position: 0% 50%; }
}

/* ============ 顶栏 ============ */
.topbar {
  position: relative; z-index: 10;   /* 顶栏整体抬到路径条之上，dropdown 才能逃逸出顶栏层叠上下文 */
  display: flex; align-items: center; justify-content: space-between;
  padding: 14px var(--pad); border-bottom: 1px solid var(--border);
  background: var(--bg-1); backdrop-filter: var(--glass);
}
.brand { font-size: 16px; font-weight: 600; display: flex; align-items: center; gap: 12px; }
.badge {
  font-size: 11px; color: var(--accent); border: 1px solid var(--accent);
  border-radius: 10px; padding: 2px 10px; letter-spacing: .5px;
}

/* ============ 主题切换菜单 ============ */
.theme-menu { position: relative; z-index: 300; }
.theme-btn {
  height: 40px; padding: 0 18px; font-size: 13px; border-radius: 12px;
  background: var(--bg-2); color: var(--text); border: 1px solid var(--border);
  cursor: pointer; transition: border-color .15s, color .15s;
}
.theme-btn:hover { border-color: var(--accent); color: var(--accent); }
.theme-dropdown {
  position: absolute; right: 0; top: calc(100% + 8px); z-index: 300;
  min-width: 168px; padding: 8px;
  background: var(--bg-1); border: 1px solid var(--border);
  border-radius: 14px; box-shadow: var(--shadow);
  backdrop-filter: var(--glass);
  display: none;
}
.theme-dropdown.show { display: block; animation: dropIn .18s ease; }
@keyframes dropIn { from { opacity: 0; transform: translateY(-6px); } }
.theme-dropdown button {
  display: block; width: 100%; text-align: left;
  padding: 11px 14px; border: 0; border-radius: 9px;
  background: transparent; color: var(--text); font-size: 13.5px;
  cursor: pointer; transition: background .12s, color .12s;
}
.theme-dropdown button:hover { background: var(--bg-2); color: var(--accent); }
.theme-dropdown button.active { color: var(--accent); font-weight: 600; }

/* ============ 路径操作条 ============ */
.path-bar {
  display: flex; gap: 16px; align-items: stretch;
  padding: 18px var(--pad); border-bottom: 1px solid var(--border);
  background: var(--bg-1); backdrop-filter: var(--glass);
}
.path-input-wrap {
  flex: 1; position: relative; display: flex; align-items: center;
  background: var(--bg-2); border: 1px solid var(--border);
  border-radius: var(--radius); padding: 0 8px 0 16px;
  transition: border-color .2s, box-shadow .2s;
}
.path-input-wrap:focus-within {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px rgba(79,125,249,.16), 0 0 16px rgba(79,125,249,.2);
}
.path-input {
  flex: 1; background: transparent; border: 0; outline: 0;
  color: var(--text); font-family: Consolas, "Cascadia Mono", "Courier New", monospace;
  font-size: var(--fs); padding: 14px 10px; min-width: 0;
}
.path-input::placeholder { color: var(--text-dim); }
.icon-btn {
  background: transparent; border: 0; color: var(--text-dim);
  width: 38px; height: 38px; border-radius: 10px; cursor: pointer;
  font-size: 16px; display: grid; place-items: center;
  transition: background .15s, color .15s;
}
.icon-btn:hover { background: rgba(79,125,249,.12); color: var(--accent); }

.action-group { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }

/* ============ 按钮体系：主/次/危险/幽灵 ============ */
.btn {
  border: 0; border-radius: var(--radius); padding: 0 22px; height: var(--btn-h);
  font-size: var(--fs); font-family: inherit; cursor: pointer;
  transition: filter .15s, transform .06s, box-shadow .15s, background .15s, border-color .15s;
  white-space: nowrap;
}
.btn:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.btn:active { transform: translateY(1px) scale(.98); }
.btn.primary {
  background: var(--accent); color: #06121C; font-weight: 600;
  box-shadow: 0 4px 16px rgba(79,125,249,.3);
}
.btn.primary:hover { filter: brightness(1.1); box-shadow: 0 4px 22px rgba(79,125,249,.5); }
.btn.secondary {
  background: transparent; color: var(--text);
  border: 1px solid var(--border);
}
.btn.secondary:hover { border-color: var(--accent); color: var(--accent); }
.btn.danger { background: var(--danger); color: #2B0B0B; font-weight: 600; }
.btn.danger:hover { filter: brightness(1.12); box-shadow: 0 4px 18px rgba(229,72,77,.45); }
.btn.ghost { background: transparent; color: var(--text-dim); }
.btn.ghost:hover { color: var(--text); background: rgba(127,127,127,.12); }

/* ============ 终端窗口 ============ */
.terminal {
  flex: 1; display: flex; flex-direction: column; min-height: 0;
  padding: 18px var(--pad) 22px; background: transparent;
}
.term-shell {
  flex: 1; display: flex; flex-direction: column; min-height: 0;
  background: var(--bg-2); border: 1px solid var(--border);
  border-radius: var(--radius); box-shadow: var(--shadow);
  backdrop-filter: var(--glass); overflow: hidden;
}
.term-chrome {
  display: flex; align-items: center; gap: 14px;
  padding: 12px 18px; border-bottom: 1px solid var(--border);
  background: var(--bg-1);
}
.term-dots { display: flex; gap: 8px; }
.dot { width: 13px; height: 13px; border-radius: 50%; }
.dot.red { background: #FF5F57; } .dot.yellow { background: #FEBC2E; } .dot.green { background: #28C840; }
.term-title { font-family: Consolas, "Cascadia Mono", "Courier New", monospace; font-size: 13px; color: var(--text-dim); letter-spacing: 1px; }
.term-tools { margin-left: auto; display: flex; gap: 10px; }
.term-tools .btn { height: 32px; padding: 0 14px; font-size: 13px; border-radius: 9px; }

.term-out {
  flex: 1; overflow-y: auto; padding: 18px 20px;
  font-family: Consolas, "Cascadia Mono", "Courier New", monospace;
  font-size: var(--fs); line-height: 1.75;
  white-space: pre-wrap; word-break: break-all; outline: none;
}
.term-out .ln-prompt { color: var(--accent); }
.term-out .ln-ok   { color: var(--ok); }
.term-out .ln-err  { color: var(--danger); }
.term-out .ln-warn { color: var(--warn); }
.term-out .ln-dim  { color: var(--text-dim); }
.cursor {
  display: inline-block; width: 9px; color: var(--accent);
  animation: blink 1s steps(1) infinite;
}
@keyframes blink { 50% { opacity: 0; } }

.term-input-row {
  display: flex; align-items: center; gap: 12px;
  padding: 14px 18px; border-top: 1px solid var(--border);
  background: var(--bg-1);
}
.term-prompt { color: var(--accent); font-family: Consolas, "Cascadia Mono", "Courier New", monospace; font-size: 16px; font-weight: 700; }
#cmdInput {
  flex: 1; background: transparent; border: 0; outline: 0;
  color: var(--text); font-family: Consolas, "Cascadia Mono", "Courier New", monospace; font-size: var(--fs);
}
#cmdInput::placeholder { color: var(--text-dim); }
#sendBtn { height: 40px; padding: 0 20px; border-radius: 12px; }

/* ============ Toast（左下角） ============ */
#toastWrap {
  position: fixed; left: 18px; bottom: 18px; z-index: 100;
  display: flex; flex-direction: column-reverse; gap: 10px; max-width: 340px;
}
.toast {
  padding: 13px 16px; border-radius: 14px; font-size: var(--fs);
  background: var(--bg-1); border: 1px solid var(--border);
  box-shadow: var(--shadow); border-left: 4px solid var(--text-dim);
  animation: slideIn .25s ease; backdrop-filter: var(--glass);
}
.toast.success { border-left-color: var(--ok); }
.toast.error   { border-left-color: var(--danger); }
.toast.loading { border-left-color: var(--accent); }
.toast.out { opacity: 0; transform: translateX(-12px); transition: all .3s; }
@keyframes slideIn { from { opacity: 0; transform: translateX(-16px); } }

/* ============ 弹窗（危险确认） ============ */
.overlay {
  position: fixed; inset: 0; z-index: 200;
  background: rgba(10,14,23,.55); backdrop-filter: blur(3px);
  display: none; align-items: center; justify-content: center;
}
.overlay.show { display: flex; }
.modal {
  width: 480px; max-width: calc(100vw - 40px);
  background: var(--bg-1); border: 1px solid var(--border);
  border-radius: var(--radius); box-shadow: var(--shadow); padding: 26px;
  backdrop-filter: var(--glass);
}
.modal h3 { font-size: 16px; margin-bottom: 8px; }
.modal h3.danger-title { color: var(--danger); }
.modal .target {
  font-family: Consolas, "Cascadia Mono", "Courier New", monospace; font-size: 13px;
  color: var(--text-dim); background: var(--bg-2); border-radius: 12px;
  padding: 12px 14px; margin: 14px 0; word-break: break-all;
}
.modal .field-label { font-size: 13px; color: var(--text-dim); margin-bottom: 8px; }
.modal input[type="text"] {
  width: 100%; background: var(--bg-2); border: 1px solid var(--border);
  border-radius: 12px; color: var(--text);
  font-family: Consolas, "Cascadia Mono", "Courier New", monospace;
  font-size: var(--fs); padding: 12px 14px; outline: none;
}
.modal input[type="text"]:focus { border-color: var(--accent); }
.modal-actions { display: flex; justify-content: flex-end; gap: 12px; margin-top: 20px; }

/* ============ 窄屏：按钮组换行不溢出 ============ */
@media (max-width: 1150px) {
  body { min-width: 0; }
  .path-bar { flex-direction: column; align-items: stretch; }
  .path-input-wrap { width: 100%; }
  .action-group { justify-content: flex-start; }
}
</style>
</head>
<body>

<!-- 顶栏：标题 + 主题切换 -->
<header class="topbar">
  <div class="brand">⚙ 管理员控制台 <span class="badge">ADMIN</span></div>
  <div class="theme-menu">
    <button class="theme-btn" id="themeBtn">🎨 主题 ▾</button>
    <div class="theme-dropdown" id="themeDropdown">
      <button data-theme="glass">柔光玻璃</button>
      <button data-theme="cyber">暗黑霓虹</button>
      <button data-theme="mesh">渐变流体</button>
      <button data-theme="terminal">深色终端</button>
    </div>
  </div>
</header>

<!-- 顶部操作条：左路径输入 / 右按钮组 -->
<section class="path-bar">
  <div class="path-input-wrap">
    <input id="pathInput" class="path-input" type="text"
           placeholder="粘贴文件或目录路径">
    <button class="icon-btn" id="pasteClearBtn" title="粘贴">📋</button>
  </div>
  <div class="action-group">
    <button class="btn primary"   data-act="open">打开</button>
    <button class="btn secondary" data-act="move">移动</button>
    <button class="btn danger"    data-act="delete">删除</button>
  </div>
</section>

<!-- CMD 终端区 -->
<section class="terminal">
  <div class="term-shell">
    <div class="term-chrome">
      <div class="term-dots"><span class="dot red"></span><span class="dot yellow"></span><span class="dot green"></span></div>
      <div class="term-title">CMD</div>
      <div class="term-tools">
        <button class="btn ghost" id="clearBtn">清屏</button>
        <button class="btn ghost" id="copyAllBtn">复制全部</button>
      </div>
    </div>
    <div class="term-out" id="termOut" tabindex="0"></div>
    <div class="term-input-row">
      <span class="term-prompt">&gt;</span>
      <input id="cmdInput" type="text" placeholder="输入 CMD 指令，回车执行…">
      <button class="btn primary" id="sendBtn">发送</button>
    </div>
  </div>
</section>

<!-- Toast 容器 / 危险确认弹窗 -->
<div id="toastWrap"></div>
<div class="overlay" id="confirmOverlay">
  <div class="modal">
    <h3 class="danger-title" id="confirmTitle">危险操作确认</h3>
    <div class="target" id="confirmTarget"></div>
    <div class="modal-actions">
      <button class="btn ghost" id="confirmCancel">取消 (Esc)</button>
      <button class="btn danger" id="confirmOk">确认删除</button>
    </div>
  </div>
</div>

<script>
/* ================= 基础引用 ================= */
const $ = id => document.getElementById(id);
const pathInput = $('pathInput'), cmdInput = $('cmdInput'), termOut = $('termOut');
let cursorEl = null;                 // 终端闪烁光标
let pendingAction = null;            // 待确认的危险操作 {act, path, done}

/* ================= 终端输出 ================= */
function appendLine(text, cls) {
  const span = document.createElement('span');
  if (cls) span.className = cls;
  span.textContent = text;
  termOut.appendChild(span);
  termOut.scrollTop = termOut.scrollHeight;
}
// 逐行流式渲染（模拟终端逐行打印）
function streamLines(text, cls) {
  const lines = text.replace(/\r/g, '').split('\n');
  let i = 0;
  (function next() {
    if (i < lines.length) {
      appendLine(lines[i++] + '\n', cls);
      setTimeout(next, 25);
    } else ensureCursor();
  })();
}
function ensureCursor() {
  if (!cursorEl) {
    cursorEl = document.createElement('span');
    cursorEl.className = 'cursor';
    cursorEl.textContent = '▋';
    termOut.appendChild(cursorEl);
  }
  termOut.scrollTop = termOut.scrollHeight;
}
function clearScreen() {
  termOut.innerHTML = '';
  cursorEl = null;
  appendLine('(屏幕已清空)\n', 'ln-dim');
  ensureCursor();
}

/* ================= Toast ================= */
function toast(msg, type = 'success', ms = 2600) {
  const el = document.createElement('div');
  el.className = 'toast ' + type;
  el.textContent = msg;
  $('toastWrap').appendChild(el);
  setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 320); }, ms);
}

/* ================= 后端接口（契约与 Python 版一致） ================= */
async function api(action, data) {
  try {
    const res = await fetch('/api/' + action, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data || {})
    });
    return await res.json();
  } catch (e) { return { ok: false, message: String(e) }; }
}

/* ================= 路径操作 ================= */
function getPath() { return pathInput.value.trim().replace(/^"|"$/g, ''); }

async function doOpen() {
  const p = getPath();
  if (!p) return toast('请先输入路径', 'error');
  const r = await api('open', { path: p });
  r.ok ? toast('已打开：' + p, 'success')
       : toast('打开失败：' + (r.message || ''), 'error');
}

async function doDelete() {
  const p = getPath();
  if (!p) return toast('请先输入路径', 'error');
  openConfirm('删除', `将永久删除：\n${p}`, async () => {
    const r = await api('delete', { path: p });
    r.ok ? toast('已删除：' + p, 'success')
         : toast('删除失败：' + (r.message || ''), 'error');
  });
}

/* 持久错误日志：写入终端输出区（不易错过）+ Toast 双通道 */
function logErr(text) { appendLine(text, 'ln-err'); }

async function doMove() {
  const p = getPath();
  if (!p) { toast('请先输入路径', 'error'); return; }
  appendLine('[移动] 正在弹出文件夹选择对话框…\n', 'ln-dim');
  toast('请在弹出的对话框中选择目标文件夹…', 'loading', 8000);
  const sel = await api('selectfolder');   // 后端弹 Windows 原生文件夹对话框
  if (!sel.ok) {
    const msg = '选择文件夹失败：' + (sel.message || '');
    toast(msg, 'error'); logErr('[移动] ' + msg + '\n');
    return;
  }
  if (!sel.dest) { toast('未选择文件夹，已取消', 'error'); return; }
  appendLine('[移动] 已选择目标：' + sel.dest + '\n', 'ln-dim');
  const r = await api('move', { path: p, dest: sel.dest });
  if (r.ok) { toast('已移动到：' + sel.dest, 'success'); }
  else {
    const msg = '移动失败：' + (r.message || '');
    toast(msg, 'error'); logErr('[移动] ' + msg + '\n');
  }
}

document.querySelector('.action-group').addEventListener('click', e => {
  const btn = e.target.closest('[data-act]');
  if (!btn) return;
  ({ open: doOpen, move: doMove, delete: doDelete })[btn.dataset.act]();
});
pathInput.addEventListener('keydown', e => { if (e.key === 'Enter') doOpen(); });

/* ================= 危险确认弹窗（3 秒倒计时） ================= */
function openConfirm(title, target, onOk) {
  pendingAction = { onOk };
  $('confirmTitle').textContent = title + '操作确认';
  $('confirmTarget').textContent = target;
  const ok = $('confirmOk');
  ok.disabled = true;
  let left = 3;
  ok.textContent = `确认（${left}s）`;
  const timer = setInterval(() => {
    left--;
    if (left > 0) ok.textContent = `确认（${left}s）`;
    else { clearInterval(timer); ok.disabled = false; ok.textContent = '确认'; }
  }, 1000);
  $('confirmOverlay').classList.add('show');
}
function closeConfirm() { $('confirmOverlay').classList.remove('show'); pendingAction = null; }
$('confirmCancel').addEventListener('click', closeConfirm);
$('confirmOk').addEventListener('click', () => {
  if (!pendingAction || $('confirmOk').disabled) return;
  const fn = pendingAction.onOk;
  closeConfirm();
  fn();
});

/* ================= CMD 执行 ================= */
async function runCmd() {
  const cmd = cmdInput.value.trim();
  if (!cmd) return;
  cmdInput.value = '';
  appendLine(`> ${cmd}\n`, 'ln-prompt');
  toast('执行中…', 'loading', 1200);
  const r = await api('cmd', { cmd });
  if (r.ok) {
    streamLines(r.output || '(无输出)');
    if (r.code) appendLine(`[退出码 ${r.code}]\n`, 'ln-err');
  } else {
    streamLines('[执行异常] ' + (r.message || ''), 'ln-err');
  }
}
$('sendBtn').addEventListener('click', runCmd);
cmdInput.addEventListener('keydown', e => { if (e.key === 'Enter') runCmd(); });

/* 清屏 / 复制全部 */
$('clearBtn').addEventListener('click', clearScreen);
$('copyAllBtn').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(termOut.innerText);
    toast('输出已复制', 'success');
  } catch { toast('复制失败（浏览器限制）', 'error'); }
});

/* ================= 全局快捷键 ================= */
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') closeConfirm();
  if (e.ctrlKey && (e.key === 'l' || e.key === 'L')) { e.preventDefault(); clearScreen(); }
});

/* ================= 主题切换（localStorage 持久化） ================= */
const THEME_KEY = 'admin-console-theme';
function applyTheme(name) {
  document.documentElement.dataset.theme = name;
  try { localStorage.setItem(THEME_KEY, name); } catch (e) {}
  document.querySelectorAll('#themeDropdown button').forEach(b =>
    b.classList.toggle('active', b.dataset.theme === name));
}
applyTheme((function () {
  try { return localStorage.getItem(THEME_KEY); } catch (e) { return null; }
})() || 'glass');
$('themeBtn').addEventListener('click', e => {
  e.stopPropagation();
  $('themeDropdown').classList.toggle('show');
});
document.addEventListener('click', e => {
  if (!e.target.closest('.theme-menu')) $('themeDropdown').classList.remove('show');
});
document.querySelectorAll('#themeDropdown button').forEach(b =>
  b.addEventListener('click', () => {
    applyTheme(b.dataset.theme);
    $('themeDropdown').classList.remove('show');
  }));

/* ================= 粘贴/清除小按钮 ================= */
$('pasteClearBtn').addEventListener('click', async () => {
  if (pathInput.value.trim()) { pathInput.value = ''; pathInput.focus(); return; }
  try {
    pathInput.value = await navigator.clipboard.readText();
    pathInput.focus();
  } catch { toast('浏览器拒绝读取剪贴板，请手动粘贴', 'error'); }
});

/* ================= 心跳：页面存活上报；关闭页面即退出后端 ================= */
setInterval(() => { fetch('/api/heartbeat', { method: 'POST' }).catch(() => {}); }, 4000);
window.addEventListener('pagehide', () => {
  navigator.sendBeacon('/api/shutdown');   // 页面关闭/跳转时尽力通知后端
});

/* ================= 启动提示 ================= */
appendLine('(程序已以管理员权限运行)\n', 'ln-dim');
appendLine('快捷键：Ctrl+L 清屏 · Esc 关闭弹窗\n', 'ln-dim');
ensureCursor();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")  # 禁止缓存，避免浏览器复用旧版页面
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        self._send(200, HTML, "text/html; charset=utf-8")

    def do_POST(self):
        global LAST_SEEN
        try:
            if self.path == "/api/heartbeat":      # 前端心跳：页面存活
                LAST_SEEN = time.time()
                self._send(200, b'{"ok":true}')
            elif self.path == "/api/shutdown":    # 页面关闭时 sendBeacon 触发
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                self._send(200, b'{"ok":true}')
            elif self.path == "/api/openwin":
                subprocess.Popen("cmd.exe", creationflags=subprocess.CREATE_NEW_CONSOLE)
                self._send(200, b'{"ok":true}')
            elif self.path == "/api/open":
                path = self._body().get("path", "").strip().strip('"')
                if not os.path.exists(path):
                    raise FileNotFoundError(f"路径不存在：{path}")
                os.startfile(path)
                self._send(200, b'{"ok":true}')
            elif self.path == "/api/delete":
                path = self._body().get("path", "").strip().strip('"')
                if not os.path.exists(path):
                    raise FileNotFoundError(f"路径不存在：{path}")
                shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
                self._send(200, b'{"ok":true}')
            elif self.path == "/api/selectfolder":   # 原生文件夹对话框，阻塞至用户选择
                dest = select_folder_dialog()
                log_to_file(f"selectfolder -> dest={dest!r}")  # 记录对话框返回值
                self._send(200, json.dumps({"ok": True, "dest": dest}).encode())
            elif self.path == "/api/move":
                data = self._body()  # 只读一次请求体，避免二次读取阻塞
                path = data.get("path", "").strip().strip('"')
                dest = data.get("dest", "").strip().strip('"')
                if not os.path.exists(path):
                    raise FileNotFoundError(f"源路径不存在：{path}")
                if not dest:
                    raise ValueError("目标路径为空")
                shutil.move(path, dest)
                self._send(200, b'{"ok":true}')
            elif self.path == "/api/cmd":
                cmd = self._body().get("cmd", "")
                p = subprocess.run(["cmd", "/c", cmd], capture_output=True,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
                out = (p.stdout or b"").decode("cp936", errors="replace") + \
                      (p.stderr or b"").decode("cp936", errors="replace")
                self._send(200, json.dumps(
                    {"ok": True, "output": out, "code": p.returncode}).encode())
            else:
                self._send(404, b'{"ok":false,"message":"not found"}')
        except Exception as e:
            log_to_file(f"{self.path} -> {e}")   # 落盘，便于复制给开发者
            self._send(200, json.dumps(
                {"ok": False, "message": str(e)}).encode())

    def log_message(self, *a):  # 静默访问日志
        pass


def main() -> None:
    if not is_admin():
        elevate_and_restart()
    try:
        srv = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        # 端口被旧实例占用：旧版 windowed exe 静默残留，导致新版启动失败、浏览器仍打开旧页面
        # 结束占用该端口的进程后重试绑定
        subprocess.run(
            f'for /f "tokens=5" %a in (\'netstat -ano ^| findstr ":{PORT} " ^| findstr LISTENING\') do taskkill /F /PID %a',
            shell=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        time.sleep(0.5)
        srv = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}"
    safe_print(f"管理员控制台已启动：{url}")

    def watchdog():
        # 前端心跳超时（页面已关闭/崩溃）→ 自动关闭后端
        while True:
            time.sleep(3)
            if time.time() - LAST_SEEN > 12:
                safe_print("前端已关闭，后端自动退出。")
                srv.shutdown()
                return

    threading.Thread(target=watchdog, daemon=True).start()
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()  # 1秒后自动打开浏览器
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        safe_print("\n已退出。")


if __name__ == "__main__":
    main()
