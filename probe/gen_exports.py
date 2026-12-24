import os
import re
import subprocess
import sys

# 7.3 收紧了一批原本导出的内核符号（6.1 有 EXPORT_SYMBOL，7.3 没有），
# 厂商模块因此报 "symbol 'X' undefined!"。GKI 通用做法是 ACK 侧补导出。
#
# 做法：拿 collect_und.py 产出的真实未解析清单，与 `nm vmlinux` 里
# 真实存在的符号求交集，只对交集补 EXPORT_SYMBOL_GPL；
# 不存在的符号一律不碰（碰了链接阶段会挂）。
# 生成到 ACK 的 kernel/k73_exports.c，并挂进 kernel/Makefile。
sym_file, ack_root, vmlinux = sys.argv[1], sys.argv[2], sys.argv[3]
out_c = os.path.join(ack_root, "kernel", "k73_exports.c")
mk = os.path.join(ack_root, "kernel", "Makefile")

syms = set()
for ln in open(sym_file, encoding="utf-8", errors="replace"):
    s = ln.split("\t")[0].strip()
    if s:
        syms.add(s)

if not syms:
    print("new=0 (empty symbol file)")
    sys.exit(0)

defined = set()
if os.path.exists(vmlinux):
    p = subprocess.run(["nm", vmlinux], capture_output=True, text=True)
    for ln in p.stdout.splitlines():
        f = ln.split()
        if len(f) >= 3 and f[1] in ("T", "t", "D", "d", "B", "b", "R", "r", "W", "V"):
            defined.add(f[2])

cand = set(s for s in syms if s in defined)

have = set()
if os.path.exists(out_c):
    have = set(re.findall(r"EXPORT_SYMBOL_GPL\((\w+)\);", open(out_c, encoding="utf-8").read()))

new = sorted(cand - have)
print("missing=%d in_vmlinux=%d already=%d new=%d" % (len(syms), len(cand), len(have), len(new)))
if not new:
    print("new=0")
    sys.exit(0)

body = ["/* 自动生成：7.3 收紧导出，补回厂商模块依赖的符号（k73 移植） */",
        "#include <linux/export.h>", ""]
for s in sorted(have | set(new)):
    body.append("extern void %s(void);" % s)
    body.append("EXPORT_SYMBOL_GPL(%s);" % s)
open(out_c, "w", encoding="utf-8").write("\n".join(body) + "\n")

mk_txt = open(mk, encoding="utf-8").read()
if "k73_exports.o" not in mk_txt:
    open(mk, "a", encoding="utf-8").write("\nobj-y += k73_exports.o\n")
print("wrote %s entries=%d" % (out_c, len(have | set(new))))
print("new=%d" % len(new))
