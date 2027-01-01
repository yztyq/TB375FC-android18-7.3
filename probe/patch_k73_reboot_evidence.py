#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""版13 补丁（@probe/patch_k73_reboot_evidence.py，v5）：

版12 的 QEMU 自检（gate12）直接抓到了 v11 为什么全空：
  arch/arm64/mm/ioremap.c 的 __ioremap_prot()：只要 pfn_is_map_memory(pfn) 为真（即目标就是
  内核的 System RAM），就 WARN "ioremap attempted on RAM pfn" 并 return NULL！
  => v11 的 ioremap_wc(0x48090000..) 在真机上拿到的是 NULL，k73_emit_all 全部跳过，一个字节都没写。
  v12 去掉 pfn_valid 门槛后，QEMU 里前 4 个 RAM 目标照样 ioremap_wc=NULL，第 5 个 0x33FFBE000
  超出 QEMU 3G 内存，ioremap 成功、memcpy_toio 触发 synchronous external abort → core_initcall panic。
v5 做法：
  1) RAM pfn（pfn_valid 两端都为真）→ 走线性映射 __va(pa) 写快照，写完
     dcache_clean_poc() + dsb() 把脏 cache 行强制回写到 DRAM（WDT 硬复位不会丢）；
  2) 非 RAM pfn（被从 memblock 移出的保留区）→ ioremap_wc() 非缓存直写，
     写入一律走 copy_to_kernel_nofault()（异常表兜底，坏地址只返回 -EFAULT，不 panic）；
  3) 只在 MT6897 真机上启用（of_machine_is_compatible("mediatek,MT6897")），QEMU dummy-virt 直接不写；
  4) 目标同 v4：0x48090000 pstore / 0x48081000 RAM_CONSOLE(4K) / 0x48170000+0x8000 minirdump /
     0xBFE00000+0x100000 atf-log-reserved / 0x33FFBE000+0x20000 log_store；小目标截断写。

（原 v4 说明）

版11 数据1 的教训：版11 内核确实又跑到了 machine_restart+0x68 的 b . 死循环，但
  K73STAGE/K73EVID/K73RTCON/K73ALIVE 在 128MB expdb 里 0 命中、pstore.img 全 0；
  ATF 仍因 mrdump 签名不匹配不做转储。怀疑 v3 的 pfn_valid() 门槛在 7.3 上把四个
  目标全判成无效（mblock map:0 的保留区可能已不在 memmap）→ 写入被静默跳过。
v4 做法（只动这一处，最小改动）：
  1) 去掉 pfn_valid 门槛：5 个目标无条件 ioremap_wc()，映射成功就 memcpy_toio 直写；
  2) 新增第 5 个目标 0x48081000（RAM_CONSOLE，0x1000，expdb 里明确有 SYS_RAMCONSOLE_RAW
     0x1000@0x48081000 的 dump 条目），小目标放不下整段快照时截断写入，保证头行 K73STAGE 在最前；
  3) 其余（快照格式 K73STAGE/K73EVID/K73RTCON + 头行 + kmsg + K73END、kthread 300ms、SRAM 标记）不变。

（原 v3 说明）

版10 数据1 的教训：
  - 内核确实跑到了 machine_restart()+0x68（"Reboot failed -- System halted" 死循环），
    但 ATF 因 mrdump 签名不匹配（!= MRDUMP11）没做内存转储，写在 0x48090000(pstore) 与
    SRAM 0x11D800 的证据一个都没被带进 expdb；
  - 而且 v2 对 DRAM 走的是 __va() 直接 memcpy（带 cache 的正常内存映射）：看门狗硬复位
    时脏 cache line 未必写回 DRAM，写进去的东西可能本身就没落地。

