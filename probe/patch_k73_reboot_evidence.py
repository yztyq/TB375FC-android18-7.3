#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""版17 补丁（@probe/patch_k73_reboot_evidence.py，v9）：

版16（v8）真机数据（2027-01-02 17:08 导出的 expdb）：
  - 版16 确实跑了 4 次（kernel_sz=0x00e84043=15,220,803），全部在 ~32.566s 被 RGU HW_WDT 复位；
  - ATF 签名槽读到的仍是 "@@"（0 个 K73 标签）—— 但 QEMU monitor 验证过 k73_sig 写 0x48082000 正常落成
    "K73ALIVE"，说明是 AP 写不到 ATF 读的地方（或被保护/偏移不同），回显通道暂不可靠；
  - ATF 现场 pc 换算 = Image+0xe14c00，反汇编+机器码比对确认是 scpi_probe（驱动 probe 阶段）
    → 内核已走过 setup_arch 与早期 initcall，不是早死；
  - ATF 启动日志：[RGU] mtk_wdt_mode_config mode=7D, LENGTH=0xf000, INTERVAL=0xfff —— 32.5s 看门狗
    是 BL31 武装的，7.3 内核这边在 init 起来前没人喂/接管（原厂 6.1 靠 mtk_wdt.ko + 用户态 watchdogd）。
v9 改动（两处）：
  1) 早期喂看门狗：start_kernel 路标起，每 1s 往 TOPRGU 的 WDT_RESTART 寄存器写 0x1971
     （与 vendor mtk_wdt_ping() 同款：base 0x1C00A000 / offset 0x08 / magic 0x1971，无需 key；
     来自基线 dtb watchdog@1c00a000 和 mtk_wdt.ko 反汇编 mov w8,#6513; str w8,[x2]）。
     喂到 boottime 150s 为止：系统正常起来后由 mtk_wdt.ko + watchdogd 接管；若还卡在核里，
     150s 停喂后约 182s 再被复位，ATF 日志仍能给出那一刻的 pc 和签名标签（延迟采样）。
     QEMU dummy-virt 没有 TOPRGU（且 0x1C00A000 在 QEMU 里是 RAM，ioremap 会 WARN），直接跳过。
  2) k73_sig 从只写 8 字节改成把 0x48082000 整页(4KB)按 8 字节重复写同一标签，
     万一 ATF 读的不是块首 8 字节也能对上（只多花 4KB memcpy + cache clean，无副作用）。

原版16 补丁（@probe/patch_k73_reboot_evidence.py，v8）：

版15（v7）的 QEMU 自检直接挂了：img15 一进 start_kernel 就没有任何输出（gate15/gate15b 都是 0 行日志）。
原因：v7 在 start_kernel 第一行就调 k73_sig("K73TOP_0") → __va(0x48082000) 写；但 arm64 的线性映射
是 setup_arch() 里 paging_init()→map_mem() 才建立的，之前的 init_pg_dir 只映射内核镜像那一段，
所以这一写立刻翻译故障（earlycon 也还没设，屏幕上一行都没有）。
v8 改动（只删一处）：去掉 start_kernel 第一行的 K73TOP_0；k73_sig 从 setup_arch 返回之后（K73SETUP）
才开始用。阶梯变为：K73SETUP → K73STG_1 → K73STG_2 → K73KINIT → K73STG_3 → K73STG_4 → K73STG_C
→ K73STG_D → K73STG_L → K73ALIVE → K73RST__ → K73MRST_；ATF 日志里如果连 K73SETUP 都没有，
就说明死在了 setup_arch 及其之前（paging_init 前后）。其余（v7 的 sig 通道、v6 的 5 目标快照和 7 路标）不变。

原版15 补丁（@probe/patch_k73_reboot_evidence.py，v7）：

