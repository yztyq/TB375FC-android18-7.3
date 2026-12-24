import os, re, subprocess, sys

# 7.3 收紧了一批原本导出的内核符号（6.1 有 EXPORT_SYMBOL，7.3 没有），
# 厂商模块因此报 "symbol 'X' undefined!"。GKI 的通用做法是 ACK 侧补导出。
# 这里不去改几十个原文件，而是在 ACK kernel/ 下生成一个 k73_exports.c：
# 对每个「modpost 说未定义 且 vmlinux 里确实存在」的符号做 extern 声明 + EXPORT_SYMBOL_GPL。
probe_log, ack_root, vmlinux = sys.argv[1], sys.argv[2], sys.argv[3]
out_c = os.path.join(ack_root, "kernel", "k73_exports.c")
mk = os.path.join(ack_root, "kernel", "Makefile")

pat = re.compile(r"symbol '([A-Za-z_]\w*)' undefined!")
syms = set()
for ln in open(probe_log, encoding="utf-8", errors="replace"):
    m = pat.search(ln)
    if m:
        syms.add(m.group(1))
if not syms:
    print("no undefined symbol in log"); sys.exit(0)

# vmlinux 里真实存在的符号（只看定义类）
defined = set()
p = subprocess.run(["nm", vmlinux], capture_output=True, text=True)
for ln in p.stdout.splitlines():
    f = ln.split()
    if len(f) >= 3 and f[1] in ("T", "t", "D", "d", "B", "b", "R", "r", "W", "V"):
        defined.add(f[2])

cand = sorted(s for s in syms if s in defined)
skip = sorted(s for s in syms if s not in defined)

already = ""
if os.path.exists(out_c):
    already = open(out_c, encoding="utf-8").read()
have = set(re.findall(r"EXPORT_SYMBOL_GPL\((\w+)\);", already))
new = [s for s in cand if s not in have]
print("undefined=%d  in-vmlinux=%d  new=%d  skip(不存在)=%d" % (len(syms), len(cand), len(new), len(skip)))
if skip:
    print("skip:", " ".join(skip[:20]))

if not new and os.path.exists(out_c):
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
print("wrote", out_c, "entries:", len(have | set(new)))
