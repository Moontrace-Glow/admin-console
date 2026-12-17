# -*- coding: utf-8 -*-
"""把 admin_console.html 安全拼接进 admin_console_web.py 的 HTML 常量，并校验 JS 语法。
用法：python splice_html.py
注意：绝不能用 re.sub 传替换串（反斜杠会被当转义，破坏 JS）；改用字符串切片。"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = os.path.join(HERE, "admin_console_web.py")
HTML_FILE = os.path.join(HERE, "admin_console.html")
START, END = 'HTML = r"""', '"""\n\n\nclass Handler'


def main() -> None:
    html = open(HTML_FILE, encoding="utf-8").read()
    assert '"""' not in html, "HTML 含三引号，无法内嵌"
    src = open(PY, encoding="utf-8").read()
    i = src.index(START) + len(START)
    j = src.index(END, i)
    new = src[:i] + html + src[j:]
    open(PY, "w", encoding="utf-8").write(new)

    # 校验内嵌 HTML 的 JS 语法
    tmp = os.path.join(HERE, "_verify.html")
    open(tmp, "w", encoding="utf-8").write(html)
    r = subprocess.run(
        ["node", "-e",
         "const fs=require('fs');const s=fs.readFileSync(process.argv[1],'utf8');"
         "const m=s.match(/<script>([\\s\\S]*)<\\/script>/);"
         "try{new Function(m[1]);console.log('JS OK')}"
         "catch(e){console.log('JS ERROR:'+e.message);process.exit(1)}", tmp],
        capture_output=True, text=True)
    os.remove(tmp)
    print((r.stdout or r.stderr).strip())
    if r.returncode != 0:
        sys.exit(1)
    # 关键功能标记自检
    need = ["heartbeat", "sendBeacon", "function doOpen", "function doMove", "function doDelete"]
    missing = [k for k in need if k not in html]
    assert not missing, f"HTML 缺少关键代码: {missing}"
    print("spliced OK, all markers present")


if __name__ == "__main__":
    main()