版14 真机数据（2027-01-02 02:07 导出的 expdb/pstore）：
  - kernel_sz 有 2 条 0x00e83f82（版14 的 gzip，被装载两次）+ 1 条 0x00e4d5da（回刷原厂 boot）；
  - 仍是 32.56s WDT、pc 仍为 Image+0x21ff4（machine_restart+0x68 的 b . 自旋）→ 说明 machine_restart
    入口的 hook 一定被调用过且返回了（否则走不到 0x21ff4）；反汇编也确认 bl k73_evid_store 在 0x21fb4；
  - 但 expdb 里 RAMCONSOLE@0x3000 / PSTORE@0x4000 / MNRD@0xe4008 仍全 0（LK 日志明确说这 3 块是从
    0x48081000 / 0x48090000 / 0x48170000 拷出来的）；SRAM 0x11d800 里是别人的旧垃圾；全盘 0 个 K73。
  → 要么 v6 的写入根本没落地，要么这些区在复位→下次 LK kedump 之间被 bootloader 清掉/覆盖了。
v7 做法：换一条"同一场开机内就完成读回"的通道——ATF 回显签名：
  1) 新增 k73_sig(tag)：把 8 字节 ASCII 标签直接写到 0x48082000（mrdump_cblock，ATF 认的签名区），
     只用 __va 线性映射 + dcache_clean_poc + dsb，不依赖 ioremap/kmsg/时钟/OF；
  2) 每次看门狗复位时 ATF wdt_isr 都会把这 8 字节打印进 ATF runtime log：
       "mrdump_set_reboot_mode: signature mismatched <8字节> != MRDUMP11"
     这行就在 expdb 的 ATF 日志里（每次都有，之前是垃圾 BDUH@!..）。
     所以 ATF 打印出来的就是内核复位前最后经过的那个阶段：
       （v8：__va 线性映射要 setup_arch→paging_init 才有，故不再有 start_kernel 第一行的 K73TOP_0）
       K73SETUP setup_arch 返回 → K73STG_1 local_irq_enable 后
       → K73STG_2 rest_init 前 → K73KINIT kernel_init 入口 → K73STG_3 早 initcall 后
       → K73STG_4 do_basic_setup 前 → K73STG_C core → K73STG_D device → K73STG_L late
       → K73ALIVE 守护线程跑过 → K73RST__ kernel_restart 入口 → K73MRST_ machine_restart 入口
  3) v6 的 5 目标快照写入、7 个 K73STAGE 路标全部保留（万一哪次成功了还能拿到完整 kmsg）。

（以下为 v6 及更早说明）
原版14 补丁（@probe/patch_k73_reboot_evidence.py，v6）：

版13 真机数据的结论（2027-01-02 00:23 导出的 expdb/pstore）：
  - 4 条开机记录 kernel_sz 全是 0x00e83e40 = 版13 的 gzip，说明版13 确实被装载执行；
  - 还是 32.56s 看门狗复位、cpu0 pc 仍是 Image 偏移 0x21ff4（machine_restart+0x68 的 b . 自旋）；
  - 全盘仍然 0 个 K73（K73STAGE/K73EVID/... 全部 0），pstore.img 全 0；
  - ATF 日志："mmap ram_console: 0x48081000"、"mmap mrdump_cblock: 0x48082000"、
    "mrdump_set_reboot_mode: signature mismatched  != MRDUMP11"（签名区全 0）。
  v5 的写入方法本身（__va + dcache clean / ioremap_wc + nofault copy）没有问题，问题出在 v5 加的
  "只给 mediatek,MT6897 写" 这个门槛：那串字符串来自 vendor_boot 里的 dtb 片段(vb.dts)，
  但内核实际拿到的最终 FDT 根 model 是 "MT8792"（6.1 基线 oops 里 Hardware name: MT8792 (DT)），
  根 compatible 不是 mediatek,MT6897 → of_machine_is_compatible() 在真机恒为假 → 5 个目标全没映射 →
  k73_emit_all 全是空操作（只有 SRAM 那一路在写，但没人把 SRAM 带出来）。
