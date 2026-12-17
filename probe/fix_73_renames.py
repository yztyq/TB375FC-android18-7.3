#!/usr/bin/env python3
"""7.3 内核 API 改名 / 字段搬迁的批量就地修正。

只改厂商树里的 .c/.h，纯文本替换，天然幂等（改完就再也匹配不到）。
规则依据来自 CI 编译日志里 clang 的 "did you mean ...?" 提示，
以及 4c 采样步导出的 7.3 真实结构体定义：

  thermal_pressure / th_pressure -> hw_pressure   (struct rq 字段，7.3 叫 hw_pressure)
  android_vendor_data1 -> android_oem_data1       (仅 struct rq；task_group 仍是 vendor_data1)
  h_nr_running -> h_nr_runnable                   (struct cfs_rq 字段)
  cpu_capacity_orig -> cpu_capacity               (struct rq 字段)
  .probe_new = -> .probe =                        (i2c_driver 回调)
  ../../tee/xxx.h -> tee/xxx.h                    (tee/teei 目录搬层)
  .util_est.enqueued/.ewma -> .util_est           (sched_avg.util_est 已拍平为 u32)
  struct util_est x = e -> unsigned int x = e
  .num_buffers -> .max_num_buffers                (vb2_queue 改名，仅 mtk-vcodec)
  ALARMTIMER_NORESTART -> HRTIMER_NORESTART       (7.3 统一用 hrtimer 枚举)
  enum alarmtimer_restart -> enum hrtimer_restart
  clockSeqAndNode -> clock_seq_and_node           (teec_uuid 字段命名)
"""

import os
import re
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
SKIP_DIRS = {".git"}

# (说明, 适用后缀, 正则, 替换, 路径必须包含的子串 or None)
RULES = [
    ("struct rq 的 thermal_pressure/th_pressure -> hw_pressure", (".c", ".h"),
     r"\b(?:thermal_pressure|th_pressure)\b", "hw_pressure", None),

    ("struct rq 的 android_vendor_data1 -> android_oem_data1（放过 tg->）", (".c", ".h"),
     r"(?<!tg->)\bandroid_vendor_data1\b", "android_oem_data1", None),

    ("cfs_rq 的 h_nr_running -> h_nr_runnable", (".c", ".h"),
     r"\bh_nr_running\b", "h_nr_runnable", None),

    ("struct rq 的 cpu_capacity_orig -> cpu_capacity", (".c", ".h"),
     r"\bcpu_capacity_orig\b", "cpu_capacity", None),

    ("i2c_driver.probe_new -> probe", (".c",),
     r"\.probe_new(\s*)=", r".probe\1=", None),

    ("tee/teei 的 ../../tee 相对包含改成一层的 tee/", (".c", ".h"),
     r'#include\s+"\.\./\.\./tee/', '#include "tee/', None),

    ("sched_avg.util_est.enqueued -> sched_avg.util_est", (".c", ".h"),
     r"\.util_est\.enqueued\b", ".util_est", None),

    ("sched_avg.util_est.ewma -> sched_avg.util_est", (".c", ".h"),
     r"\.util_est\.ewma\b", ".util_est", None),

    ("struct util_est 变量声明改成 u32", (".c", ".h"),
     r"\bstruct\s+util_est\s+(\w+)\s*=", r"unsigned int \1 =", None),

    ("vb2_queue.num_buffers -> max_num_buffers（含 -> 和 . 两种访问）", (".c", ".h"),
     r"(->|\.)num_buffers\b", r"\1max_num_buffers", None),

    ("class_create(THIS_MODULE, name) -> class_create(name)（7.3 去掉 owner 参数）", (".c", ".h"),
     r"\bclass_create\s*\(\s*THIS_MODULE\s*,\s*", "class_create(", None),

    ("静态 struct class 里的 .owner = THIS_MODULE 删掉（7.3 struct class 无 owner）", (".c",),
     r"(?m)^[ \t]*\.owner\s*=\s*THIS_MODULE\s*,[ \t]*\r?\n", "", None),

    ("asoc_rtd_to_cpu(rtd, n)->dai -> snd_soc_rtd_to_cpu(rtd, n)（7.3 后者直接返回 dai 指针）", (".c", ".h"),
     r"\basoc_rtd_to_cpu\s*\(([^()]*)\)\s*->\s*dai\b",
     r"snd_soc_rtd_to_cpu(\1)", None),

    ("asoc_rtd_to_cpu -> snd_soc_rtd_to_cpu（7.3 已删 asoc_ 版，snd_soc_ 版返回 struct snd_soc_dai *）",
     (".c", ".h"),
     r"\basoc_rtd_to_cpu\b", "snd_soc_rtd_to_cpu", "sound/soc/mediatek"),

    ("ALARMTIMER_NORESTART -> HRTIMER_NORESTART", (".c", ".h"),
     r"\bALARMTIMER_NORESTART\b", "HRTIMER_NORESTART", None),

    ("ALARMTIMER_RESTART -> HRTIMER_RESTART", (".c", ".h"),
     r"\bALARMTIMER_RESTART\b", "HRTIMER_RESTART", None),

    ("enum alarmtimer_restart -> enum hrtimer_restart", (".c", ".h"),
     r"\balarmtimer_restart\b", "hrtimer_restart", None),

    ("teec_uuid.clockSeqAndNode -> clock_seq_and_node", (".c", ".h"),
     r"\bclockSeqAndNode\b", "clock_seq_and_node", None),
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
            for name, exts, pat, rep, need in RULES:
                if ext not in exts:
                    continue
                if need and need not in path.replace("\\", "/"):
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
        print("  %-56s %d" % (name, total[name]))
    print("  改动文件数: %d" % len(touched))


if __name__ == "__main__":
    main()