v3 做法：
  1) 所有 DRAM 目标改用 ioremap_wc()（Normal Non-Cacheable）后的 memcpy_toio() 直写内存，
     绕开 D-cache（ioremap_wc 在 arm64 = PROT_NORMAL_NC）。
  2) 一份快照同时写多个候选区（每个都有 pfn_valid 边界保护，QEMU 内存不够自动跳过）：
       0x48090000  pstore 区(0xe0000)          — 原通道保留
       0x48170000  minirdump(0x10000)+0x8000   — ATF kedump 表里列出的 SYS_RS_MNRD_RAW
       0xBFE00000  atf-log-reserved 2M +0x100000 — 每次崩溃 expdb 里 2M 文本区的候选来源
       0x33FFBE000 log_store mblock 256K +0x20000
     快照 = "K73STAGE|..."/"K73EVID|..."/"K73RTCON|..." 头 + kmsg 环最新 ~32KB + "\nK73END\n"。
  3) 启动阶段路标：core_initcall / device_initcall / late_initcall 各写一份 K73STAGE 快照；
     late_initcall 起 kthread "k73rtdump" 每 ~300ms 覆写一份 K73RTCON 快照；
     kernel_restart()/machine_restart() 入口写 K73EVID 快照 + SRAM 心跳/标记。
  4) 兼容旧树：CI 缓存里若已是 v2 的 reboot.c，本脚本会把旧 helper 整块换成 v3 再继续。