v6 改动：
  1) 机型门槛反过来：只排除 QEMU 自检的 dummy-virt，其余环境（真机）一律映射写入；
  2) 加更早的阶段路标，挂到 init/main.c 的 4 个点（都在时钟/中断可用之后）：
       K73STAGE|start_kernel|…          （local_irq_enable 之后）
       K73STAGE|before_rest_init|…      （start_kernel 收尾、rest_init 之前）
       K73STAGE|after_early_initcall|…  （do_pre_smp_initcalls 之后）
       K73STAGE|before_do_basic_setup|… （smp_init/page_alloc_init_late 之后、do_basic_setup 之前）
     加上原有的 core_initcall / device_initcall / late_initcall，一共 7 个路标：
     只要看到第一个 start_kernel，就证明内核已经活过 setup_arch 后的整个 start_kernel；
     若 start_kernel 有、后面没有，就能把 panic 精确定位到 start_kernel 尾段；
     若一个都没有（连 start_kernel 都没有），才说明死在 start_kernel 的 local_irq_enable 之前。
  3) 映射改为 k73_do_map() 惰性一次完成；bootmark / k73_evid_store / k73_rtdump / initcall 都先用它。

（原 v5 说明）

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

V9_MARK = "k73 reboot evidence v9"
OLD_BLOCK_RE = re.compile(r'/\* ---- k73 reboot evidence[^\n]*\n.*?\n/\* -{5,} \*/\n', re.S)

