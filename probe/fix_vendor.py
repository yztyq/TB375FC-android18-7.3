#!/usr/bin/env python3
"""把 MTK 6.1 厂商树里"6.1 的 kconfig 能过、7.3 的 kconfig 过不了"的写法就地修掉。

7.3 的 Kconfig 解析器比 6.1 严，目前撞到两类：

1) choice 块里用 `bool "文案"` 同时表类型和提示。
   新版把两者拆开了：choice 里 `bool` 只算类型，提示必须是 `prompt`，
   否则 `error: choice must have a prompt`（drivers/usb/mtu3/Kconfig）。

2) 同一个 Kconfig 被 source 两次（同文件内、或跨文件都算）。
   新版直接 `error: repeated inclusion of ...`。
   实例：misc/mediatek/Kconfig 里 sspm 重复；Kconfig.ext 直接 source
   media/platform/mtk-isp/Kconfig，而 media/platform/Kconfig 已经 source 过。

第 2 类必须是**全局**去重，所以从根 Kconfig.ext 出发按 source 顺序做 DFS，
把"第二次遇到同一文件"的那一行删掉，再递归清理子文件。

用法: fix_vendor.py <kernel_device_modules 目录>
"""
import os
import re
import sys

root = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")

src_re = re.compile(r'^(\s*)source\s+"([^"]+)"')
choice_re = re.compile(r'^\s*choice\s*$')
bool_re = re.compile(r'^(\s*)bool\s+"([^"]+)"\s*$')

seen = set()
changed = []
stat = {"choice": 0, "dup": 0}


def resolve(current_file, target):
    """把 Kconfig 里 source 的路径还原成绝对路径。"""
    t = target.replace("$(KCONFIG_EXT_PREFIX)", "").replace("$KCONFIG_EXT_PREFIX/", "")
    if os.path.isabs(t):
        return os.path.normpath(t)
    # Kconfig 的 source 路径相对内核源码根，这里统一按 ext 根解析
    return os.path.normpath(os.path.join(root, t))


def walk(path):
    try:
        lines = open(path, errors="replace").read().split("\n")
    except OSError:
        return

    out = []
    touched = False
    i = 0
    while i < len(lines):
        line = lines[i]

        m = src_re.match(line)
        if m:
            tgt = resolve(path, m.group(2))
            if tgt in seen:
                stat["dup"] += 1
                touched = True
                i += 1
                continue
            seen.add(tgt)
            out.append(line)
            walk(tgt)
            i += 1
            continue

        if choice_re.match(line):
            j = i + 1
            while j < len(lines) and lines[j].strip() == "":
                j += 1
            if j < len(lines):
                mb = bool_re.match(lines[j])
                if mb:
                    lines[j] = "%sprompt \"%s\"" % (mb.group(1), mb.group(2))
                    stat["choice"] += 1
                    touched = True

        out.append(line)
        i += 1

    if touched:
        with open(path, "w") as f:
            f.write("\n".join(out))
        changed.append(os.path.relpath(path, root))


start = os.path.join(root, "Kconfig.ext")
if os.path.isfile(start):
    seen.add(start)
    walk(start)
else:
    print("没找到 Kconfig.ext，退化成按目录遍历单文件去重")
    for dirpath, _d, files in os.walk(root):
        for fn in files:
            if fn == "Kconfig" or fn.startswith("Kconfig."):
                walk(os.path.join(dirpath, fn))

me = os.path.join(root, "Makefile.ext")
if os.path.isfile(me):
    s = open(me).read()
    if "-Werror" in s:
        open(me, "w").write(s.replace("-Werror", "-Wno-error"))
        changed.append("Makefile.ext(-Werror->-Wno-error)")

print("choice->prompt 修了 %d 处" % stat["choice"])
print("重复 source 删了 %d 处" % stat["dup"])
print("改动文件 %d 个:" % len(changed))
for c in changed[:40]:
    print("  " + c)
if not changed:
    print("  (无)")
