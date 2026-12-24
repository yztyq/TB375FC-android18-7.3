import os
import re
import sys

# 7.3 的 modpost 把 section mismatch 当致命错误（"Section mismatches detected."）。
# 厂商 6.1 树里有一批 platform_driver 的 .probe 指向 __init 函数，
# 6.1 只是 WARNING，7.3 直接 fail 掉整个 Module.symvers 阶段（.ko 一个都不出）。
# 做法：凡是 .probe = <sym> 引用的函数，若定义处带 __init，就去掉 __init。
kdm = sys.argv[1]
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
        if ".probe" not in s or "__init" not in s:
            continue
        syms = set(re.findall(r"\.probe\s*=\s*([A-Za-z_]\w*)", s))
        if not syms:
            continue
        orig = s
        hit = []
        for sym in syms:
            pat = re.compile(r"__init\s+([A-Za-z_][\w \*]*?\b%s\s*\()" % re.escape(sym))
            s, k = pat.subn(r"\1", s)
            if k:
                hit.append("%s x%d" % (sym, k))
        if s != orig:
            open(p, "w", encoding="utf-8", newline="").write(s)
            n += 1
            print("  deinit %-62s %s" % (os.path.relpath(p, kdm), ",".join(hit)))

print("section-mismatch deinit files:", n)
