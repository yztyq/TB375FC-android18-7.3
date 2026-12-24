import os, re, subprocess, sys

# 7.3 收紧了一批原本导出的内核符号（6.1 有 EXPORT_SYMBOL，7.3 没有），
# 厂商模块因此报 undef。GKI 通用做法：ACK 侧补导出。
# 数据源不能依赖 probe.log：modpost 会 "suppressed N unresolved symbol warnings"，
# 只能看到 8 条。改为直接扫 .ko 的 UND 符号，再减去 Module.symvers 已有导出。
outk, vmlinux, ack_root, home = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
out_c = os.path.join(ack_root, "kernel", "k73_exports.c")
mk = os.path.join(ack_root, "kernel", "Makefile")

kos = []
for root, _, fs in os.walk(home):
    if "/external/kmod/" in root:
        continue
    for f in fs:
        if f.endswith(".ko"):
            kos.append(os.path.join(root, f))

und = set()
for k in kos:
    p = subprocess.run(["readelf", "-W", "--undefined-only", k],
                       capture_output=True, text=True)
    for ln in p.stdout.splitlines():
        f = ln.split()
        if len(f) >= 8 and f[6] == "UND":
            und.add(re.sub(r"@.*", "", f[7]))

exports = set()
symvers = os.path.join(outk, "Module.symvers")
if os.path.exists(symvers):
    for ln in open(symvers, errors="replace"):
        c = ln.split("\t")
        if len(c) >= 2:
            exports.add(re.sub(r"@.*", "", c[1]))

unres = und - exports
defined = set()
p = subprocess.run(["nm", vmlinux], capture_output=True, text=True)
for ln in p.stdout.splitlines():
    f = ln.split()
    if len(f) >= 3 and f[1] in ("T", "t", "D", "d", "B", "b", "R", "r", "W", "V"):
        defined.add(f[2])

cand = sorted(unres & defined)
skip = sorted(unres - defined)
print("ko=%d und=%d exports=%d unresolved=%d in-vmlinux=%d skip=%d"
      % (len(kos), len(und), len(exports), len(unres), len(cand), len(skip)))
if skip:
    print("skip(not in vmlinux):", " ".join(skip[:25]))

already, have = "", set()
if os.path.exists(out_c):
    already = open(out_c, encoding="utf-8").read()
    have = set(re.findall(r"EXPORT_SYMBOL_GPL\((\w+)\);", already))
new = [s for s in cand if s not in have]
print("new exports:", len(new))
if not new:
    sys.exit(3)

body = ["/* 自动生成：7.3 收紧导出，补回厂商模块依赖的符号（k73 移植） */",
        "#include <linux/export.h>", ""]
for s in sorted(have | set(new)):
    body.append("extern void %s(void);" % s)
    body.append("EXPORT_SYMBOL_GPL(%s);" % s)
open(out_c, "w", encoding="utf-8").write("\n".join(body) + "\n")

t = open(mk, encoding="utf-8").read()
if "k73_exports.o" not in t:
    open(mk, "a", encoding="utf-8").write("\nobj-y += k73_exports.o\n")
print("wrote", out_c, "entries:", len(have | set(new)))
