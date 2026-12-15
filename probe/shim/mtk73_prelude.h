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
/* 7.3 拆细后厂商代码普遍拿不到的 */
#include <linux/vmalloc.h>
#include <linux/sched/clock.h>
#include <linux/syscore_ops.h>
#include <linux/fb.h>
#include <linux/dma-buf.h>
#include <linux/mmzone.h>
#include <linux/fs.h>
#if IS_ENABLED(CONFIG_DRM)
#include <drm/drm_print.h>
#include <drm/drm_atomic.h>
#include <drm/drm_atomic_helper.h>
#endif
#include <net/netdev_rx_queue.h>
#include <linux/thermal.h>

/* ---------- 7.3 里被拆细、6.1 靠隐式包含拿到的头 ---------- */
#if IS_ENABLED(CONFIG_SND_SOC)
#include <sound/soc.h>
#include <sound/soc-dapm.h>
#endif
#if IS_ENABLED(CONFIG_DRM)
#include <drm/drm_panel.h>
#endif

/* ---------- 已删除的字符串函数 ----------
 * 必须 __always_inline + 换名宏：直接 static inline 会在每个 .o 里都落一份
 * 符号，模块链接时报 "duplicate symbol: strlcat"（实测 90 次）。
 */
static __always_inline size_t mtk73_strlcpy(char *dest, const char *src, size_t size)
{
	size_t ret = strlen(src);

	if (size) {
		size_t len = (ret >= size) ? size - 1 : ret;

		memcpy(dest, src, len);
		dest[len] = '\0';
	}
	return ret;
}
#define strlcpy(dest, src, size) mtk73_strlcpy(dest, src, size)

static __always_inline size_t mtk73_strlcat(char *dest, const char *src, size_t count)
{
	size_t dsize = strlen(dest);
	size_t len = strlen(src);
	size_t res = dsize + len;
	size_t n;

	if (dsize >= count)
		return count + len;

	n = count - dsize;
	if (len >= n)
		len = n - 1;
	memcpy(dest + dsize, src, len);
	dest[dsize + len] = '\0';
	return res;
}
#define strlcat(dest, src, count) mtk73_strlcat(dest, src, count)

static __always_inline char *mtk73_strncpy(char *dest, const char *src, size_t count)
{
	size_t len = strnlen(src, count);

	memcpy(dest, src, len);
	if (len < count)
		memset(dest + len, 0, count - len);
	return dest;
}
#define strncpy(dest, src, count) mtk73_strncpy(dest, src, count)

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

/*
 * 注意：7.3 的 <linux/of_gpio.h> 只剩 of_get_named_gpio()，
 * 且删掉了 enum of_gpio_flags，所以这里不再提供 of_get_named_gpio_flags 的 shim，
 * 让用到它的那几个文件单独报错、单独改。
 */

/* ---------- 其它零散改名 ---------- */
#if !defined(no_llseek)
#define no_llseek noop_llseek
#endif

#if !defined(MAX_ORDER) && defined(MAX_PAGE_ORDER)
#define MAX_ORDER MAX_PAGE_ORDER
#endif

#if IS_ENABLED(CONFIG_SND) && !defined(snd_printk)
#define snd_printk(fmt, ...) pr_info("ALSA: " fmt, ##__VA_ARGS__)
#endif

/* ---------- ida：7.3 已删除 ida_simple_* ---------- */
#if !defined(ida_simple_get)
static __always_inline int mtk73_ida_simple_get(struct ida *ida, unsigned int start,
						unsigned int end, gfp_t gfp)
{
	if (end <= start)
		end = 0;
	return ida_alloc_range(ida, start, end ? end - 1 : 0, gfp);
}
#define ida_simple_get(ida, start, end, gfp) mtk73_ida_simple_get(ida, start, end, gfp)
#endif
#if !defined(ida_simple_remove)
#define ida_simple_remove(ida, id) ida_free(ida, id)
#endif

/* ---------- ASoC：7.3 删除了这些便捷宏 ---------- */
#if IS_ENABLED(CONFIG_SND_SOC)
#if !defined(asoc_rtd_to_cpu)
#define asoc_rtd_to_cpu(rtd, n) ((rtd)->dai_link->cpus[(n)].dai)
#endif
#if !defined(asoc_rtd_to_codec)
#define asoc_rtd_to_codec(rtd, n) ((rtd)->dai_link->codecs[(n)].dai)
#endif
#if !defined(asoc_substream_to_rtd)
#define asoc_substream_to_rtd(substream) \
	((struct snd_soc_pcm_runtime *)(substream)->private_data)
