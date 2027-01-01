#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""版10 补丁（@probe/patch_k73_reboot_evidence.py，v2）：

1) kernel/reboot.c：插入 k73_evid_store() —— kernel_restart() 入口把 kmsg 抄进 ATF 随
   expdb 转储的 DRAM 区 0x48090000，并往 SRAM 0x11D800+0x200 写 "K73REBOOT|tag|cmd|lr|t|"。
2) arch/arm64/kernel/process.c：machine_restart() 入口调用同一函数。
3) v2 新增【实时落盘】：kthread "k73rtdump" 每 ~300ms 把 kmsg 环里最新的一段整块刷新进
   0x48090000（头 "K73RTCON|t=..s|\n"，尾 "\nK73RTCONEND\n"），并在 SRAM 写
   "K73ALIVE|t=..|bytes=..|" 心跳。这样无论内核是走到重启函数（覆盖成 K73REBOOT / K73EVID）
   还是卡死后被 ATF 看门狗硬复位（DRAM 里留着最后一份 K73RTCON 快照），expdb 里都能看到
   内核最后跑到哪里。
   注：DRAM/0x48090000 先做 pfn_valid() 检查，QEMU 内存不够大时自动跳过写 DRAM，避免 data abort。

幂等：各段以固定标记判断是否已打过。
"""
import io
import os
import sys

HELPER = r'''
/* ---- k73 reboot evidence v2 (probe/patch_k73_reboot_evidence.py) ------------- */
#include <linux/io.h>
#include <linux/timekeeping.h>
#include <linux/sprintf.h>
#include <linux/kthread.h>
#include <linux/delay.h>
#include <linux/err.h>
#include <linux/mm.h>
#include <linux/mmzone.h>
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

static char *k73_dram_ptr(void)
{
	if (!pfn_valid(__phys_to_pfn(K73_EVID_DRAM_PA)))
		return NULL;
	return (char *)__va((phys_addr_t)K73_EVID_DRAM_PA);
}

static void k73_sram_write(const char *buf, int n)
{
	void __iomem *sram = k73_evid_sram;

	if (!sram)
		sram = ioremap(K73_EVID_SRAM_PA, K73_EVID_SRAM_SZ);
	if (!sram)
		return;
	if (n > (int)(K73_EVID_SRAM_SZ - K73_EVID_SRAM_OFF))
		n = (int)(K73_EVID_SRAM_SZ - K73_EVID_SRAM_OFF);
	memcpy_toio(sram + K73_EVID_SRAM_OFF, buf, n);
}

void k73_evid_store(const char *tag, const char *cmd, unsigned long lr)
{
	static char line[1024];
	struct kmsg_dump_iter iter;
	size_t len, w = 0;
	char hdr[200];
	int hl;
	char *dram = k73_dram_ptr();

	hl = scnprintf(hdr, sizeof(hdr), "K73REBOOT|%s|cmd=%s|lr=%px|t=%llu|",
		       tag, cmd ? cmd : "(null)", (void *)lr,
		       (unsigned long long)ktime_get_boottime_seconds());
	k73_sram_write(hdr, hl);

	if (!dram)
		return;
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
}

/* 把 kmsg 环里【最新】的一段抄进 dram（总量超过 cap 时跳过最旧的行） */
static size_t k73_kmsg_copy_newest(char *dram, size_t cap)
{
	static char line[1024];
	struct kmsg_dump_iter iter;
	size_t len, total = 0, skip, w = 0;

	kmsg_dump_rewind(&iter);
	while (kmsg_dump_get_line(&iter, true, line, sizeof(line), &len) && len > 0)
		total += len;
	skip = total > cap ? total - cap : 0;
	kmsg_dump_rewind(&iter);
	while (kmsg_dump_get_line(&iter, true, line, sizeof(line), &len) && len > 0) {
		if (skip >= len) {
			skip -= len;
			continue;
		}
		if (w + len > cap)
			break;
		memcpy(dram + w, line, len);
		w += len;
	}
	return w;
}

static void k73_rtdump_once(void)
{
	char *dram = k73_dram_ptr();
	char hdr[96];
	int hl;
	size_t w;

	if (!dram)
		return;
	hl = scnprintf(hdr, sizeof(hdr), "K73RTCON|t=%llus|\n",
		       (unsigned long long)ktime_get_boottime_seconds());
	memcpy(dram, hdr, hl);
	w = k73_kmsg_copy_newest(dram + hl, K73_EVID_DRAM_SZ - hl - 32);
	memcpy(dram + hl + w, "\nK73RTCONEND\n", 13);
	if (k73_evid_sram) {
		hl = scnprintf(hdr, sizeof(hdr), "K73ALIVE|t=%llu|bytes=%zu|",
			       (unsigned long long)ktime_get_boottime_seconds(), w);
		k73_sram_write(hdr, hl);
	}
}

static int k73_rtdump_thread(void *p)
{
	while (!kthread_should_stop()) {
		k73_rtdump_once();
		msleep_interruptible(300);
	}
	return 0;
}

static int __init k73_rtdump_start(void)
{
	struct task_struct *t;

	if (!k73_dram_ptr())
		return 0;
	t = kthread_run(k73_rtdump_thread, NULL, "k73rtdump");
	if (IS_ERR(t))
		return PTR_ERR(t);
	return 0;
}
late_initcall(k73_rtdump_start);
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
