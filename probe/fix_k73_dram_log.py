#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""k73 第 5 轮诊断补丁：printk 原文直写 DRAM + start_kernel 入口路标。

背景（第 4 轮实机结论）：
  * LK 日志证明 boot.img 被正确加载：kernel_sz=0x00e6dfa5（= 日志版2 的
    15,130,533 字节），并且 "lk finished --> jump to linux kernel 64Bit"；
  * 但 expdb 里 0 条 7.3 文本、pstore 分区全 0；
  * ATF 转储里 8 个 CPU 停在 smp_send_stop / __arm_smccc_smc（内核 panic 关机路径）。
  => 内核确实跑起来了，但死在 console_initcall 之前（mboot_params 的 ram_console
     控制台要等到 console_initcall 才注册，那个阶段已经太晚，注册前的 printk
     一条都没往 DRAM 写）。

做法：
  1) 不依赖控制台：在 vprintk_store() 里把格式化结果直接追加到 PA 0x48084000
     （ram_console 64KB 窗口 0x48080000..0x4808FFFF 的尾部，ATF 只占头部）。
     LK 下次开机会整段倒进 expdb，于是从第一条 printk 起就有日志。
  2) 在 start_kernel() 入口调 k73_dram_note() 往 PA 0x4808F000 写路标，
     证明内核执行到了 init 主流程（连 printk 都还没发生时的最后一道保险）。
  3) 全部写入都用 copy_to_kernel_nofault()：万一那块物理区没进线性映射，
     只会静默失败并自动停用，不会把内核打死。

用法：
  python3 fix_k73_dram_log.py <KDM 路径> <kernel common 树路径>
  例：python3 fix_k73_dram_log.py common-modules/mediatek/kernel_device_modules-6.1 common