用法：python3 patch_k73_reboot_evidence.py <common 树根>
"""
import io
import os
import re
import sys

V5_MARK = "k73 reboot evidence v5"
OLD_BLOCK_RE = re.compile(r'/\* ---- k73 reboot evidence[^\n]*\n.*?\n/\* -{5,} \*/\n', re.S)

HELPER = r'''
/* ---- k73 reboot evidence v5 (probe/patch_k73_reboot_evidence.py) ------------- */
#include <linux/io.h>
#include <linux/timekeeping.h>
#include <linux/sprintf.h>
#include <linux/kthread.h>
#include <linux/delay.h>
#include <linux/err.h>
#include <linux/mm.h>
#include <linux/mmzone.h>
#include <asm/memory.h>
#include <asm/cacheflush.h>
#include <asm/barrier.h>
#include <linux/uaccess.h>
#include <linux/of.h>

#define K73_SRAM_PA	0x11D800UL
#define K73_SRAM_SZ	0x400UL
#define K73_SRAM_OFF	0x200UL
#define K73_BUF_SZ	0x8000

struct k73_tgt {
	phys_addr_t pa;
	unsigned long off;
	unsigned long max;
	void __iomem *va;
	bool linear;		/* true: va 是 __va() 线性映射，写完要 dcache clean */
};

static struct k73_tgt k73_tgts[] = {
	{ 0x48090000UL,  0x0UL,      0x8000UL,  NULL, false },	/* pstore */
	{ 0x48081000UL,  0x0UL,      0x1000UL,  NULL, false },	/* RAM_CONSOLE (SYS_RAMCONSOLE_RAW 4K) */
	{ 0x48170000UL,  0x8000UL,   0x8000UL,  NULL, false },	/* minirdump */
	{ 0xBFE00000UL,  0x100000UL, 0x80000UL, NULL, false },	/* atf-log-reserved */
	{ 0x33FFBE000ULL, 0x20000UL, 0x20000UL, NULL, false },	/* log_store mblock */
};

static void __iomem *k73_evid_sram;
static char k73_snap[K73_BUF_SZ];

static size_t k73_kmsg_copy_newest(char *dst, size_t cap)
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
		memcpy(dst + w, line, len);
		w += len;
	}
	return w;
}

static size_t k73_build_snap(const char *hdr, size_t hl)
{
	size_t w;

	if (hl > K73_BUF_SZ - 32)
		hl = K73_BUF_SZ - 32;
	memcpy(k73_snap, hdr, hl);
	w = hl + k73_kmsg_copy_newest(k73_snap + hl, K73_BUF_SZ - hl - 32);
	memcpy(k73_snap + w, "\nK73END\n", 8);
	return w + 8;
}

static unsigned long k73_ngtgt(void)
{
	return sizeof(k73_tgts) / sizeof(k73_tgts[0]);
}

static void k73_tgt_put(struct k73_tgt *t, const void *src, size_t len)
{
	void __iomem *dst;
	size_t n = len;

	if (!t->va)
		return;
	if (n > t->max)
		n = t->max;		/* 小目标截断写，头行永远在最前面 */
	dst = t->va + t->off;
	if (copy_to_kernel_nofault((void *)dst, src, n))
		return;			/* 坏地址/未映射：异常表兜底，不 panic */
	if (t->linear) {
		dcache_clean_poc((unsigned long)dst, (unsigned long)dst + n);
		dsb(sy);
	}
}

static void k73_emit_all(size_t len)
{
	unsigned long i;

	mb();
	for (i = 0; i < k73_ngtgt(); i++)
		k73_tgt_put(&k73_tgts[i], k73_snap, len);
	mb();
}

static void k73_sram_write(const char *buf, int n)
{
	if (!k73_evid_sram)
		return;
	if (n > (int)(K73_SRAM_SZ - K73_SRAM_OFF))
		n = (int)(K73_SRAM_SZ - K73_SRAM_OFF);
	memcpy_toio(k73_evid_sram + K73_SRAM_OFF, buf, n);
}

static int __init k73_evid_map(void)
{
	unsigned long i;
	char hdr[128];
	int hl;
	size_t len;

	k73_evid_sram = ioremap(K73_SRAM_PA, K73_SRAM_SZ);
	/* 只在 MT6897 真机上写这些 DRAM 保留区；QEMU(dummy-virt) 等环境不碰，免得破坏普通内存 */
	if (!of_machine_is_compatible("mediatek,MT6897") &&
	    !of_machine_is_compatible("mediatek,mt6897"))
		goto stage;
	for (i = 0; i < k73_ngtgt(); i++) {
		phys_addr_t pa = k73_tgts[i].pa;
		size_t sz = k73_tgts[i].off + k73_tgts[i].max;

		/* v5: RAM pfn 走 __va 线性映射（ioremap_wc 对 System RAM 返回 NULL！），写完 clean cache；
		 *     非 RAM pfn（被 memblock 移出的保留区）走 ioremap_wc 非缓存直写。
		 */
		if (pfn_valid(__phys_to_pfn(pa)) &&
		    pfn_valid(__phys_to_pfn(pa + sz - 1))) {
			k73_tgts[i].va = (void __iomem *)__va(pa);
			k73_tgts[i].linear = true;
		} else {
			k73_tgts[i].va = ioremap_wc(pa, sz);
			k73_tgts[i].linear = false;
		}
	}
stage:
	hl = scnprintf(hdr, sizeof(hdr), "K73STAGE|core_initcall|t=%llus|\n",
		       (unsigned long long)ktime_get_boottime_seconds());
	len = k73_build_snap(hdr, hl);
	k73_emit_all(len);
	return 0;
}
core_initcall(k73_evid_map);

void k73_evid_store(const char *tag, const char *cmd, unsigned long lr)
{
	char hdr[200];
	int hl;
	size_t len;

	hl = scnprintf(hdr, sizeof(hdr), "K73REBOOT|%s|cmd=%s|lr=%px|t=%llu|",
		       tag, cmd ? cmd : "(null)", (void *)lr,
		       (unsigned long long)ktime_get_boottime_seconds());
	k73_sram_write(hdr, hl);
	hl = scnprintf(hdr, sizeof(hdr), "K73EVID|%s|cmd=%s|lr=%px|t=%llus|\n",
		       tag, cmd ? cmd : "(null)", (void *)lr,
		       (unsigned long long)ktime_get_boottime_seconds());
	len = k73_build_snap(hdr, hl);
	k73_emit_all(len);
}

static void k73_rtdump_once(void)
{
	char hdr[96];
	int hl;
	size_t len;

	hl = scnprintf(hdr, sizeof(hdr), "K73RTCON|t=%llus|\n",
		       (unsigned long long)ktime_get_boottime_seconds());
	len = k73_build_snap(hdr, hl);
	k73_emit_all(len);
	hl = scnprintf(hdr, sizeof(hdr), "K73ALIVE|t=%llu|bytes=%zu|",
		       (unsigned long long)ktime_get_boottime_seconds(), len);
	k73_sram_write(hdr, hl);
}

static int k73_rtdump_thread(void *p)
{
	while (!kthread_should_stop()) {
		k73_rtdump_once();
		msleep_interruptible(300);
	}
	return 0;
}

static int __init k73_stage_dev(void)
{
	char hdr[128];
	int hl;
	size_t len;

	hl = scnprintf(hdr, sizeof(hdr), "K73STAGE|device_initcall|t=%llus|\n",
		       (unsigned long long)ktime_get_boottime_seconds());
	len = k73_build_snap(hdr, hl);
	k73_emit_all(len);
	return 0;
}
device_initcall(k73_stage_dev);

static int __init k73_rtdump_start(void)
{
	struct task_struct *t;
	char hdr[128];
	int hl;
	size_t len;

	hl = scnprintf(hdr, sizeof(hdr), "K73STAGE|late_initcall|t=%llus|\n",
		       (unsigned long long)ktime_get_boottime_seconds());
	len = k73_build_snap(hdr, hl);
	k73_emit_all(len);
	t = kthread_run(k73_rtdump_thread, NULL, "k73rtdump");
	if (IS_ERR(t))
		return PTR_ERR(t);
	return 0;
}
late_initcall(k73_rtdump_start);
/* ---------------------------------------------------------------------- */
'''

REBOOT_INC_ANCHOR = "#include <trace/hooks/reboot.h>\n"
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


def readf(path):
    with io.open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
        return f.read()


def writef(path, src, what):
    if src.count("{") != src.count("}"):
        raise SystemExit("%s 大括号不平衡，放弃写入" % what)
    with io.open(path, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(src)


def patch_once(path, done_marker, anchor, new, what):
    src = readf(path)
    if done_marker in src:
        print("  %s 已完成（%s 在位），跳过" % (what, done_marker[:40]))
        return False
    n = src.count(anchor)
    if n != 1:
        raise SystemExit("%s 锚点出现 %d 次（期望 1）：%r" % (what, n, anchor[:60]))
    src = src.replace(anchor, new, 1)
    writef(path, src, what)
    print("  %s 打好" % what)
    return True


def upgrade_reboot_helper(path):
    """reboot.c: 没打过→插整段；旧版(v1..v4)已在→整块换 v5；已是 v5→跳过。"""
    src = readf(path)
    if V5_MARK in src:
        print("  kernel/reboot.c helper 已是 v5，跳过")
        return
    if "K73_EVID_DRAM_PA" in src or "k73 reboot evidence" in src:
        m = OLD_BLOCK_RE.search(src)
        if not m:
            raise SystemExit("kernel/reboot.c 有旧版 helper 但匹配不到整块，无法升级")
        src = src[:m.start()] + HELPER.lstrip("\n") + src[m.end():]
        if src.count("K73_EVID_DRAM_PA"):
            raise SystemExit("kernel/reboot.c 升级后仍残留旧宏引用")
        writef(path, src, "kernel/reboot.c helper upgrade")
        print("  kernel/reboot.c helper 旧版 -> v5 已替换")
        return
    n = src.count(REBOOT_INC_ANCHOR)
    if n != 1:
        raise SystemExit("kernel/reboot.c include 锚点出现 %d 次" % n)
    add = (REBOOT_INC_ANCHOR + "#include <linux/kmsg_dump.h>\n" + HELPER.lstrip("\n"))
    src = src.replace(REBOOT_INC_ANCHOR, add, 1)
    writef(path, src, "kernel/reboot.c helper")
    print("  kernel/reboot.c helper v5 打好")


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    common = sys.argv[1]
    rb = os.path.join(common, "kernel", "reboot.c")
    pc = os.path.join(common, "arch", "arm64", "kernel", "process.c")
    for p in (rb, pc):
        if not os.path.isfile(p):
            raise SystemExit("缺文件: %s" % p)
    upgrade_reboot_helper(rb)
    if "kmsg_dump.h" not in readf(rb)[:200000]:
        raise SystemExit("reboot.c 缺 kmsg_dump.h include")
    patch_once(rb, 'k73_evid_store("kernel_restart"', REBOOT_CALL_ANCHOR,
               REBOOT_CALL_NEW, "kernel/reboot.c kernel_restart call")
    patch_once(pc, 'k73_evid_store("machine_restart"', PROC_DECL_ANCHOR,
               PROC_DECL_NEW, "arch/arm64/kernel/process.c machine_restart call")


if __name__ == "__main__":
    main()
