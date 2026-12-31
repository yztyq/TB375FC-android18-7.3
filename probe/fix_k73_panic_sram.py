#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""K73 第 7 轮：把 panic 原因写进 SRAM（LK 会读、ATF 不会踩）。

上一轮（日志版3）结论：
  - boot.img 确实被 LK 加载（expdb 里 kernel_sz=0x00e6dfab = 15,130,539，就是我们的 gzip）；
  - 内核跑到了 C 代码（ATF 转储里 cpu0 pc 落在 machine_restart，elr_el2 在 __arm_smccc_smc）；
  - 但整段 expdb 里 0 条 7.3 文本 —— 因为 LK 只从 DRAM 0x48084000 读 4KB 内核控制台
    （日志里明写 "kedump: read SYS_RAMCONSOLE_RAW from offset 0x3000 size 0x1000"），
    而 ATF 在复位时把整个 0x48080000/0x10000 窗口先用 0xFF 抹平再写满自己的寄存器表，
    正好把内核那 4KB 盖掉（实测 win+0x3000 处就是 ATF 的 "(0x70C)=0x0" 寄存器表）。

新通道：SRAM。LK 的 ram_console 几何里给出
  sram_plat_dbg_info_addr:0x11D800, size:0x400
SRAM 不在 ATF 的 DRAM 窗口里，实测 [MBOOT_PARAMS]. wdt_status/fiq_step 这类 SRAM 字段
在复位之后仍然可读（LK 下次启动会打印）。所以我们把 panic 字符串写到 0x11D800+0x200。
同时仍然往 0x48084000 写一份（非 WDT 复位时 LK 会读到）。

实现：
  - kernel/panic.c 顶部加 include + core_initcall 里 ioremap(0x11D800, 0x400)；
  - vpanic() 里 vscnprintf 出 panic 原因后、pr_emerg 之前，写 "K73PANIC|<原因>"。
脚本幂等。用法：python3 fix_k73_panic_sram.py <common 树路径>
"""
import io
import os
import sys

MARK = "k73_panic_write"
HEAD_ANCHOR = "#include <trace/events/error_report.h>\n"

HELPER = r'''
/* ---------------- K73 panic → SRAM 探针（见 probe/fix_k73_panic_sram.py） ------------- */
#include <linux/io.h>
#include <linux/uaccess.h>
#include <asm/memory.h>

#define K73_SRAM_PA	0x11D800UL
#define K73_SRAM_SZ	0x400UL
#define K73_SRAM_OFF	0x200UL
#define K73_DDR_RAWP	0x48084000UL	/* LK 读该处 4KB 内核控制台 */

static void __iomem *k73_sram;

static int __init k73_sram_map(void)
{
	k73_sram = ioremap(K73_SRAM_PA, K73_SRAM_SZ);
	return 0;
}
core_initcall(k73_sram_map);

void k73_panic_write(const char *msg, int len)
{
	char head[24];
	int n;

	if (!msg)
		return;
	n = scnprintf(head, sizeof(head), "K73PANIC|");
	if (k73_sram) {
		memcpy_toio(k73_sram + K73_SRAM_OFF, head, n);
		if (len > 0)
			memcpy_toio(k73_sram + K73_SRAM_OFF + n, msg,
				    min(len, (int)(K73_SRAM_SZ - K73_SRAM_OFF - n)));
	}
	{
		void *p = (void *)__va((phys_addr_t)K73_DDR_RAWP);

		if (!copy_to_kernel_nofault(p, head, n) && len > 0)
			(void)copy_to_kernel_nofault((char *)p + n, msg,
						     min(len, 4096 - n));
	}
}
/* --------------------------------------------------------------------------- */
'''

CALL_ANCHOR = ("\tif (len && buf[len - 1] == '\\n')\n"
               "\t\tbuf[len - 1] = '\\0';\n")
CALL = ("\tif (len && buf[len - 1] == '\\n')\n"
        "\t\tbuf[len - 1] = '\\0';\n"
        "\n"
        "\tk73_panic_write(buf, len);\n")


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    tree = sys.argv[1]
    path = os.path.join(tree, "kernel", "panic.c")
    if not os.path.isfile(path):
        raise SystemExit("缺文件: %s" % path)
    with io.open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
        src = f.read()
    if MARK in src:
        print("  panic.c 已打过 K73 SRAM 探针，跳过")
        return
    if HEAD_ANCHOR not in src:
        raise SystemExit("panic.c 里找不到 include 锚点，源码变了")
    if CALL_ANCHOR not in src:
        raise SystemExit("panic.c 里找不到 vpanic 的 buf 收尾锚点，源码变了")
    src = src.replace(HEAD_ANCHOR, HEAD_ANCHOR + HELPER, 1)
    src = src.replace(CALL_ANCHOR, CALL, 1)
    if src.count("{") != src.count("}"):
        raise SystemExit("大括号不平衡，放弃写入")
    with io.open(path, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(src)
    print("  panic.c 打好：k73_panic_write 注入（大括号平衡 %d/%d）"
          % (src.count("{"), src.count("}")))


if __name__ == "__main__":
    main()