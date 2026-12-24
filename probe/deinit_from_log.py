import os
import re
import sys

# 从 modpost 日志里捞出 "section mismatch in reference: X (section: .text) -> Y (section: .init.text)"
# 的目标符号 Y，把它们定义处的 __init 去掉，反复直到不再 mismatch。
# 为什么去 Y 而不是去 X：X 是真正在跑的回调（probe），Y 是被它调用的辅助函数，
# 去掉 Y 的 __init 只会让 Y 常驻内存，不会改变驱动行为。
log = sys.argv[1]
kdm = sys.argv[2]

pat = re.compile(r"section mismatch in reference: .*?->\s*([A-Za-z_]\w*)\s*\(section:\s*\.init")
syms = set()
for ln in open(log, encoding="utf-8", errors="replace"):
    m = pat.search(ln)
    if m:
        syms.add(m.group(1))

if not syms:
    print("no mismatch target found")
    sys.exit(0)

print("targets:", " ".join(sorted(syms)))
n = 0
for root, _, files in os.walk(kdm):
    for fn in files:
        if not fn.endswith((".c", ".S")):
            continue
        p = os.path.join(root, fn)
        try:
            s = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        if "__init" not in s:
            continue
        orig = s
        hit = []
        for sym in syms:
            r = re.compile(r"\b__init\b(\s+)(%s)(\s*\()" % re.escape(sym))
            s, k = r.subn(r"\2\3", s)
            if k:
                hit.append(sym)
        if s != orig:
            open(p, "w", encoding="utf-8", newline="").write(s)
            n += 1
            print("  deinit %-60s %s" % (os.path.relpath(p, kdm), ",".join(hit)))

print("deinit files:", n)
