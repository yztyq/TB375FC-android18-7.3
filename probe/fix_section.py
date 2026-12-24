import os
import re
import sys

# 7.3 的 modpost 把 section mismatch 当致命错误（"Section mismatches detected."），
# 6.1 只是 warning。厂商树里有一批 driver 回调指到 __init 函数，
# 一旦 fatal，Module.symvers 写不出来，.ko 一个都不产出。
# 规则：凡 driver 结构体字段（.probe/.remove/.suspend/...）引用的函数，
#      若其定义用 __init 修饰，就去掉 __init。
FIELD = r"\.(?:probe|remove|suspend|resume|shutdown|pm|legacy_suspend|legacy_resume)\s*=\s*([A-Za-z_]\w*)"

kdm = sys.argv[1]
n_file = n_sym = 0

for root, _, files in os.walk(kdm):
    for fn in files:
        if not fn.endswith(".c"):
            continue
        p = os.path.join(root, fn)
        try:
            s = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        if "__init" not in s:
            continue
        syms = set(re.findall(FIELD, s))
        if not syms:
            continue
        orig = s
        hit = []
        for sym in syms:
            pat = re.compile(r"\b__init\b(\s+)(%s)(\s*\()" % re.escape(sym))
            s, k = pat.subn(r"\2\3", s)
            if k:
                hit.append("%s x%d" % (sym, k))
        if s != orig:
            open(p, "w", encoding="utf-8", newline="").write(s)
            n_file += 1
            n_sym += len(hit)
            print("  deinit %-62s %s" % (os.path.relpath(p, kdm), ",".join(hit)))

print("section-mismatch deinit: files=%d syms=%d" % (n_file, n_sym))
