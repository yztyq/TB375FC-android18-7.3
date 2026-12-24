import re
import sys
import os

# 7.3 兼容修：wakeup_source_create + wakeup_source_add 两步行 → register 一步
#            embedded struct 上的 add/remove → 直接摘掉（该驱动只用于指纹唤醒锁）
kdm = sys.argv[1]
pat = re.compile(r"wakeup_source_create\(\s*([^()]+?)\s*\)\s*;\s*\n\s*wakeup_source_add\([^()]*\)\s*;")
embedded = re.compile(r"^\s*wakeup_source_(add|remove)\(&")
n_conv = n_drop = 0

for root, _, files in os.walk(kdm):
    for fn in files:
        if not fn.endswith(".c"):
            continue
        p = os.path.join(root, fn)
        try:
            s = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        if "wakeup_source_add" not in s and "wakeup_source_remove" not in s:
            continue
        s2, k = pat.subn(lambda m: "wakeup_source_register(NULL, %s);" % m.group(1), s)
        out, dropped = [], 0
        for ln in s2.splitlines(True):
            if embedded.match(ln):
                out.append("/* k73: wakeup_source_add/remove on embedded struct not available */\n")
                dropped += 1
            else:
                out.append(ln)
        if k or dropped:
            open(p, "w", encoding="utf-8", newline="").write("".join(out))
            n_conv += k
            n_drop += dropped
            print("  %-70s conv=%d drop=%d" % (os.path.relpath(p, kdm), k, dropped))

print("wakeup fixes: converted=%d dropped=%d" % (n_conv, n_drop))
