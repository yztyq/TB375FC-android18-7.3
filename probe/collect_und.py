import os
import re
import subprocess
import sys

# 汇总「所有 .ko 的 UND 符号 - Module.symvers 已导出符号」= 真实的未解析引用集合。
# 为什么不用 modpost 的输出：modpost 有输出上限，报满会写
# "suppressed N unresolved symbol warnings because there were too many"，
# 从日志里捞只能拿到几条，用它做补导出会一直补不动。
home = sys.argv[1]
symvers = sys.argv[2]
out_path = sys.argv[3]
skip_dir = "/external/kmod/"

exported = set()
for ln in open(symvers, encoding="utf-8", errors="replace"):
    f = ln.rstrip("\n").split("\t")
    if len(f) >= 2 and f[1]:
        exported.add(f[1].split("@")[0])

kos = []
for root, dirs, files in os.walk(home):
    if skip_dir.strip("/") in root.replace(os.sep, "/"):
        continue
    for fn in files:
        if fn.endswith(".ko"):
            kos.append(os.path.join(root, fn))

und = {}
for ko in kos:
    p = subprocess.run(["nm", "-u", ko], capture_output=True, text=True)
    for ln in p.stdout.splitlines():
        f = ln.split()
        if len(f) >= 2:
            s = f[1]
            und.setdefault(s, []).append(ko)

missing = {s: m for s, m in und.items() if s not in exported}
with open(out_path, "w", encoding="utf-8") as fh:
    for s in sorted(missing):
        fh.write("%s\t%s\n" % (s, missing[s][0]))

print("ko=%d und=%d exported=%d missing_syms=%d missing_refs=%d"
      % (len(kos), len(und), len(exported), len(missing), sum(len(v) for v in missing.values())))