脚本幂等：已经打过的不会再打。
"""

import io
import os
import sys

MIRROR_BLOCK = r'''/* ---- k73-diag: printk 原文直写 DRAM，等 LK 下次开机动倒进 expdb ----
 * 不依赖 ram_console 控制台是否注册，也不依赖 /chosen、reserved-mem、pstore：
 * 每条 printk 的格式化结果直接追加到 PA 0x48084000（ram_console 64KB 窗口
 * 0x48080000..0x4808FFFF 的尾部，ATF 自己只占用窗口头部）。
 * 布局：+0 magic 'K73L'，+4 已写长度，+16 起正文。
 * 写入一律走 copy_to_kernel_nofault()：那块物理区要是没进线性映射，
 * 只会静默失败并停用镜像，不会 oops。
 */
#define K73_LOG_PA	0x48084000UL
#define K73_LOG_CAP	32768
#define K73_NOTE_PA	0x4808F000UL
#define K73_NOTE_CAP	2048
#define K73_LOG_MAGIC	0x4b37334cU

static bool k73_dram_dead;

static void k73_dram_append(unsigned long pa, u32 cap, const char *s, int n)
{
	u8 *base;
	u32 len = 0;

	if (k73_dram_dead || n <= 0)
		return;
	base = (u8 *)__va((phys_addr_t)pa);
	if (!base)
		return;
	if (copy_from_kernel_nofault(&len, base + 4, sizeof(len)) ||
	    len == 0xffffffffU || len > cap - 16)
		len = 0;
	if (len >= cap - 16)
		return;
	if (n > (int)(cap - 16 - len))
		n = (int)(cap - 16 - len);
	if (copy_to_kernel_nofault(base + 16 + len, s, n)) {
		k73_dram_dead = true;
		return;
	}
	len += (u32)n;
	{
		u32 magic = K73_LOG_MAGIC;

		(void)copy_to_kernel_nofault(base + 4, &len, sizeof(len));
		(void)copy_to_kernel_nofault(base, &magic, sizeof(magic));
	}
}

void k73_dram_note(const char *s)
{
	int n = 0;

	while (s && s[n] && n < 96)
		n++;
	k73_dram_append(K73_NOTE_PA, K73_NOTE_CAP, s, n);
}

static void k73_mirror_put(const char *s, int n)
{
	k73_dram_append(K73_LOG_PA, K73_LOG_CAP, s, n);
}

'''

CALL_BLOCK = r'''	/* k73-diag: 独立格式化一份，直写 DRAM（不经过控制台、不经过 ringbuffer） */
	{
		va_list k73_args;
		char k73_buf[240];
		int k73_n;

		va_copy(k73_args, args);
		k73_n = vsnprintf(k73_buf, sizeof(k73_buf), fmt, k73_args);
		va_end(k73_args);
		if (k73_n > 0)
			k73_mirror_put(k73_buf, k73_n);
	}
'''

CRUMB_BLOCK = r'''	{
		/* k73-diag: 路标，证明内核真的执行到了 start_kernel */
		extern void k73_dram_note(const char *s);

		k73_dram_note("K73[start_kernel-enter]\n");
	}
'''


def read_text(path):
    with io.open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
        return f.read()


def write_text(path, text):
    with io.open(path, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(text)


def ensure_include(text, include_line):
    if include_line in text:
        return text, False
    anchor = "#include <linux/kernel.h>\n"
    if anchor not in text:
        raise SystemExit("找不到 #include <linux/kernel.h>，无法插入 %s" % include_line)
    return text.replace(anchor, anchor + include_line + "\n", 1), True


def patch_printk(common, dry):
    path = os.path.join(common, "kernel", "printk", "printk.c")
    if not os.path.isfile(path):
        raise SystemExit("缺文件: %s" % path)
    text = read_text(path)
    if "k73_mirror_put" in text:
        print("  printk.c 已打过 k73 补丁，跳过")
        return False

    text, added_inc = ensure_include(text, "#include <asm/memory.h>")

    anchor = "int vprintk_store(int facility, int level,"
    if anchor not in text:
        raise SystemExit("printk.c 里找不到 vprintk_store 定义")
    # 注意：__printf(4,0) 是 vprintk_store 的属性声明，必须紧贴函数声明，
    # 所以补丁块要插在 __printf 之前，不能插在它和函数之间。
    head = "__printf(4, 0)\n" + anchor
    if head not in text:
        raise SystemExit("printk.c 里找不到 __printf(4, 0) + vprintk_store 组合锚点")
    text = text.replace(head, MIRROR_BLOCK + head, 1)

    # 在 vprintk_store 函数体的第一个 '{' 之后插入调用
    # （必须从函数签名位置往后找，不能从 MIRROR_BLOCK 往后找，
    #   否则会命中 k73_dram_append 自己的函数体）
    sig_at = text.index(anchor)
    brace = text.index("\n{\n", sig_at)
    text = text[:brace + 3] + CALL_BLOCK + text[brace + 3:]

    if dry:
        print("  [dry] printk.c %.0f -> %.0f 字节" % (os.path.getsize(path), len(text)))
        return text
    write_text(path, text)
    print("  printk.c 打好：asm/memory.h=%s，k73_dram_append/k73_dram_note + vprintk_store 注入" % added_inc)
    return True


def patch_main(common, dry):
    path = os.path.join(common, "init", "main.c")
    if not os.path.isfile(path):
        raise SystemExit("缺文件: %s" % path)
    text = read_text(path)
    if "k73_dram_note" in text:
        print("  init/main.c 已打过路标，跳过")
        return False

    anchor = "\tchar *command_line;\n\tchar *after_dashes;\n"
    if anchor not in text:
        raise SystemExit("init/main.c 里找不到 start_kernel 开头锚点")
    text = text.replace(anchor, anchor + CRUMB_BLOCK, 1)

    if dry:
        print("  [dry] main.c %.0f -> %.0f 字节" % (os.path.getsize(path), len(text)))
        return text
    write_text(path, text)
    print("  init/main.c 打好：start_kernel 路标注入")
    return True


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    kdm = sys.argv[1]
    common = sys.argv[2]
    dry = "--dry" in sys.argv
    print("== k73 DRAM 日志补丁 ==")
    print("  KDM=%s" % kdm)
    print("  common=%s" % common)
    if not os.path.isdir(kdm):
        raise SystemExit("KDM 目录不存在: %s" % kdm)
    if not os.path.isdir(common):
        raise SystemExit("common 目录不存在: %s" % common)
    patch_printk(common, dry)
    patch_main(common, dry)
    print("== 完成 ==")


if __name__ == "__main__":
    main()