HELPER = r'''
/* ---- k73 reboot evidence v9 (probe/patch_k73_reboot_evidence.py) ------------- */
#include <linux/io.h>
#include <linux/timekeeping.h>
#include <linux/sprintf.h>
#include <linux/kthread.h>
#include <linux/delay.h>
#include <linux/timer.h>
#include <linux/jiffies.h>
#include <linux/err.h>
#include <linux/mm.h>
#include <linux/mmzone.h>
#include <asm/memory.h>
#include <asm/cacheflush.h>
#include <asm/barrier.h>
#include <linux/uaccess.h>
#include <linux/of.h>
#include <linux/string.h>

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

/* ---- v7：ATF 回显签名通道 ----------------------------------------------------
 * ATF 在 wdt_isr 里会把 0x48082000(mrdump_cblock) 的 8 字节当 mrdump 签名读出来打印：
 *   "mrdump_set_reboot_mode: signature mismatched <这8字节> != MRDUMP11"
 * 这行会进 ATF runtime log -> expdb。7.3 内核没带 mrdump 驱动，那里一直是旧垃圾值。
 * 现在内核每过一个启动阶段就往这里写 8 字节 ASCII 标签，看门狗复位时 ATF 打印出来的
 * 就是"最后到达的那个阶段"。只用 __va 线性映射 + dcache clean，不依赖 ioremap/kmsg/时钟/OF。
 * 注意：必须在 setup_arch()→paging_init() 之后才能用（之前线性映射尚未建立）。
 */
#define K73_SIG_PA	0x48082000UL
#define K73_SIG_SZ	0x1000UL

void k73_sig(const char *tag)
{
	char buf[8];
	char *p = (char *)__va(K73_SIG_PA);
	unsigned long off;
	int i;

	for (i = 0; i < 8; i++) {
		if (tag && tag[i]) {
			buf[i] = tag[i];
		} else {
			for (; i < 8; i++)
				buf[i] = ' ';
			break;
		}
	}
	for (off = 0; off < K73_SIG_SZ; off += 8)
		memcpy(p + off, buf, 8);
	dcache_clean_poc((unsigned long)p, (unsigned long)p + K73_SIG_SZ);
	dsb(sy);
}

/* ---- v9: 早期喂看门狗 ----------------------------------------------------
 * 版16 真机数据：内核已跑过 setup_arch/initcalls，ATF 现场 pc 在 scpi_probe（驱动 probe 阶段），
 * 但 32.5s 被 BL31 武装的 RGU 硬件看门狗复位（[RGU] mtk_wdt_mode_config mode=7D LENGTH=0xf000
 * INTERVAL=0xfff）。原厂 6.1 靠 mtk_wdt.ko + 用户态 watchdogd 接管喂狗；7.3 GKI 在 init 起来前
 * 没人喂。v9 做法：start_kernel 路标起一个 1s 周期 timer，直接写 TOPRGU 的 WDT_RESTART 寄存器
 *（与 vendor mtk_wdt_ping() 同款：base 0x1C00A000，offset 0x08，magic 0x1971，不用 key），
 * 喂到 boottime 150s 为止：系统正常起来后交给 mtk_wdt.ko + watchdogd；若还卡在核里，停喂后
 * 约 182s 被复位，ATF 日志给出那一刻的 pc 和签名标签（延迟采样）。
 * QEMU dummy-virt 没有 TOPRGU（且 0x1C00A000 在 QEMU 里是 RAM，ioremap 会 WARN），直接跳过。
 */
#define K73_WDT_PA		0x1C00A000UL
#define K73_WDT_RESTART_OFF	0x08UL
#define K73_WDT_RESTART_MAGIC	0x1971U
#define K73_WDT_FEED_SECS	150ULL

static void __iomem *k73_wdt_va;
static struct timer_list k73_wdt_timer;
static bool k73_wdt_armed;

static void k73_wdt_kick(void)
{
	if (k73_wdt_va)
		writel(K73_WDT_RESTART_MAGIC, k73_wdt_va + K73_WDT_RESTART_OFF);
}

static void k73_wdt_timer_fn(struct timer_list *t)
{
	if (ktime_get_boottime_seconds() > K73_WDT_FEED_SECS)
		return;		/* 停止喂狗：让看门狗复位带出当时的 ATF 现场 */
	k73_wdt_kick();
	mod_timer(&k73_wdt_timer, jiffies + msecs_to_jiffies(1000));
}

static void k73_wdt_arm(void)
{
	if (k73_wdt_armed)
		return;
	k73_wdt_armed = true;
	if (of_machine_is_compatible("linux,dummy-virt") ||
	    of_machine_is_compatible("linux,dummy"))
		return;		/* QEMU 自检环境没有 TOPRGU */
	k73_wdt_va = ioremap(K73_WDT_PA, 0x100);
	if (!k73_wdt_va)
		return;
	k73_wdt_kick();
	timer_setup(&k73_wdt_timer, k73_wdt_timer_fn, 0);
	mod_timer(&k73_wdt_timer, jiffies + msecs_to_jiffies(1000));
}

static const char *k73_sig_for_tag(const char *tag)
{
	if (!tag)
		return "K73STAGE";
	if (!strcmp(tag, "start_kernel"))
		return "K73STG_1";
	if (!strcmp(tag, "before_rest_init"))
		return "K73STG_2";
	if (!strcmp(tag, "after_early_initcall"))
		return "K73STG_3";
	if (!strcmp(tag, "before_do_basic_setup"))
		return "K73STG_4";
	if (!strcmp(tag, "core_initcall"))
		return "K73STG_C";
	if (!strcmp(tag, "device_initcall"))
		return "K73STG_D";
	if (!strcmp(tag, "late_initcall"))
		return "K73STG_L";
	return "K73STAGE";
}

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

static bool k73_mapped;

static void k73_do_map(void)
{
	unsigned long i;

	if (k73_mapped)
		return;
	k73_mapped = true;
	k73_evid_sram = ioremap(K73_SRAM_PA, K73_SRAM_SZ);
	/* 版14：不能按 "mediatek,MT6897" 判机型 —— 真机最终 FDT 的 model 是 "MT8792"
	 * （6.1 基线 oops 里 Hardware name: MT8792 (DT)），根 compatible 不是 MT6897，
	 * 版13 的机型判断在真机恒为假，5 个目标一个都没映射。现在只排除 QEMU 自检的 dummy-virt。
	 */
	if (of_machine_is_compatible("linux,dummy-virt") ||
	    of_machine_is_compatible("linux,dummy"))
		return;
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
}

void k73_evid_bootmark(const char *tag)
{
	char hdr[128];
	int hl;
	size_t len;

	k73_sig(k73_sig_for_tag(tag));
	k73_do_map();
	k73_wdt_arm();
	hl = scnprintf(hdr, sizeof(hdr), "K73STAGE|%s|t=%llus|\n",
		       tag, (unsigned long long)ktime_get_boottime_seconds());
	len = k73_build_snap(hdr, hl);
	k73_emit_all(len);
}

static int __init k73_evid_map(void)
{
	k73_evid_bootmark("core_initcall");
	return 0;
}
core_initcall(k73_evid_map);

void k73_evid_store(const char *tag, const char *cmd, unsigned long lr)
{
	char hdr[200];
	int hl;
	size_t len;

	k73_sig((tag && strstr(tag, "machine")) ? "K73MRST_" : "K73RST__");
	k73_do_map();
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

	k73_sig("K73ALIVE");
	k73_do_map();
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
	k73_evid_bootmark("device_initcall");
	return 0;
}
device_initcall(k73_stage_dev);

static int __init k73_rtdump_start(void)
{
	struct task_struct *t;

	k73_evid_bootmark("late_initcall");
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
    """reboot.c: 没打过→插整段；旧版(v1..v8)已在→整块换 v9；已是 v9→跳过。"""
    src = readf(path)
    if V9_MARK in src:
        print("  kernel/reboot.c helper 已是 v9，跳过")
        return
    if "K73_EVID_DRAM_PA" in src or "k73 reboot evidence" in src:
        m = OLD_BLOCK_RE.search(src)
        if not m:
            raise SystemExit("kernel/reboot.c 有旧版 helper 但匹配不到整块，无法升级")
        src = src[:m.start()] + HELPER.lstrip("\n") + src[m.end():]
        if src.count("K73_EVID_DRAM_PA"):
            raise SystemExit("kernel/reboot.c 升级后仍残留旧宏引用")
        writef(path, src, "kernel/reboot.c helper upgrade")
        print("  kernel/reboot.c helper 旧版 -> v9 已替换")
        return
    n = src.count(REBOOT_INC_ANCHOR)
    if n != 1:
        raise SystemExit("kernel/reboot.c include 锚点出现 %d 次" % n)
    add = (REBOOT_INC_ANCHOR + "#include <linux/kmsg_dump.h>\n" + HELPER.lstrip("\n"))
    src = src.replace(REBOOT_INC_ANCHOR, add, 1)
    writef(path, src, "kernel/reboot.c helper")
    print("  kernel/reboot.c helper v9 打好")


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

    # ---- init/main.c：早期阶段路标（7 个路标的前 4 个）----
    mc = os.path.join(common, "init", "main.c")
    if not os.path.isfile(mc):
        raise SystemExit("缺文件: %s" % mc)
    src = readf(mc)
    if "k73_evid_bootmark" not in src:
        anchor = ("asmlinkage __visible __init __no_sanitize_address __noreturn __no_stack_protector\n"
                  "void start_kernel(void)\n")
        if src.count(anchor) != 1:
            raise SystemExit("init/main.c start_kernel 锚点出现 %d 次" % src.count(anchor))
        src = src.replace(anchor, "extern void k73_evid_bootmark(const char *tag);\n\n" + anchor, 1)
        writef(mc, src, "init/main.c decl")
        print("  init/main.c bootmark 声明打好")
    patch_once(mc, 'k73_evid_bootmark("start_kernel")',
               "\tearly_boot_irqs_disabled = false;\n\tlocal_irq_enable();\n",
               "\tearly_boot_irqs_disabled = false;\n\tlocal_irq_enable();\n"
               "\tk73_evid_bootmark(\"start_kernel\");\n",
               "init/main.c start_kernel 路标")
    patch_once(mc, 'k73_evid_bootmark("before_rest_init")',
               "\t/* Do the rest non-__init'ed, we're now alive */\n\trest_init();\n",
               "\t/* Do the rest non-__init'ed, we're now alive */\n"
               "\tk73_evid_bootmark(\"before_rest_init\");\n\trest_init();\n",
               "init/main.c before_rest_init 路标")
    patch_once(mc, 'k73_evid_bootmark("after_early_initcall")',
               "\tdo_pre_smp_initcalls();\n\tlockup_detector_init();\n",
               "\tdo_pre_smp_initcalls();\n\tk73_evid_bootmark(\"after_early_initcall\");\n"
               "\tlockup_detector_init();\n",
               "init/main.c after_early_initcall 路标")
    patch_once(mc, 'k73_evid_bootmark("before_do_basic_setup")',
               "\tpage_alloc_init_late();\n\n\tdo_basic_setup();\n",
               "\tpage_alloc_init_late();\n\n\tk73_evid_bootmark(\"before_do_basic_setup\");\n"
               "\tdo_basic_setup();\n",
               "init/main.c before_do_basic_setup 路标")

    # ---- v7(版15)：ATF 回显签名 k73_sig() 的声明 + 4 个新路标 ----
    src = readf(mc)
    if "extern void k73_sig(" not in src:
        if "extern void k73_evid_bootmark(const char *tag);\n" in src:
            src = src.replace("extern void k73_evid_bootmark(const char *tag);\n",
                              "extern void k73_evid_bootmark(const char *tag);\n"
                              "extern void k73_sig(const char *tag);\n", 1)
        else:
            anchor = ("asmlinkage __visible __init __no_sanitize_address __noreturn __no_stack_protector\n"
                      "void start_kernel(void)\n")
            if src.count(anchor) != 1:
                raise SystemExit("init/main.c start_kernel 锚点异常 %d" % src.count(anchor))
            src = src.replace(anchor, "extern void k73_evid_bootmark(const char *tag);\n"
                              "extern void k73_sig(const char *tag);\n\n" + anchor, 1)
        writef(mc, src, "init/main.c sig decl")
        print("  init/main.c k73_sig 声明打好")

    src = readf(mc)
    if '\tk73_sig("K73TOP_0");\n' in src:
        src = src.replace('\tk73_sig("K73TOP_0");\n', '', 1)
        writef(mc, src, "init/main.c remove TOP_0")
        print("  init/main.c 已删掉 v7 留在 start_kernel 首行的 K73TOP_0")
    patch_once(mc, 'k73_sig("K73SETUP")',
               "\tsetup_arch(&command_line);\n\tmm_core_init_early();\n",
               "\tsetup_arch(&command_line);\n\tk73_sig(\"K73SETUP\");\n\tmm_core_init_early();\n",
               "init/main.c sig SETUP")
    patch_once(mc, 'k73_sig("K73KINIT")',
               "static int __ref kernel_init(void *unused)\n{\n\tint ret;\n\n\tinit_userspace_fs();\n",
               "static int __ref kernel_init(void *unused)\n{\n\tint ret;\n\n"
               "\tk73_sig(\"K73KINIT\");\n\n\tinit_userspace_fs();\n",
               "init/main.c sig KINIT")
    patch_once(mc, 'k73_sig("K73RUNIN")',
               "\tif (ramdisk_execute_command) {\n\t\tret = run_init_process(ramdisk_execute_command);\n",
               "\tk73_sig(\"K73RUNIN\");\n\n"
               "\tif (ramdisk_execute_command) {\n\t\tret = run_init_process(ramdisk_execute_command);\n",
               "init/main.c sig RUNIN")


if __name__ == "__main__":
    main()
