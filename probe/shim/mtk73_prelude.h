/* SPDX-License-Identifier: GPL-2.0 */
/*
 * 阶段 2 兼容层：强制预包含（-include）到每个 C 文件。
 *
 * 背景：MTK 6.1 厂商树是按 6.1 的"隐式包含"习惯写的，7.3 把很多头文件
 * 拆细/下沉，导致厂商代码里大量 "call to undeclared function"——
 * 不是函数不存在，而是声明所在的头文件不再被顺带包含。
 *
 * 这里只做两件事，不改变任何语义：
 *   1) 把 7.3 里被拆开的常用头补回来；
 *   2) 补上 7.3 已经删除、但 6.1 厂商树在用的老 API（目前是 strlcpy/strlcat）。
 */
#ifndef _MTK73_PRELUDE_H
#define _MTK73_PRELUDE_H

#include <linux/types.h>
#include <linux/kernel.h>
#include <linux/string.h>
#include <linux/slab.h>
#include <linux/err.h>
#include <linux/errno.h>
#include <linux/device.h>
#include <linux/platform_device.h>
#include <linux/of.h>
#include <linux/of_device.h>
#include <linux/of_platform.h>
#include <linux/of_address.h>
#include <linux/of_irq.h>
#include <linux/io.h>
#include <linux/delay.h>
#include <linux/timer.h>
#include <linux/hrtimer.h>
#include <linux/workqueue.h>
#include <linux/interrupt.h>
#include <linux/irq.h>
#include <linux/irqdomain.h>
#include <linux/gpio.h>
#include <linux/gpio/consumer.h>
#include <linux/pinctrl/consumer.h>
#include <linux/regulator/consumer.h>
#include <linux/power_supply.h>
#include <linux/module.h>
#include <linux/mod_devicetable.h>

/*
 * 7.3 已移除 strlcpy()/strlcat()（6.8 起上游删除，改用 strscpy）。
 * 厂商树里还有几十处调用，这里给出等价实现。
 */
#if !defined(strlcpy)
static inline size_t strlcpy(char *dest, const char *src, size_t size)
{
	size_t ret = strlen(src);

	if (size) {
		size_t len = (ret >= size) ? size - 1 : ret;

		memcpy(dest, src, len);
		dest[len] = '\0';
	}
	return ret;
}
#endif

#if !defined(strlcat)
static inline size_t strlcat(char *dest, const char *src, size_t count)
{
	size_t dsize = strlen(dest);
	size_t len = strlen(src);
	size_t res = dsize + len;

	if (dsize >= count)
		return count + len;

	dest += dsize;
	count -= dsize;
	if (len >= count)
		len = count - 1;

	memcpy(dest, src, len);
	dest[len] = '\0';
	return res;
}
#endif

#endif /* _MTK73_PRELUDE_H */
