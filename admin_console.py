# -*- coding: utf-8 -*-
"""
管理员控制台（单文件版）
- 启动时自动检测权限，非管理员则通过 UAC 提权重启自身
- 左上：文件路径输入框；右上：操作按钮组（打开 / 删除 / 复制路径）
- 下方：CMD 指令区，以管理员权限执行命令并回显输出
运行：python admin_console.py
"""
import ctypes
import os
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, scrolledtext


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def elevate_and_restart() -> None:
    """以管理员权限重新启动本脚本，成功后退出当前进程。"""
    params = f'"{sys.executable}" "{os.path.abspath(__file__)}"'
    ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
    if ret <= 32:
        messagebox.showerror("提权失败", "无法获取管理员权限，请右键以管理员身份运行。")
    sys.exit(0)


class AdminConsole(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("管理员控制台")
        self.geometry("760x560")
        self.minsize(640, 480)

        # ---- 顶部：路径输入 + 按钮组 ----
        top = tk.Frame(self)
        top.pack(fill="x", padx=8, pady=8)
        tk.Label(top, text="文件路径：").pack(side="left")
        self.path_var = tk.StringVar()
        self.path_entry = tk.Entry(top, textvariable=self.path_var, width=52)
        self.path_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.path_entry.bind("<Return>", lambda e: self.do_open())
        tk.Button(top, text="打开", command=self.do_open).pack(side="left", padx=2)
        tk.Button(top, text="删除", command=self.do_delete).pack(side="left", padx=2)
        tk.Button(top, text="复制路径", command=self.do_copy).pack(side="left", padx=2)

        # ---- 下方：CMD 指令区 ----
        cmd_frame = tk.LabelFrame(self, text="CMD（管理员权限）")
        cmd_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self.output = scrolledtext.ScrolledText(cmd_frame, height=18, state="disabled",
                                                bg="#1e1e1e", fg="#d4d4d4", font=("Consolas", 10))
        self.output.pack(fill="both", expand=True, padx=6, pady=(6, 4))

        bottom = tk.Frame(cmd_frame)
        bottom.pack(fill="x", padx=6, pady=(0, 6))
        self.cmd_var = tk.StringVar()
        tk.Entry(bottom, textvariable=self.cmd_var).pack(side="left", fill="x", expand=True)
        self.cmd_entry = bottom.winfo_children()[-1]
        self.cmd_entry.bind("<Return>", lambda e: self.run_cmd())
        tk.Button(bottom, text="运行", command=self.run_cmd).pack(side="left", padx=(4, 2))
        tk.Button(bottom, text="另开CMD窗口", command=self.open_real_cmd).pack(side="left", padx=2)

        self.log("(程序已以管理员权限运行)\n")

    # ---------- 输出 ----------
    def log(self, text: str) -> None:
        self.output.config(state="normal")
        self.output.insert("end", text)
        self.output.see("end")
        self.output.config(state="disabled")

    # ---------- 文件操作 ----------
    def get_path(self) -> str:
        return self.path_var.get().strip().strip('"')

    def do_open(self) -> None:
        path = self.get_path()
        if not path:
            messagebox.showwarning("提示", "请先输入文件路径。")
            return
        if not os.path.exists(path):
            messagebox.showerror("错误", f"路径不存在：{path}")
            return
        try:
            os.startfile(path)  # 文件用默认程序打开，目录用资源管理器打开
            self.log(f"[打开] {path}\n")
        except Exception as e:
            messagebox.showerror("错误", f"打开失败：{e}")

    def do_delete(self) -> None:
        path = self.get_path()
        if not path:
            messagebox.showwarning("提示", "请先输入文件路径。")
            return
        if not os.path.exists(path):
            messagebox.showerror("错误", f"路径不存在：{path}")
            return
        kind = "文件夹" if os.path.isdir(path) else "文件"
        if not messagebox.askyesno("确认删除", f"确定删除 {kind}？\n{path}"):
            return
        try:
            if os.path.isdir(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
            self.log(f"[删除成功] {path}\n")
        except Exception as e:
            self.log(f"[删除失败] {path}\n{e}\n")

    def do_copy(self) -> None:
        path = self.get_path()
        if path:
            self.clipboard_clear()
            self.clipboard_append(path)
            self.log(f"[已复制] {path}\n")

    # ---------- CMD 执行 ----------
    def run_cmd(self) -> None:
        cmd = self.cmd_var.get().strip()
        if not cmd:
            return
        self.cmd_var.set("")
        self.log(f"> {cmd}\n")
        try:
            p = subprocess.run(["cmd", "/c", cmd], capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW,
                               text=True, encoding="cp936", errors="replace")
            out = (p.stdout or "") + (p.stderr or "")
            self.log(out if out.strip() else "(无输出)\n")
            if p.returncode != 0:
                self.log(f"[退出码 {p.returncode}]\n")
        except Exception as e:
            self.log(f"[执行异常] {e}\n")

    def open_real_cmd(self) -> None:
        subprocess.Popen("cmd.exe", creationflags=subprocess.CREATE_NEW_CONSOLE)


def main() -> None:
    if not is_admin():
        elevate_and_restart()
    app = AdminConsole()
    app.mainloop()


if __name__ == "__main__":
    main()
