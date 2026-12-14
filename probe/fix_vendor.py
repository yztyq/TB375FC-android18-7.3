#!/usr/bin/env python3
"""把 MTK 6.1 厂商树里"6.1 的 kconfig 能过、7.3 的 kconfig 过不了"的写法就地修掉。

目前覆盖两类，都是 7.3 的 Kconfig 解析器收紧导致的：

1) choice 块里用 `bool "文案"` 同时表类型和提示。
   新版 kconfig 把两者拆开了，choice 里 `bool` 只算类型，提示必须是 `prompt`，
   否则报 `error: choice must have a prompt`（mtu3/Kconfig 就是这种）。

2) 同一个 Kconfig 里 `source` 了同一个文件两次。
   新版报 `error: repeated inclusion of ...`（misc/mediatek/Kconfig 的 sspm）。

用法: fix_vendor.py <kernel_device_modules 目录>
只改 Kconfig / Kconfig.* 文件，输出改过哪些文件，便于在 CI 日志里核对。
"""
import os
import re
import sys

root = sys.argv[1] if len(sys.argv) > 1 else "."
src_re = re.compile(r'^(\s*)source\s+"([^"]+)"')
choice_re = re.compile(r'^\s*choice\s*$')
bool_re = re.compile(r'^(\s*)bool\s+"([^"]+)"\s*$')

changed = []
fixed_choice = 0
fixed_dup = 0

for dirpath, _dirnames, filenames in os.walk(root):
    for fn in filenames:
        if fn != "Kconfig" and not fn.startswith("Kconfig."):
            continue
        p = os.path.join(dirpath, fn)
        try:
            lines = open(p, errors="replace").read().split("\n")
        except OSError:
            continue

        out = []
        seen_sources = set()
        touched = False
        i = 0
        while i < len(lines):
            line = lines[i]

            m = src_re.match(line)
            if m:
                key = m.group(2)
                if key in seen_sources:
                    fixed_dup += 1
                    touched = True
                    i += 1
                    continue
                seen_sources.add(key)

            if choice_re.match(line):
                j = i + 1
                while j < len(lines) and lines[j].strip() == "":
                    j += 1
                if j < len(lines):
                    mb = bool_re.match(lines[j])
                    if mb:
                        lines[j] = "%sprompt \"%s\"" % (mb.group(1), mb.group(2))
                        fixed_choice += 1
                        touched = True

            out.append(line)
            i += 1

        if touched:
            with open(p, "w") as f:
                f.write("\n".join(out))
            changed.append(os.path.relpath(p, root))

print("choice->prompt 修了 %d 处" % fixed_choice)
print("重复 source 删了 %d 处" % fixed_dup)
print("改动文件 %d 个:" % len(changed))
for c in changed[:40]:
    print("  " + c)
if not changed:
    print("  (无)")
