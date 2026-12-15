/* SPDX-License-Identifier: GPL-2.0 */
/*
 * 阶段 2 兼容层：CC 包装器只对 common-modules/mediatek 下的源文件 -include 这个头。
 *
 * 依据 7.3.1 真实头文件（/root/k73/common）核对过，不是猜的：
 *   - del_timer_sync()/del_timer()      -> 已删除，改叫 timer_delete_sync()/timer_delete()
 *   - hrtimer_init()                    -> 已删除，改叫 hrtimer_setup(t, fn, clock_id, mode)
 *   - strlcpy()/strlcat()/strncpy()     -> string.h 里已删除
 *   - drm_panel_init()                  -> 已删除；struct drm_panel 仍有 dev/funcs/connector_type
 *   - irq_domain_add_linear()           -> 改叫 irq_domain_create_linear(fwnode,...)
 *   - of_get_named_gpio_flags()         -> 只剩 of_get_named_gpio()
 *   - gpio_set_debounce()               -> 已删除
 *   - snd_soc_kcontrol_component()      -> 已删除，原实现就是 snd_kcontrol_chip()
 *   - dapm_kcontrol_get_value()         -> 改叫 snd_soc_dapm_kcontrol_get_value()
 *   - devm_power_supply_get_by_phandle()-> 改叫 devm_power_supply_get_by_reference()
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
#include <linux/of_gpio.h>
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
#include <linux/blkdev.h>
#include <linux/rtc.h>
#include <linux/module.h>
#include <linux/mod_devicetable.h>

/* ---------- 7.3 里被拆细、6.1 靠隐式包含拿到的头 ---------- */
#if IS_ENABLED(CONFIG_SND_SOC)
#include <sound/soc.h>
#include <sound/soc-dapm.h>
#endif
#if IS_ENABLED(CONFIG_DRM)
#include <drm/drm_panel.h>
#endif

/* ---------- 已删除的字符串函数 ---------- */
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

#if !defined(strncpy)
static inline char *strncpy(char *dest, const char *src, size_t count)
{
	size_t len = strnlen(src, count);

	memcpy(dest, src, len);
	if (len < count)
		memset(dest + len, 0, count - len);
	return dest;
}
#endif

/* ---------- 定时器 API 改名 ---------- */
#if !defined(del_timer_sync)
#define del_timer_sync(timer) timer_delete_sync(timer)
#endif
#if !defined(del_timer)
#define del_timer(timer) timer_delete(timer)
#endif

/*
 * 6.1: hrtimer_init(timer, clock_id, mode) 再赋 timer->function
 * 7.3: hrtimer_setup(timer, function, clock_id, mode)
 * 这里先置空回调，调用方随后赋值即可（setup 内部不校验 function 非空）。
 */
static inline void mtk73_hrtimer_init(struct hrtimer *timer, clockid_t clock_id,
				      enum hrtimer_mode mode)
{
	hrtimer_setup(timer, NULL, clock_id, mode);
}
#if !defined(hrtimer_init)
#define hrtimer_init(timer, clock_id, mode) mtk73_hrtimer_init(timer, clock_id, mode)
#endif

#if !defined(from_timer)
#define from_timer(var, callback_timer, timer_fieldname) \
	container_of(callback_timer, typeof(*var), timer_fieldname)
#endif

/* ---------- irq domain ---------- */
static inline struct irq_domain *
mtk73_irq_domain_add_linear(struct device_node *np, unsigned int size,
			    const struct irq_domain_ops *ops, void *host_data)
{
	return irq_domain_create_linear(of_fwnode_handle(np), size, ops, host_data);
}
#if !defined(irq_domain_add_linear)
#define irq_domain_add_linear(np, size, ops, data) \
	mtk73_irq_domain_add_linear(np, size, ops, data)
#endif

/* ---------- gpio ---------- */
#if !defined(gpio_set_debounce)
#define gpio_set_debounce(gpio, debounce) (0)
#endif

static inline int mtk73_of_get_named_gpio_flags(struct device_node *np,
						const char *propname, int index,
						enum of_gpio_flags *flags)
{
	if (flags)
		*flags = 0;
	return of_get_named_gpio(np, propname, index);
}
#if !defined(of_get_named_gpio_flags)
#define of_get_named_gpio_flags(np, prop, idx, flags) \
	mtk73_of_get_named_gpio_flags(np, prop, idx, flags)
#endif

/* ---------- ALSA ---------- */
#if IS_ENABLED(CONFIG_SND_SOC)
#if !defined(snd_soc_kcontrol_component)
#define snd_soc_kcontrol_component(kcontrol) \
	((struct snd_soc_component *)snd_kcontrol_chip(kcontrol))
#endif
#if !defined(dapm_kcontrol_get_value)
#define dapm_kcontrol_get_value(kcontrol) \
	snd_soc_dapm_kcontrol_get_value(kcontrol)
#endif
#endif

/* ---------- DRM panel ---------- */
#if IS_ENABLED(CONFIG_DRM)
static inline void mtk73_drm_panel_init(struct drm_panel *panel, struct device *dev,
					const struct drm_panel_funcs *funcs,
					int connector_type)
{
	panel->dev = dev;
	panel->funcs = funcs;
	panel->connector_type = connector_type;
}
#if !defined(drm_panel_init)
#define drm_panel_init(panel, dev, funcs, connector_type) \
	mtk73_drm_panel_init(panel, dev, funcs, connector_type)
#endif
#endif

/* ---------- power supply ---------- */
static inline struct power_supply *
mtk73_devm_power_supply_get_by_phandle(struct device *dev, const char *property)
{
	return devm_power_supply_get_by_reference(dev, property);
}
#if !defined(devm_power_supply_get_by_phandle)
#define devm_power_supply_get_by_phandle(dev, prop) \
	mtk73_devm_power_supply_get_by_phandle(dev, prop)
#endif

#endif /* _MTK73_PRELUDE_H */
