import os
import re
import sys

# 7.3 里 clk-common / pinctrl-mtk-v2 这类模块，厂商版与 ACK builtin(vmlinux)
# 会导出同一批符号，modpost 直接报
#   ERROR: ... symbol 'X' exported twice. Previous export was in vmlinux
# 这是 ERROR，KBUILD_MODPOST_WARN 也压不住，必须处理。
# 做法：按报错把厂商树里对应的 EXPORT_SYMBOL* 行注释掉，
#       只保留 vmlinux 的那份导出 —— 厂商版额外导出的 MTK 扩展 API 不受影响。
log = sys.argv[1]
kdm = sys.argv[2]

pat = re.compile(r"symbol '([A-Za-z_]\w*)' exported twice\.\s*Previous export was in vmlinux")
syms = set()
for ln in open(log, encoding="utf-8", errors="replace"):
    m = pat.search(ln)
    if m:
        syms.add(m.group(1))

if not syms:
    print("no exported-twice-vs-vmlinux symbol found")
    sys.exit(0)

print("dedupe targets(%d): %s" % (len(syms), " ".join(sorted(syms))))
n = 0
for root, _, files in os.walk(kdm):
    for fn in files:
        if not fn.endswith(".c"):
            continue
        p = os.path.join(root, fn)
        try:
            s = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        if "EXPORT_SYMBOL" not in s:
            continue
        out, hit = [], 0
        for ln in s.splitlines(True):
            m = re.match(r"\s*EXPORT_SYMBOL(?:_GPL|_NS)?\(([^)]*)\)", ln)
            if m:
                names = [x.strip() for x in m.group(1).split(",")]
                if any(x in syms for x in names):
                    out.append("/* k73 dedupe: %s */\n" % ln.strip())
                    hit += 1
                    continue
            out.append(ln)
        if hit:
            open(p, "w", encoding="utf-8", newline="").write("".join(out))
            n += hit
            print("  dedupe %-62s %d" % (os.path.relpath(p, kdm), hit))

print("dedupe lines:", n)
