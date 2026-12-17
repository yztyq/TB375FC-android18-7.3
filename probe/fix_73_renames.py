#!/usr/bin/env python3
"""7.3 内核 API 改名 / 字段搬迁的批量就地修正。

只改厂商树里的 .c/.h，纯文本替换，天然幂等（改完就再也匹配不到）。
每一条规则的依据都来自 CI 编译日志里 clang 自己给的
「did you mean ...?」提示，不是猜的：

  thermal_pressure         -> th_pressure          (struct rq 字段改名)
  android_vendor_data1     -> android_oem_data1    (struct rq 字段改名)
  h_nr_running             -> h_nr_runnable        (struct cfs_rq 字段改名)
  cpu_capacity_orig        -> cpu_capacity         (struct rq 字段删除)
  .probe_new =             -> .probe =             (i2c_driver 回调改名)
  ../../tee/xxx.h          -> tee/xxx.h            (tee/teei 目录层级搬动)
  X->util_est.enqueued     -> X->util_est          (struct sched_avg 的 util_est 由结构体拍平成 u32)
  struct util_est x = e    -> unsigned int x = e
"""

import os
import re
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
SKIP_DIRS = {".git"}

# (说明, 适用后缀, 正则, 替换)
RULES = [
    ("struct rq 的 thermal_pressure -> th_pressure", (".c", ".h"),
     r"\bthermal_pressure\b", "th_pressure"),

    ("struct rq 的 android_vendor_data1 -> android_oem_data1", (".c", ".h"),
     r"\bandroid_vendor_data1\b", "android_oem_data1"),

    ("cfs_rq 的 h_nr_running -> h_nr_runnable", (".c", ".h"),
     r"\bh_nr_running\b", "h_nr_runnable"),

    ("struct rq 的 cpu_capacity_orig -> cpu_capacity", (".c", ".h"),
     r"\bcpu_capacity_orig\b", "cpu_capacity"),

    ("i2c_driver.probe_new -> probe", (".c",),
     r"\.probe_new(\s*)=", r".probe\1="),

    ("tee/teei 的 ../../tee 相对包含改成一层的 tee/", (".c", ".h"),
     r'#include\s+"\.\./\.\./tee/', '#include "tee/'),

    ("sched_avg.util_est.enqueued -> sched_avg.util_est", (".c", ".h"),
     r"\.util_est\.enqueued\b", ".util_est"),

    ("sched_avg.util_est.ewma -> sched_avg.util_est", (".c", ".h"),
     r"\.util_est\.ewma\b", ".util_est"),

    ("struct util_est 变量声明改成 u32", (".c", ".h"),
     r"\bstruct\s+util_est\s+(\w+)\s*=", r"unsigned int \1 ="),
]


def main():
    total = {name: 0 for name, *_ in RULES}
    touched = set()
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            ext = os.path.splitext(fn)[1]
            if ext not in (".c", ".h", ".S", ".dts", ".dtsi"):
                continue
            path = os.path.join(dirpath, fn)
            try:
                with open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
                    src = f.read()
            except OSError:
                continue
            out = src
            for name, exts, pat, rep in RULES:
                if ext not in exts:
                    continue
                out, n = re.subn(pat, rep, out)
                if n:
                    total[name] += n
                    touched.add(path)
            if out != src:
                with open(path, "w", encoding="utf-8", errors="surrogateescape") as f:
                    f.write(out)

    print("== fix_73_renames 结果 ==")
    for name, *_ in RULES:
        print("  %-52s %d" % (name, total[name]))
    print("  改动文件数: %d" % len(touched))


if __name__ == "__main__":
    main()
