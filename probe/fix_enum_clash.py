#!/usr/bin/env python3
"""把厂商树里与 7.3 主树撞名的枚举值就地改名。

7.3 的 include/net/xdp.h 里有 enum xdp_mem_type { ... MEM_TYPE_MAX }，
厂商 drivers/media/platform/mtk-vcodec/vcodec_ipi_msg.h 的
enum vcodec_mem_type 也以 MEM_TYPE_MAX 结尾（= 0xFFFFFFFF），
任何同时看见两个头的 TU 都会报
    error: redefinition of enumerator 'MEM_TYPE_MAX'

改法：厂商侧整个符号改名，引用一起改，不动 7.3。

用法：fix_enum_clash.py <厂商树根目录>
"""
import os
import re
import sys

# 旧名 -> 新名（只改厂商代码里的写法）
RENAMES = [
    ("MEM_TYPE_MAX", "VCODEC_MEM_TYPE_MAX"),
]

# 按文件定点改写（7.3 结构体字段改名，影响面要控制住，不能全局 sed）
# (路径后缀, 正则, 替换, 说明)
TARGETED = [
    (
        "drivers/spi/spi-mt65xx.c",
        re.compile(r"\bspi->master\b"),
        "spi->controller",
        "7.3 把 struct spi_device.master 改名 controller",
    ),
    (
        "drivers/spi/spi-mt65xx.c",
        re.compile(r"(\w+)->spi->master\b"),
        r"\1->spi->controller",
        "同上，mem->spi->master 这种二级引用",
    ),
]


def main():
    root = sys.argv[1]
    total = 0
    for old, new in RENAMES:
        pat = re.compile(r"\b%s\b" % old)
        hit_files = 0
        hit_count = 0
        for dirpath, _dirnames, filenames in os.walk(root):
            for fn in filenames:
                if not fn.endswith((".c", ".h", ".dts", ".dtsi")):
                    continue
                path = os.path.join(dirpath, fn)
                try:
                    with open(path, "r", encoding="utf-8", errors="ignore") as f:
                        text = f.read()
                except OSError:
                    continue
                new_text, n = pat.subn(new, text)
                if n:
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(new_text)
                    hit_files += 1
                    hit_count += n
        print("%-16s -> %-24s %d 处 / %d 文件" % (old, new, hit_count, hit_files))
        total += hit_count

    for suffix, pat, repl, note in TARGETED:
        hit_files = 0
        hit_count = 0
        for dirpath, _dirnames, filenames in os.walk(root):
            for fn in filenames:
                path = os.path.join(dirpath, fn)
                if not path.replace("\\", "/").endswith(suffix):
                    continue
                try:
                    with open(path, "r", encoding="utf-8", errors="ignore") as f:
                        text = f.read()
                except OSError:
                    continue
                new_text, n = pat.subn(repl, text)
                if n:
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(new_text)
                    hit_files += 1
                    hit_count += n
        print("%-60s %d 处 / %d 文件  (%s)" % (suffix, hit_count, hit_files, note))
        total += hit_count

    print("定点改写合计 %d 处" % total)


if __name__ == "__main__":
    main()
