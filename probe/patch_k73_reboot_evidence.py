#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""K73 #196：重启前留证 —— 把 kmsg 写进 ATF 会随 expdb 转储的 DRAM pstore 区 + SRAM 标记。

依据（2026-01-01 读版8数据1）：
  - ATF 看门狗转储里 cpu0 pc 落在 machine_restart+0x50（"Reboot failed -- System halted" 后的死循环），
    即内核跑到了重启流程，只是 do_kernel_restart() 没能复位，最后被 32.5s 硬件看门狗掐掉；
  - expdb 的 kedump 块列了 SYS_PSTORE_RAW = PA 0x48090000 长度 0xe0000：原厂 6.1 内核的完整
    printk（"init: Loading module ..."）就从这里被 LK/ATF 带进了 expdb；
  - 所以 7.3 内核只要在重启前把 printk 环文本抄进 0x48090000，下一次导 expdb 就能看到
    "重启前最后一段内核日志"（含 init 报错行），同时用 SRAM 0x11D800+0x200 写一个
    "K73REBOOT|tag|cmd|lr|t" 小标记（连同调用者 LR、cmd 字符串、开机秒数）。

改动：
  kernel/reboot.c          : 加 k73_evid_store()（core_initcall 里 ioremap 两个窗口；用
                             kmsg_dump_rewind()/kmsg_dump_get_line() 逐行抄到 DRAM），
                             并在 kernel_restart() 入口调用；
  arch/arm64/kernel/process.c : 在 machine_restart() 入口调用（覆盖 panic→emergency_restart 路径）。

用法：python3 patch_k73_reboot_evidence.py <common 树根>
幂等：已含标记 'k73_evid_store' 直接跳过。
"""
import io
import os
import sys

MARK = "k73_evid_store"

HELPER = r'''
/* ---- k73 reboot evidence (probe/patch_k73_reboot_evidence.py) ---------------- */
#include <linux/io.h>
#include <linux/timekeeping.h>
#include <linux/sprintf.h>
#include <asm/memory.h>

#define K73_EVID_DRAM_PA	0x48090000UL
#define K73_EVID_DRAM_SZ	0xE0000UL
#define K73_EVID_SRAM_PA	0x11D800UL
#define K73_EVID_SRAM_SZ	0x400UL
#define K73_EVID_SRAM_OFF	0x200UL

static void __iomem *k73_evid_sram;

static int __init k73_evid_map(void)
{
	k73_evid_sram = ioremap(K73_EVID_SRAM_PA, K73_EVID_SRAM_SZ);
	return 0;
}
core_initcall(k73_evid_map);

void k73_evid_store(const char *tag, const char *cmd, unsigned long lr)
{
	static char line[1024];
	struct kmsg_dump_iter iter;
	size_t len, w = 0;
	char hdr[200];
	int hl;
	char *dram = (char *)__va((phys_addr_t)K73_EVID_DRAM_PA);
	void __iomem *sram = k73_evid_sram;

	if (!sram)
		sram = ioremap(K73_EVID_SRAM_PA, K73_EVID_SRAM_SZ);

	hl = scnprintf(hdr, sizeof(hdr), "K73EVID|%s|cmd=%s|lr=%px|t=%llus|\n",
		       tag, cmd ? cmd : "(null)", (void *)lr,
		       (unsigned long long)ktime_get_boottime_seconds());
	memcpy(dram, hdr, hl);
	w = hl;
	kmsg_dump_rewind(&iter);
	while (w + sizeof(line) + 32 < K73_EVID_DRAM_SZ &&
	       kmsg_dump_get_line(&iter, true, line, sizeof(line), &len) &&
	       len > 0) {
		memcpy(dram + w, line, len);
		w += len;
	}
	memcpy(dram + w, "\nK73EVIDEND\n", 12);
	if (sram) {
		hl = scnprintf(hdr, sizeof(hdr), "K73REBOOT|%s|cmd=%s|lr=%px|t=%llu|",
			       tag, cmd ? cmd : "(null)", (void *)lr,
			       (unsigned long long)ktime_get_boottime_seconds());
		if (hl > (int)(K73_EVID_SRAM_SZ - K73_EVID_SRAM_OFF))
			hl = (int)(K73_EVID_SRAM_SZ - K73_EVID_SRAM_OFF);
		memcpy_toio(sram + K73_EVID_SRAM_OFF, hdr, hl);
	}
}
/* ---------------------------------------------------------------------- */
'''

REBOOT_INC_ANCHOR = "#include <trace/hooks/reboot.h>\n"
REBOOT_INC_ADD = (
    "#include <trace/hooks/reboot.h>\n"
    "#include <linux/kmsg_dump.h>\n"
    + HELPER
)
REBOOT_CALL_ANCHOR = "void kernel_restart(char *cmd)\n{\n\tkernel_restart_prepare(cmd);\n"
REBOOT_CALL_NEW = (
    "void kernel_restart(char *cmd)\n{\n"
    "\tk73_evid_store(\"kernel_restart\", cmd, (unsigned long)__builtin_return_address(0));\n"
    "\tkernel_restart_prepare(cmd);\n"
)

PROC_DECL_ANCHOR = "void machine_restart(char *cmd)\n{\n"
PROC_DECL_NEW = (
    "extern void k73_evid_store(const char *tag, const char *cmd, unsigned long lr);\n"
    "void machine_restart(char *cmd)\n{\n"
    "\tk73_evid_store(\"machine_restart\", cmd, (unsigned long)__builtin_return_address(0));\n"
)


def patch_once(path, done_marker, anchor, new, what):
    """在 path 里把 anchor 换成 new；done_marker 已在文件里则跳过。"""
    with io.open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
        src = f.read()
    if done_marker in src:
        print("  %s 已完成（%s 在位），跳过" % (what, done_marker[:40]))
        return False
    n = src.count(anchor)
    if n != 1:
        raise SystemExit("%s 锚点出现 %d 次（期望 1）：%r" % (what, n, anchor[:60]))
    src = src.replace(anchor, new, 1)
    if src.count("{") != src.count("}"):
        raise SystemExit("%s 大括号不平衡，放弃写入" % what)
    with io.open(path, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(src)
    print("  %s 打好" % what)
    return True


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    common = sys.argv[1]
    rb = os.path.join(common, "kernel", "reboot.c")
    pc = os.path.join(common, "arch", "arm64", "kernel", "process.c")
    for p in (rb, pc):
        if not os.path.isfile(p):
            raise SystemExit("缺文件: %s" % p)
    # reboot.c：先插 helper 整段（含 kmsg_dump.h），再补 kernel_restart 入口调用
    patch_once(rb, "K73_EVID_DRAM_PA", REBOOT_INC_ANCHOR, REBOOT_INC_ADD,
               "kernel/reboot.c helper")
    patch_once(rb, 'k73_evid_store("kernel_restart"', REBOOT_CALL_ANCHOR,
               REBOOT_CALL_NEW, "kernel/reboot.c kernel_restart call")
    # arm64 process.c：machine_restart 入口调用（extern 声明 + 调用一起插）
    patch_once(pc, 'k73_evid_store("machine_restart"', PROC_DECL_ANCHOR,
               PROC_DECL_NEW, "arch/arm64/kernel/process.c machine_restart call")


if __name__ == "__main__":
    main()
