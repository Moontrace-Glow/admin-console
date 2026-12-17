# 管理员控制台（Windows）

一个极简的 Windows 管理员控制台桌面工具：**浏览器界面 + 本地单文件后端**，启动自动 UAC 提权，以管理员权限执行文件操作与 CMD 命令。

## 功能

- **自动提权**：双击运行，自动弹 UAC 请求管理员权限。
- **路径操作**：粘贴文件/文件夹路径，一键「打开」「移动」「删除」。
  - 打开：用系统默认程序打开文件，或资源管理器打开目录
  - 移动：弹出 Windows 原生文件夹选择对话框，选中即移动
  - 删除：永久删除（带 3 秒倒计时二次确认）
- **CMD 终端**：下方拟真终端窗口，输入任意 CMD 命令以管理员权限执行并回显输出。
- **主题切换**：支持深色/浅色主题（默认深色）。
- **自动退出**：后端隐藏运行，关闭浏览器页面后数秒内自动退出。

## 运行方式

### 方式一：直接使用 exe（推荐）

下载 `dist/AdminConsole.exe` 双击即可。首次会弹 UAC 提权框，自动打开浏览器页面。

> 单文件程序，无需安装 Python。如果杀毒软件拦截，请放行或选择"仍要运行"。

### 方式二：从源码运行

要求：Windows + Python 3.9+（无第三方依赖）

```bash
python admin_console_web.py
```

### 重新打包 exe

```bash
pip install pyinstaller
python splice_html.py          # 把 admin_console.html 拼接进 admin_console_web.py（改前端后必跑）
python -m PyInstaller --onefile --windowed --clean --name AdminConsole admin_console_web.py
```

## 项目结构

| 文件 | 说明 |
|---|---|
| `admin_console_web.py` | 主程序：本地 HTTP 后端 + 内嵌前端，单文件零依赖 |
| `admin_console.html` | 前端页面源码（样式与交互，可独立编辑后拼接进主程序） |
| `splice_html.py` | 把 `admin_console.html` 安全拼接进 `admin_console_web.py` 的脚本（含 JS 语法校验） |
| `admin_console.py` | 早期 tkinter 桌面版（已由网页版取代，保留备查） |
| `dist/AdminConsole.exe` | 打包后的可执行文件 |

## 技术说明

- 后端仅监听 `127.0.0.1:8765`，不暴露局域网。
- 提权：`ShellExecuteW("runas")` 重启自身实现 UAC 弹窗。
- 前端：原生 JS + 内联 CSS，无任何外部依赖/CDN，离线可运行。
- 心跳机制：前端每 4 秒上报 `/api/heartbeat`，关闭页面后 `sendBeacon('/api/shutdown')` 主动通知；看门狗兜底（12 秒无心跳自动退出）。

## 接口一览（本地 HTTP）

| 路径 | 方法 | 功能 |
|---|---|---|
| `/api/open` | POST | 打开路径（默认程序/资源管理器） |
| `/api/delete` | POST | 删除文件/目录 |
| `/api/move` | POST | 移动文件/目录 |
| `/api/selectfolder` | POST | 弹出原生文件夹选择对话框 |
| `/api/cmd` | POST | 执行 CMD 命令并返回输出 |
| `/api/heartbeat` | POST | 前端心跳 |
| `/api/shutdown` | POST | 前端关闭通知 |

## 安全说明

- 本工具以管理员权限执行命令与文件操作，**仅限本机个人使用**，请谨慎操作。
- 删除操作不可恢复（直接删除，不进回收站），前端有二次确认。
- 服务仅绑定回环地址，默认拒绝外部访问。