#endif
#if !defined(snd_soc_component_get_dapm)
#define snd_soc_component_get_dapm(component) (&(component)->dapm)
#endif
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

/* ---------- DRM：7.3 把 struct drm_atomic_state 整体改名 drm_atomic_commit ----------
 * 依据 /root/k73/common/include/drm/drm_atomic.h：
 *   struct drm_atomic_commit { kref ref; drm_device *dev; allow_modeset; ...
 *                              crtcs; num_connector; connectors; private_objs;
 *                              acquire_ctx; fake_commit; commit_work; }
 * 字段布局与 6.1 的 drm_atomic_state 基本一致（新增 colorops/duplicated/checked/
 * plane_color_pipeline），MTK 那套「把 base 当第一个成员塞进自己的 struct 再
 * container_of 回来」的写法仍然成立，所以只做符号改名，不改结构。
 * 函数同步改名：*_alloc/_clear/_init/_default_clear/_default_release/_get/_put，
 * 以及 __drm_atomic_state_free -> __drm_atomic_commit_free。
 */
#if defined(CONFIG_DRM)
#define drm_atomic_state			drm_atomic_commit
#define drm_atomic_state_alloc			drm_atomic_commit_alloc
#define drm_atomic_state_clear			drm_atomic_commit_clear
#define drm_atomic_state_init			drm_atomic_commit_init
#define drm_atomic_state_default_clear		drm_atomic_commit_default_clear
#define drm_atomic_state_default_release	drm_atomic_commit_default_release
#define drm_atomic_state_get			drm_atomic_commit_get
#define drm_atomic_state_put			drm_atomic_commit_put
#define __drm_atomic_state_free			__drm_atomic_commit_free
#endif /* CONFIG_DRM */
/* ---------- DRM_UNLOCKED 已删除 ----------
 * 6.1 里 DRM_UNLOCKED 是旧式 ioctl 的 flags 标志位（值 0），
 * 7.3 清理 ioctl 兼容层时把它删了，厂商 mtk_drm_drv.c 的 DRM_IOCTL_DEF 还在用。
 */
#ifndef DRM_UNLOCKED
#define DRM_UNLOCKED	0
#endif
/* ---------- SPI：struct spi_master 已彻底消失 ----------
 * 5.x 起 spi_master 只是 spi_controller 的兼容别名，7.3 把别名删了，
 * 厂商 spi-mt65xx.c 仍写 struct spi_master / spi_alloc_master 等。
 */
#define spi_master			spi_controller
#define spi_master_get			spi_controller_get
#define spi_master_put			spi_controller_put
#define spi_alloc_master		spi_alloc_controller
#define spi_register_master		spi_register_controller
#define devm_spi_register_master	devm_spi_register_controller
/* ---------- IOMMU：struct iommu_fault_event 改名 struct iopf_fault ----------
 * 6.1: struct iommu_fault_event { struct iommu_fault fault; struct list_head list; };
 * 7.3（include/linux/iommu.h:124）:
 *      struct iopf_fault { struct iommu_fault fault; struct list_head list; };
 * 字段完全一样，只是名字换了，而且 iommu_ops->page_response() 也改收 iopf_fault*。
 */
#define iommu_fault_event	iopf_fault
/* ---------- MODULE_INFO 改吃字符串字面量 ----------
 * 7.3 的 include/linux/moduleparam.h：
 *   #define MODULE_INFO(tag, info) ... static_assert(sizeof(info) - 1 ==
 *                                    __builtin_strlen(info), ...) ... "=" info
 * 也就是 info 必须是真正的字符串字面量，不再被 stringify。
 * 连带 MODULE_IMPORT_NS(ns) 也要求带引号，但厂商代码全写裸标识符
 * （MODULE_IMPORT_NS(DMA_BUF)），于是报 use of undeclared identifier 'DMA_BUF'。
 */
#if defined(MODULE_IMPORT_NS)
#undef MODULE_IMPORT_NS
#endif
#define MODULE_IMPORT_NS(ns) MODULE_INFO(import_ns, __stringify(ns))
/* ---------- tracepoint：__assign_str 的改造交给 probe/fix_trace_assign.py ----------
 * 7.3 的 __assign_str 是单参数（源串由 __string() 自己记进 __data_offsets），
 * 厂商 trace 头的 __assign_str(dst, src) 由 CI 里的脚本就地削成单参数。
 * 这里【不能】再定义两参数版本：7.3 自己的 drivers/ufs/host/ufs-mediatek-trace.h
 * 等文件是单参数调用，一旦被厂商 TU 间接包含，两参数宏会报
 * "too few arguments provided to function-like macro invocation"。
 */
#endif /* _MTK73_PRELUDE_H */
