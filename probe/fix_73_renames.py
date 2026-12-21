#!/usr/bin/env python3
"""7.3 内核 API 改名 / 字段搬迁的批量就地修正。

只改厂商树里的 .c/.h，纯文本替换，天然幂等（改完就再也匹配不到）。
规则依据来自 CI 编译日志里 clang 的 "did you mean ...?" 提示，
以及 4c 采样步导出的 7.3 真实结构体定义：

  thermal_pressure / th_pressure -> hw_pressure   (struct rq 字段，7.3 叫 hw_pressure)
  android_vendor_data1 -> android_oem_data1       (仅 struct rq；task_group 仍是 vendor_data1)
  h_nr_running -> h_nr_runnable                   (struct cfs_rq 字段)
  cpu_capacity_orig -> cpu_capacity               (struct rq 字段)
  .probe_new = -> .probe =                        (i2c_driver 回调)
  ../../tee/xxx.h -> tee/xxx.h                    (tee/teei 目录搬层)
  .util_est.enqueued/.ewma -> .util_est           (sched_avg.util_est 已拍平为 u32)
  struct util_est x = e -> unsigned int x = e
  .num_buffers -> .max_num_buffers                (vb2_queue 改名，仅 mtk-vcodec)
  ALARMTIMER_NORESTART -> HRTIMER_NORESTART       (7.3 统一用 hrtimer 枚举)
  enum alarmtimer_restart -> enum hrtimer_restart
  clockSeqAndNode -> clock_seq_and_node           (teec_uuid 字段命名)
"""

import os
import re
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
SKIP_DIRS = {".git"}

# (说明, 适用后缀, 正则, 替换, 路径必须包含的子串 or None)
RULES = [
    ("struct rq 的 thermal_pressure/th_pressure -> hw_pressure", (".c", ".h"),
     r"\b(?:thermal_pressure|th_pressure)\b", "hw_pressure", None),

    ("struct rq 的 android_vendor_data1 -> android_oem_data1（放过 tg->）", (".c", ".h"),
     r"(?<!tg->)(?<!rd->)\bandroid_vendor_data1\b", "android_oem_data1", None),

    ("cfs_rq 的 h_nr_running -> h_nr_runnable", (".c", ".h"),
     r"\bh_nr_running\b", "h_nr_runnable", None),

    ("struct rq 的 cpu_capacity_orig -> cpu_capacity", (".c", ".h"),
     r"\bcpu_capacity_orig\b", "cpu_capacity", None),

    ("i2c_driver.probe_new -> probe", (".c",),
     r"\.probe_new(\s*)=", r".probe\1=", None),

    ("tee/teei 的 ../../tee 相对包含改成一层的 tee/", (".c", ".h"),
     r'#include\s+"\.\./\.\./tee/', '#include "tee/', None),

    ("sched_avg.util_est.enqueued -> sched_avg.util_est", (".c", ".h"),
     r"\.util_est\.enqueued\b", ".util_est", None),

    ("sched_avg.util_est.ewma -> sched_avg.util_est", (".c", ".h"),
     r"\.util_est\.ewma\b", ".util_est", None),

    ("struct util_est 变量声明改成 u32", (".c", ".h"),
     r"\bstruct\s+util_est\s+(\w+)\s*=", r"unsigned int \1 =", None),

    ("vb2_queue.num_buffers -> max_num_buffers（含 -> 和 . 两种访问）", (".c", ".h"),
     r"(->|\.)num_buffers\b", r"\1max_num_buffers", None),

    ("class_create(THIS_MODULE, name) -> class_create(name)（7.3 去掉 owner 参数）", (".c", ".h"),
     r"\bclass_create\s*\(\s*THIS_MODULE\s*,\s*", "class_create(", None),

    ("静态 struct class 里的 .owner = THIS_MODULE 删掉（7.3 struct class 无 owner）", (".c",),
     r"(?m)^[ \t]*\.owner\s*=\s*THIS_MODULE\s*,[ \t]*\r?\n", "", None),

    ("asoc_rtd_to_cpu(rtd, n)->dai -> snd_soc_rtd_to_cpu(rtd, n)（7.3 后者直接返回 dai 指针）", (".c", ".h"),
     r"\basoc_rtd_to_cpu\s*\(([^()]*)\)\s*->\s*dai\b",
     r"snd_soc_rtd_to_cpu(\1)", None),

    ("asoc_rtd_to_cpu -> snd_soc_rtd_to_cpu（7.3 已删 asoc_ 版，snd_soc_ 版返回 struct snd_soc_dai *）",
     (".c", ".h"),
     r"\basoc_rtd_to_cpu\b", "snd_soc_rtd_to_cpu", "sound/soc/mediatek"),

    ("ALARMTIMER_NORESTART -> HRTIMER_NORESTART", (".c", ".h"),
     r"\bALARMTIMER_NORESTART\b", "HRTIMER_NORESTART", None),

    ("ALARMTIMER_RESTART -> HRTIMER_RESTART", (".c", ".h"),
     r"\bALARMTIMER_RESTART\b", "HRTIMER_RESTART", None),

    ("enum alarmtimer_restart -> enum hrtimer_restart", (".c", ".h"),
     r"\balarmtimer_restart\b", "hrtimer_restart", None),

    ("teec_uuid.clockSeqAndNode -> clock_seq_and_node", (".c", ".h"),
     r"\bclockSeqAndNode\b", "clock_seq_and_node", None),

    # ---------------- #52：dma_fence / blk_crypto / em_perf / pinctrl / v4l2 ----------
    # 7.3 的 struct dma_fence 把 lock 改成 union{extern_lock, inline_lock} + 访问器，
    # 厂商 Timeline 实现里 container_of(fence->lock, ...) / spin_lock(fence->lock) 全走访问器。
    ("struct dma_fence 的 fence->lock -> dma_fence_spinlock(fence)", (".c", ".h"),
     r"\bfence\s*->\s*lock\b", "dma_fence_spinlock(fence)", "sync"),

    ("struct dma_fence 的 dma_fence->lock -> dma_fence_spinlock(dma_fence)", (".c", ".h"),
     r"\bdma_fence\s*->\s*lock\b", "dma_fence_spinlock(dma_fence)", "sync"),

    # 7.3 的 blk_crypto_key 把 raw[] 改名成 bytes[]
    ("blk_crypto_key.raw -> bytes", (".c", ".h"),
     r"\bkey\s*->\s*raw\b", "key->bytes", "crypto"),

    # 7.3 的 em_perf_domain 没有 table[] 了：em_table（RCU 指针）-> state[]
    ("em_perf_domain->table[] -> mtk73_em_states(pd)[] (pbm)", (".c",),
     r"([A-Za-z_]\w*(?:\s*->\s*[A-Za-z_]\w*)*)\s*->\s*table\s*\[",
     r"mtk73_em_states(\1)[", "pbm/mtk_pbm"),

    ("em_perf_domain->table[] -> mtk73_em_states(pd)[] (eas)", (".c",),
     r"([A-Za-z_]\w*(?:\s*->\s*[A-Za-z_]\w*)*)\s*->\s*table\s*\[",
     r"mtk73_em_states(\1)[", "sched/eas"),

    ("em_perf_domain->table[] -> mtk73_em_states(pd)[] (core_ctl)", (".c",),
     r"([A-Za-z_]\w*(?:\s*->\s*[A-Za-z_]\w*)*)\s*->\s*table\s*\[",
     r"mtk73_em_states(\1)[", "sched/core_ctl"),

    # 7.3 的 power_supply_desc 把 usb_types 数组 + num_usb_types 换成 u32 位图；
    # 厂商还在按 6.1 写（赋值 + 初始化器 designator），直接把这两行删掉。
    ("power_supply_desc.num_usb_types 赋值删掉", (".c",),
     r"(?m)^[ \t]*[^\n=;]*\.num_usb_types\s*=[^;\n]*;[ \t]*\r?\n", "", "power/supply"),

    ("power_supply_desc.usb_types 赋值删掉（6.1 是数组，7.3 是位图）", (".c",),
     r"(?m)^[ \t]*[^\n=;]*\.usb_types\s*=[^;\n]*;[ \t]*\r?\n", "", "power/supply"),

    ("power_supply_desc 初始化器里的 .num_usb_types designator 删掉", (".c",),
     r"(?m)^[ \t]*\.num_usb_types\s*=[^,\n]*,[ \t]*\r?\n", "", "power/supply"),

    ("power_supply_desc 初始化器里的 .usb_types designator 删掉", (".c",),
     r"(?m)^[ \t]*\.usb_types\s*=[^,\n]*,[ \t]*\r?\n", "", "power/supply"),

    # 7.3 的 pinctrl_gpio_direction_input/output 改成 (struct gpio_chip *, offset)
    ("pinctrl_gpio_direction_input(chip->base + gpio) -> (chip, gpio)", (".c",),
     r"pinctrl_gpio_direction_input\(\s*([A-Za-z_]\w*)\s*->\s*base\s*\+\s*([A-Za-z_]\w*)\s*\)",
     r"pinctrl_gpio_direction_input(\1, \2)", "pinctrl"),

    ("pinctrl_gpio_direction_output(chip->base + gpio) -> (chip, gpio)", (".c",),
     r"pinctrl_gpio_direction_output\(\s*([A-Za-z_]\w*)\s*->\s*base\s*\+\s*([A-Za-z_]\w*)\s*\)",
     r"pinctrl_gpio_direction_output(\1, \2)", "pinctrl"),

    # 7.3 的 v4l2_fh_add/del 多了一个 struct file * 参数
    ("v4l2_fh_add(fh) -> v4l2_fh_add(fh, file)", (".c",),
     r"v4l2_fh_add\(\s*([^;()]*)\)\s*;", r"v4l2_fh_add(\1, file);", "mtk-vcodec"),

    ("v4l2_fh_add(fh) -> v4l2_fh_add(fh, file) (jpeg)", (".c",),
     r"v4l2_fh_add\(\s*([^;()]*)\)\s*;", r"v4l2_fh_add(\1, file);", "mtk-jpeg"),

    ("v4l2_fh_add(fh) -> v4l2_fh_add(fh, file) (lens)", (".c",),
     r"v4l2_fh_add\(\s*([^;()]*)\)\s*;", r"v4l2_fh_add(\1, file);", "lens/vcm"),

    ("v4l2_fh_add(fh) -> v4l2_fh_add(fh, file) (flashlight)", (".c",),
     r"v4l2_fh_add\(\s*([^;()]*)\)\s*;", r"v4l2_fh_add(\1, file);", "flashlight"),

    ("v4l2_fh_del(fh) -> v4l2_fh_del(fh, file)", (".c",),
     r"v4l2_fh_del\(\s*([^;()]*)\)\s*;", r"v4l2_fh_del(\1, file);", "mtk-vcodec"),

    # 7.3 里 dma_set_max_seg_size() 返回 void，赋值给 int 会报错
    ("dma_set_max_seg_size() 返回 void，去掉赋值", (".c",),
     r"(?m)^([ \t]*)(\w+)\s*=\s*dma_set_max_seg_size\(",
     r"\1\2 = 0;\n\1dma_set_max_seg_size(", None),

    # mdp_event_common.h 的 CMDQ_SYNC_TOKEN_* 枚举成员和别处宏撞名，
    # 进枚举前先把这些宏 undef 掉（值一样，不影响语义）。
    ("mdp_event_common.h: 枚举前 undef 掉撞名的 CMDQ_SYNC_TOKEN_*", (".h",),
     r"(?m)^([ \t]*)CMDQ_SYNC_TOKEN_VENC_INPUT_READY\s*=\s*645,",
     "#undef CMDQ_SYNC_TOKEN_VENC_INPUT_READY\n"
     "#undef CMDQ_SYNC_TOKEN_VENC_EOF\n"
     "#undef CMDQ_SYNC_TOKEN_USER_0\n"
     "#undef CMDQ_SYNC_TOKEN_USER_1\n"
     "#undef CMDQ_SYNC_TOKEN_MSS\n"
     "#undef CMDQ_SYNC_TOKEN_MSF\n"
     "#undef CMDQ_SYNC_TOKEN_GPR_SET_0\n"
     "#undef CMDQ_SYNC_TOKEN_GPR_SET_1\n"
     "#undef CMDQ_SYNC_TOKEN_GPR_SET_2\n"
     "#undef CMDQ_SYNC_TOKEN_GPR_SET_3\n"
     "#undef CMDQ_SYNC_TOKEN_GPR_SET_4\n"
     "#undef CMDQ_SYNC_RESOURCE_WROT0\n"
     "#undef CMDQ_SYNC_RESOURCE_WROT1\n"
     "#undef CMDQ_SYNC_TOKEN_MAX\n"
     "#undef CMDQ_SYNC_TOKEN_INVALID\n"
     r"\1CMDQ_SYNC_TOKEN_VENC_INPUT_READY = 645,", "mdp_event_common.h"),

    # ---------------- #58：sched 厂商增强层 <> 7.3 核心结构 ----------------
    # 7.3 把 sched_avg.util_est 拍平成 u32（值 = max(ewma, enqueued)），
    # 厂商仍按 6.1 的 struct util_est 双字段用，且指针访问 ->util_est.xx 上面两条规则没覆盖。
    ("->util_est.enqueued / ->util_est.ewma -> ->util_est", (".c", ".h"),
     r"->util_est\.(?:enqueued|ewma)\b", "->util_est", None),

    ("拍平后残留的 ue.ewma / ue.enqueued -> ue（仅厂商 sched）", (".c", ".h"),
     r"\b(\w+)\.(?:ewma|enqueued)\b", r"\1", "mediatek/sched"),

    ("struct util_est x; 栈变量 -> unsigned int x;", (".c", ".h"),
     r"\bstruct\s+util_est\s+(\w+)\s*;", r"unsigned int \1;", None),

    ("7.3 cfs_rq 无 nr_running（只剩 h_nr_runnable）", (".c", ".h"),
     r"\b(cfs_rq|rq_cfs|my_q|tg_cfs)->nr_running\b", r"\1->h_nr_runnable", "mediatek/sched"),

    ("7.3 cfs_rq 删掉 idle_h_nr_running：sched_idle_rq 判定退化为假", (".c", ".h"),
     r"rq->nr_running\s*==\s*rq->cfs\.idle_h_nr_running\s*&&\s*\r?\n\s*rq->nr_running",
     "0", "mediatek/sched"),

    ("7.3 删掉 do_each_thread 旧语法 -> for_each_process_thread", (".c",),
     r"\bdo_each_thread\b", "for_each_process_thread", "mediatek/sched"),

    ("... while_each_thread(g, p); 收尾去掉", (".c",),
     r"\}\s*while_each_thread\(\s*\w+\s*,\s*\w+\s*\);", "}", "mediatek/sched"),

    ("attach_one_task 与核心同名 -> mtk_attach_one_task", (".c", ".h"),
     r"\battach_one_task\b", "mtk_attach_one_task", "mediatek/sched"),

    ("attach_task 与核心同名 -> mtk_attach_task", (".c", ".h"),
     r"\battach_task\b", "mtk_attach_task", "mediatek/sched"),

    ("css_tg 与核心同名 -> mtk_css_tg", (".c", ".h"),
     r"\bcss_tg\b", "mtk_css_tg", "mediatek/sched"),

    # ---------------- #59：sched 收尾 ----------------
    # 7.3 的 struct task_group 没有 se[]（组调度实体换实现），h_load 计算直接跳过。
    ("7.3 task_group 无 se[]：update_cfs_rq_h_load 提前返回", (".c",),
     r"struct sched_entity \*se = cfs_rq->tg->se\[cpu_of\(rq\)\];",
     "struct sched_entity *se = NULL;\n\n\tif (!se)\n\t\treturn;", "mediatek/sched"),

    # 7.3 的 struct root_domain 没有 vendor 数据槽，这个启发式退化为 false。
    ("7.3 root_domain 无 vendor/oracle 数据槽 -> in_many_heavy_tasks=false", (".c",),
     r"\bin_many_heavy_tasks = rd->android_(?:vendor|oem)_data1\[0\];",
     "in_many_heavy_tasks = false;", "mediatek/sched"),

    # ---------------- #60：fair.c 收尾 ----------------
    # 7.3 里 min() 做严格符号检查：util(unsigned) 与 capacity_orig_of()+1 混比报 signedness error。
    ("7.3 min() 有符号性冲突 -> min_t(unsigned long)", (".c",),
     r"return min\(util, capacity_orig_of\(cpu\) \+ 1\);",
     "return min_t(unsigned long, util, capacity_orig_of(cpu) + 1);",
     "mediatek/sched"),

    # ---------------- #60：UFS ----------------
    # 7.3 的 ufshcd_hold() 只剩一个参数（原第二参数 bool 已被去掉）。
    ("7.3 ufshcd_hold() 单参数 -> 去掉第二参数", (".c", ".h"),
     r"\bufshcd_hold\(\s*([A-Za-z_][\w>.\-]*)\s*,\s*(?:true|false)\s*\)",
     r"ufshcd_hold(\1)", "drivers/ufs"),

    # ---------------- #61：UFS 厂商代码适配 7.3 ----------------
    # ufshcd_lrb 里没有 cmd 了，trace 回调原来拿它当空指针护栏，改成判 lrbp 本身。
    ("7.3 ufshcd_lrb 无 cmd：trace 回调改判 lrbp", (".c",),
     r"if \(!lrbp->cmd\)\r?\n\t\treturn;",
     "if (!lrbp)\n\t\treturn;", "drivers/ufs"),

    # ufs_hba 里没有 scsi_block_reqs_cnt 了，计数器落到文件内 atomic。
    ("7.3 ufs_hba 无 scsi_block_reqs_cnt：加文件内 atomic（utp）", (".c",),
     r"static void ufs_mtk_scsi_unblock_requests\(struct ufs_hba \*hba\)",
     "static atomic_t ufs_mtk_scsi_block_cnt = ATOMIC_INIT(0);\n\n"
     "static void ufs_mtk_scsi_unblock_requests(struct ufs_hba *hba)",
     "drivers/ufs/ufs-mediatek.c"),

    ("7.3 ufs_hba 无 scsi_block_reqs_cnt：加文件内 atomic（mimic）", (".c",),
     r"void ufsm_scsi_unblock_requests\(struct ufs_hba \*hba\)",
     "static atomic_t ufsm_scsi_block_cnt = ATOMIC_INIT(0);\n\n"
     "void ufsm_scsi_unblock_requests(struct ufs_hba *hba)",
     "drivers/ufs/ufs-mediatek-mimic.c"),

    ("... 引用改成 ufs_mtk_scsi_block_cnt", (".c",),
     r"\bhba->scsi_block_reqs_cnt\b", "ufs_mtk_scsi_block_cnt",
     "drivers/ufs/ufs-mediatek.c"),

    ("... 引用改成 ufsm_scsi_block_cnt", (".c",),
     r"\bhba->scsi_block_reqs_cnt\b", "ufsm_scsi_block_cnt",
     "drivers/ufs/ufs-mediatek-mimic.c"),

    # 7.3 的 scsi_host_template 是 const，模板自带的 rpm_autosuspend_delay 不可写，
    # 改成对设备本身设 runtime PM 的 autosuspend 延迟（语义等价）。
    ("7.3 hostt 变 const：rpm 延迟改走 pm_runtime", (".c",),
     r"hba->host->hostt->rpm_autosuspend_delay = MTK_RPM_AUTOSUSPEND_DELAY_MS;",
     "pm_runtime_set_autosuspend_delay(hba->dev, MTK_RPM_AUTOSUSPEND_DELAY_MS);",
     "drivers/ufs"),

    # ioctl/compat_ioctl 在 6.1 也是运行时往自己的模板里写，7.3 加个去 const 转型保持原语义。
    ("7.3 hostt 变 const：ioctl 安装前转型", (".c",),
     r"hba->host->hostt->(ioctl|compat_ioctl) =",
     r"((struct scsi_host_template *)hba->host->hostt)->\1 =", "drivers/ufs"),

    # 7.3 ufshcd_rpm_put() 返回 void，ise 里不能再 return 它。
    ("7.3 ufshcd_rpm_put() 返回 void", (".c",),
     r"return ufshcd_rpm_put\(hba\);",
     "ufshcd_rpm_put(hba);\n\treturn 0;", "drivers/ufs"),

    # ---------------- #62：UFS pre_pwr_change 重写 ----------------
    # 7.3 删掉了 struct ufs_dev_params / ufshcd_init_pwr_dev_param / ufshcd_get_pwr_dev_param，
    # 这里按“host 支持到 G5、device max 为上限”重写参数协商，语义等价。
    ("7.3 无 ufs_dev_params：pre_pwr_change 参数协商重写", (".c",),
     re.escape('\tstruct ufs_dev_params host_cap;\n\tint ret;\n\n\tufshcd_init_pwr_dev_param(&host_cap);\n\thost_cap.hs_rx_gear = UFS_HS_G5;\n\thost_cap.hs_tx_gear = UFS_HS_G5;\n\n\tif ((dev_max_params->pwr_rx == SLOW_MODE) ||\n\t\t(dev_max_params->pwr_tx == SLOW_MODE)) {\n\t\thost_cap.desired_working_mode = UFS_PWM_MODE;\n\t}\n\n\tret = ufshcd_get_pwr_dev_param(&host_cap,\n\t\t\t\t       dev_max_params,\n\t\t\t\t       dev_req_params);\n\tif (ret) {\n\t\tpr_info("%s: failed to determine capabilities\\n",\n\t\t\t__func__);\n\t}'),
     '\tstruct ufs_pa_layer_attr host_cap = {\n\t\t.gear_rx = UFS_HS_G5,\n\t\t.gear_tx = UFS_HS_G5,\n\t};\n\tint ret;\n\n\tif ((dev_max_params->pwr_rx == SLOW_MODE) ||\n\t\t(dev_max_params->pwr_tx == SLOW_MODE)) {\n\t\thost_cap.pwr_rx = SLOW_MODE;\n\t\thost_cap.pwr_tx = SLOW_MODE;\n\t}\n\n\t/* 7.3 删掉了 ufshcd_get_pwr_dev_param()：按 host 上限与 device max 求交集 */\n\t*dev_req_params = *dev_max_params;\n\tdev_req_params->gear_rx = min_t(u32, dev_max_params->gear_rx, host_cap.gear_rx);\n\tdev_req_params->gear_tx = min_t(u32, dev_max_params->gear_tx, host_cap.gear_tx);\n\tif (host_cap.pwr_rx == SLOW_MODE || host_cap.pwr_tx == SLOW_MODE) {\n\t\tdev_req_params->pwr_rx = SLOW_MODE;\n\t\tdev_req_params->pwr_tx = SLOW_MODE;\n\t}', "drivers/ufs"),

    # 7.3 的 ufshcd_config_pwr_mode() 多了第 3 个参数（PMC 策略）。
    ("7.3 ufshcd_config_pwr_mode() 三参数 -> 补 PMC 策略", (".c",),
     r"ufshcd_config_pwr_mode\((\w+),\s*&(\w+)\)",
     r"ufshcd_config_pwr_mode(\1, &\2, UFSHCD_PMC_POLICY_DONT_FORCE)",
     "drivers/ufs"),

    # ---------------- #63：7.3 vendor hook 传 cmd 不传 lrbp ----------------
    # 7.3 的 trace_android_vh_ufs_send_command(hba, cmd) / _compl_command(hba, cmd)
    # 第二参已是 struct scsi_cmnd *；厂商回调仍当 ufshcd_lrb * 用会读错内存。
    ("7.3 ufs hook 改传 cmd：send_command 回调换签名", (".c",),
     re.escape('static void ufs_mtk_trace_vh_send_command(void *data, struct ufs_hba *hba, struct ufshcd_lrb *lrbp)'),
     'static void ufs_mtk_trace_vh_send_command(void *data, struct ufs_hba *hba, struct scsi_cmnd *cmd)', "drivers/ufs/ufs-mediatek.c"),
    ("7.3 ufs hook 改传 cmd：send 回调改传 cmd", (".c",),
     re.escape('ufs_mtk_btag_send_command(hba, lrbp);'),
     'ufs_mtk_btag_send_command(hba, cmd);', "drivers/ufs/ufs-mediatek.c"),
    ("7.3 ufs hook 改传 cmd：compl 回调换签名并去掉 lrbp->cmd", (".c",),
     re.escape('static void ufs_mtk_trace_vh_compl_command(void *data, struct ufs_hba *hba, struct ufshcd_lrb *lrbp)\n{\n\tstruct scsi_cmnd *cmd = lrbp->cmd;\n'),
     'static void ufs_mtk_trace_vh_compl_command(void *data, struct ufs_hba *hba, struct scsi_cmnd *cmd)\n{\n', "drivers/ufs/ufs-mediatek.c"),
    ("7.3 ufs hook 改传 cmd：compl 回调改传 cmd 给 rpmb", (".c",),
     re.escape('ufs_rpmb_vh_compl_command(hba, lrbp);'),
     'ufs_rpmb_vh_compl_command(hba, cmd);', "drivers/ufs/ufs-mediatek.c"),
    ("7.3 ufs hook 改传 cmd：compl 回调改传 cmd 给 btag", (".c",),
     re.escape('ufs_mtk_btag_compl_command(hba, lrbp);'),
     'ufs_mtk_btag_compl_command(hba, cmd);', "drivers/ufs/ufs-mediatek.c"),
    ("7.3 btag send：签名换 cmd，去掉 lrbp->cmd", (".c",),
     re.escape('void ufs_mtk_btag_send_command(struct ufs_hba *hba, struct ufshcd_lrb *lrbp)\n{\n\tstruct ufs_mtk_host *host = ufshcd_get_variant(hba);\n\tstruct scsi_cmnd *cmd = lrbp->cmd;\n'),
     'void ufs_mtk_btag_send_command(struct ufs_hba *hba, struct scsi_cmnd *cmd)\n{\n\tstruct ufs_mtk_host *host = ufshcd_get_variant(hba);\n', "drivers/ufs/ufs-mediatek-btag.c"),
    ("7.3 btag send：task_tag 换成 blk-mq tag", (".c",),
     re.escape('mtk_btag_ufs_send_command(lrbp->task_tag, qid, cmd);'),
     'mtk_btag_ufs_send_command(scsi_cmd_to_rq(cmd)->tag, qid, cmd);', "drivers/ufs/ufs-mediatek-btag.c"),
    ("7.3 btag compl：签名换 cmd，去掉 lrbp->cmd", (".c",),
     re.escape('void ufs_mtk_btag_compl_command(struct ufs_hba *hba, struct ufshcd_lrb *lrbp)\n{\n\tstruct ufs_mtk_host *host = ufshcd_get_variant(hba);\n\tstruct scsi_cmnd *cmd = lrbp->cmd;\n'),
     'void ufs_mtk_btag_compl_command(struct ufs_hba *hba, struct scsi_cmnd *cmd)\n{\n\tstruct ufs_mtk_host *host = ufshcd_get_variant(hba);\n', "drivers/ufs/ufs-mediatek-btag.c"),
    ("7.3 btag compl：task_tag 换成 blk-mq tag", (".c",),
     re.escape('mtk_btag_ufs_transfer_req_compl(lrbp->task_tag, qid);'),
     'mtk_btag_ufs_transfer_req_compl(scsi_cmd_to_rq(cmd)->tag, qid);', "drivers/ufs/ufs-mediatek-btag.c"),
    ("7.3 btag.h：原型换 cmd", (".h",),
     re.escape('void ufs_mtk_btag_compl_command(struct ufs_hba *hba, struct ufshcd_lrb *lrbp);\nvoid ufs_mtk_btag_send_command(struct ufs_hba *hba, struct ufshcd_lrb *lrbp);'),
     'struct scsi_cmnd;\n\nvoid ufs_mtk_btag_compl_command(struct ufs_hba *hba, struct scsi_cmnd *cmd);\nvoid ufs_mtk_btag_send_command(struct ufs_hba *hba, struct scsi_cmnd *cmd);', "drivers/ufs/ufs-mediatek-btag.h"),
    ("7.3 rpmb.h：原型换 cmd", (".h",),
     re.escape('void ufs_rpmb_vh_compl_command(struct ufs_hba *hba, struct ufshcd_lrb *lrbp);'),
     'struct scsi_cmnd;\nvoid ufs_rpmb_vh_compl_command(struct ufs_hba *hba, struct scsi_cmnd *cmd);', "drivers/ufs/ufs-mediatek-rpmb.h"),
    ("7.3 rpmb：回调换签名，cmd 由 hook 传入", (".c",),
     re.escape('void ufs_rpmb_vh_compl_command(struct ufs_hba *hba, struct ufshcd_lrb *lrbp)\n{\n\tstruct scsi_cmnd *cmd = lrbp->cmd;\n'),
     'void ufs_rpmb_vh_compl_command(struct ufs_hba *hba, struct scsi_cmnd *cmd)\n{\n', "drivers/ufs/ufs-mediatek-rpmb.c"),

    # 7.3 hook 改传 cmd 之后，send 回调里的空指针护栏也要跟着换成 cmd。
    ("7.3 ufs hook 改传 cmd：send 回调护栏改判 cmd", (".c",),
     r"if \(!lrbp\)\r?\n\t\treturn;",
     "if (!cmd)\n\t\treturn;", "drivers/ufs/ufs-mediatek.c"),

    # ---- #64 mtk_iommu 7.3 适配 ----
    ("7.3 iommu 适配 mtk_iommu #1", (".c",),
     re.escape('\t.pgsize_bitmap\t= SZ_4K | SZ_64K | SZ_1M | SZ_16M,\n'),
     '', "drivers/iommu/mtk_iommu.c"),
    ("7.3 iommu 适配 mtk_iommu #2", (".c",),
     re.escape('.pgsize_bitmap = mtk_iommu_ops.pgsize_bitmap,'),
     '.pgsize_bitmap = SZ_4K | SZ_64K | SZ_1M | SZ_16M,', "drivers/iommu/mtk_iommu.c"),
    ("7.3 iommu 适配 mtk_iommu #3", (".c",),
     re.escape('static int mtk_iommu_map(struct iommu_domain *domain, unsigned long iova,\n\t\t\t phys_addr_t paddr, size_t size, int prot, gfp_t gfp)\n{\n\tint ret;\n\tstruct mtk_iommu_domain *dom = to_mtk_domain(domain);\n\tint retry_count = 0;\n'),
     'static int mtk_iommu_map_pages(struct iommu_domain *domain, unsigned long iova,\n\t\t\t       phys_addr_t paddr, size_t pgsize, size_t pgcount,\n\t\t\t       int prot, gfp_t gfp, size_t *mapped)\n{\n\tint ret;\n\tstruct mtk_iommu_domain *dom = to_mtk_domain(domain);\n\tint retry_count = 0;\n\tsize_t size = pgsize * pgcount;\n', "drivers/iommu/mtk_iommu.c"),
    ("7.3 iommu 适配 mtk_iommu #4", (".c",),
     re.escape('\t\t\tret = dom->iop->map(dom->iop, iova, paddr, size, prot, gfp);'),
     '\t\t\tret = dom->iop->map_pages(dom->iop, iova, paddr, pgsize, pgcount, prot, gfp, mapped);', "drivers/iommu/mtk_iommu.c"),
    ("7.3 iommu 适配 mtk_iommu #5", (".c",),
     re.escape('\tret = dom->iop->map(dom->iop, iova, paddr, size, prot, gfp);'),
     '\tret = dom->iop->map_pages(dom->iop, iova, paddr, pgsize, pgcount, prot, gfp, mapped);', "drivers/iommu/mtk_iommu.c"),
    ("7.3 iommu 适配 mtk_iommu #6", (".c",),
     re.escape('\t\t\tret = dom->iop->map(dom->iop, iova, paddr, size, prot, ignore_atomic);'),
     '\t\t\tret = dom->iop->map_pages(dom->iop, iova, paddr, pgsize, pgcount, prot, ignore_atomic, mapped);', "drivers/iommu/mtk_iommu.c"),
    ("7.3 iommu 适配 mtk_iommu #7", (".c",),
     re.escape('static size_t mtk_iommu_unmap(struct iommu_domain *domain,\n\t\t\t      unsigned long iova, size_t size,\n\t\t\t      struct iommu_iotlb_gather *gather)\n{\n\tsize_t ret;\n\tstruct mtk_iommu_domain *dom = to_mtk_domain(domain);\n'),
     'static size_t mtk_iommu_unmap_pages(struct iommu_domain *domain,\n\t\t\t\t    unsigned long iova, size_t pgsize,\n\t\t\t\t    size_t pgcount,\n\t\t\t\t    struct iommu_iotlb_gather *gather)\n{\n\tsize_t ret;\n\tstruct mtk_iommu_domain *dom = to_mtk_domain(domain);\n\tsize_t size = pgsize * pgcount;\n', "drivers/iommu/mtk_iommu.c"),
    ("7.3 iommu 适配 mtk_iommu #8", (".c",),
     re.escape('\tret = dom->iop->unmap(dom->iop, iova, size, gather);'),
     '\tret = dom->iop->unmap_pages(dom->iop, iova, pgsize, pgcount, gather);', "drivers/iommu/mtk_iommu.c"),
    ("7.3 iommu 适配 mtk_iommu #9", (".c",),
     re.escape('\t\t.attach_dev\t= mtk_iommu_attach_device,\n\t\t.detach_dev\t= mtk_iommu_detach_device,\n\t\t.map\t\t= mtk_iommu_map,\n\t\t.unmap\t\t= mtk_iommu_unmap,'),
     '\t\t.attach_dev\t= mtk_iommu_attach_device,\n\t\t.map_pages\t= mtk_iommu_map_pages,\n\t\t.unmap_pages\t= mtk_iommu_unmap_pages,', "drivers/iommu/mtk_iommu.c"),
    ("7.3 iommu 适配 mtk_iommu #10", (".c",),
     re.escape('static int mtk_iommu_attach_device(struct iommu_domain *domain,\n\t\t\t\t   struct device *dev)\n{\n\tstruct mtk_iommu_data *data = dev_iommu_priv_get(dev);\n\tstruct mtk_iommu_domain *dom = to_mtk_domain(domain);\n\tstruct iommu_fwspec *fwspec = dev_iommu_fwspec_get(dev);\n\tstruct device *m4udev;\n\tint tab_id, domid, ret = 0;\n'),
     'static int mtk_iommu_attach_device(struct iommu_domain *domain,\n\t\t\t\t   struct device *dev,\n\t\t\t\t   struct iommu_domain *old_domain)\n{\n\tstruct mtk_iommu_data *data;\n\tstruct mtk_iommu_domain *dom;\n\tstruct iommu_fwspec *fwspec;\n\tstruct device *m4udev;\n\tint tab_id, domid, ret = 0;\n\n\t/* 7.3 的 iommu_domain_ops 已去掉 detach_dev，解绑不再经过这里 */\n\tif (!dev)\n\t\treturn 0;\n\n\tdata = dev_iommu_priv_get(dev);\n\tdom = to_mtk_domain(domain);\n\tfwspec = dev_iommu_fwspec_get(dev);\n', "drivers/iommu/mtk_iommu.c"),
    ("7.3 iommu 适配 mtk_iommu #11", (".c",),
     re.escape('static void mtk_iommu_detach_device(struct iommu_domain *domain,'),
     'static void __maybe_unused mtk_iommu_detach_device(struct iommu_domain *domain,', "drivers/iommu/mtk_iommu.c"),
    ("7.3 iommu 适配 mtk_iommu #12", (".c",),
     re.escape('\tif (!fwspec || fwspec->ops != &mtk_iommu_ops)\n\t\treturn ERR_PTR(-ENODEV); /* Not a iommu client device */'),
     '\t/* 7.3 的 iommu_fwspec 不再带 ops 成员，只能按 fwspec 判断 */\n\tif (!fwspec)\n\t\treturn ERR_PTR(-ENODEV); /* Not a iommu client device */', "drivers/iommu/mtk_iommu.c"),
    ("7.3 iommu 适配 mtk_iommu #13", (".c",),
     re.escape('\tif (!fwspec || fwspec->ops != &mtk_iommu_ops)\n\t\treturn;'),
     '\tif (!fwspec)\n\t\treturn;', "drivers/iommu/mtk_iommu.c"),

    # ---- #65 mtk-smmu-v3 / iommu_engine 7.3 适配 ----
    ("7.3 smmu dev_feature 回调改用 unsigned int", (".c",),
     'enum iommu_dev_features feat',
     'unsigned int feat', "mtk-smmu-v3.c"),
    ("7.3 smmu fault dump 去掉 event/adma_unrecov", (".c",),
     '\\\t\\}\\ else\\ if\\ \\(flt\\->type\\ ==\\ IOMMU_FAULT_DMA_UNRECOV\\)\\ \\{\\\n\\\t\\\tpr_info\\("\\[%s\\]\\[unrecoverable\\ fault\\]\\ evt\\{\\[0\\]:0x%llx,\\ \\[1\\]:0x%llx,\\ \\[2\\]:0x%llx\\},\\ type:%d,\\ event\\{reason:0x%x,\\ flags:0x%x,\\ perm:0x%x,\\ addr:0x%llx,\\ pasid:0x%x\\}\\\\n",\\\n\\\t\\\t\\\tdev_name\\(master\\->dev\\),\\ evt\\[0\\],\\ evt\\[1\\],\\ evt\\[2\\],\\\n\\\t\\\t\\\tflt\\->type,\\ flt\\->event\\.reason,\\\n\\\t\\\t\\\tflt\\->event\\.flags,\\ flt\\->event\\.perm,\\\n\\\t\\\t\\\tflt\\->event\\.addr,\\ flt\\->event\\.pasid\\);\\\n\\\t\\}',
     '\t} else {\n\t\tpr_info("[%s][fault] evt{[0]:0x%llx, [1]:0x%llx, [2]:0x%llx}, type:%d, prm{flags:0x%x, grpid:0x%x, perm:0x%x, addr:0x%llx, pasid:0x%x}\\\\n",\n\t\t\tdev_name(master->dev), evt[0], evt[1], evt[2],\n\t\t\tflt->type, flt->prm.flags,\n\t\t\tflt->prm.grpid, flt->prm.perm,\n\t\t\tflt->prm.addr, flt->prm.pasid);\n\t}', "mtk-smmu-v3.c"),
    ("7.3 smmu fault_param 无 handler", (".c",),
     '\\\t\\\t\\\tif\\ \\(!param\\ \\|\\|\\ !param\\->fault_param\\ \\|\\|\\ !param\\->fault_param\\->handler\\)\\ \\{',
     '\t\t\tif (!param || !param->fault_param) {', "mtk-smmu-v3.c"),
    ("7.3 engine 故障回调改用 domain 版签名", (".c",),
     'static\\ int\\ default_iommu_fault_handler\\(struct\\ iommu_fault\\ \\*fault,\\ void\\ \\*cookie\\)\\\n\\{\\\n\\\tstruct\\ device\\ \\*dev;\\\n\\\tint\\ ret\\ =\\ 0;\\\n\\\n\\\tif\\ \\(!fault\\ \\|\\|\\ !cookie\\)\\\n\\\t\\\treturn\\ \\-EINVAL;\\\n\\\n\\\tdev\\ =\\ cookie;\\\n\\\n\\\tdev_info\\(dev,\\ "\\[%s\\]\\ dev:%s,\\ start\\\\n",\\ __func__,\\ dev_name\\(dev\\)\\);\\\n\\\n\\\tif\\ \\(fault\\->type\\ ==\\ IOMMU_FAULT_PAGE_REQ\\)\\ \\{\\\n\\\t\\\tdev_info\\(dev,\\\n\\\t\\\t\\\t\\ "\\[%s\\]\\[page\\ request\\ fault\\]\\ type:%d,\\ prm\\{flags:0x%x,\\ grpid:0x%x,\\ perm:0x%x,\\ addr:0x%llx,\\ pasid:0x%x\\}\\\\n",\\\n\\\t\\\t\\\t\\ __func__,\\ fault\\->type,\\ fault\\->prm\\.flags,\\\n\\\t\\\t\\\t\\ fault\\->prm\\.grpid,\\ fault\\->prm\\.perm,\\\n\\\t\\\t\\\t\\ fault\\->prm\\.addr,\\ fault\\->prm\\.pasid\\);\\\n\\\t\\}\\ else\\ if\\ \\(fault\\->type\\ ==\\ IOMMU_FAULT_DMA_UNRECOV\\)\\ \\{\\\n\\\t\\\tdev_info\\(dev,\\\n\\\t\\\t\\\t\\ "\\[%s\\]\\[unrecoverable\\ fault\\]\\ type:%d,\\ event\\{reason:0x%x,\\ flags:0x%x,\\ perm:0x%x,\\ addr:0x%llx,\\ pasid:0x%x\\}\\\\n",\\\n\\\t\\\t\\\t\\ __func__,\\ fault\\->type,\\ fault\\->event\\.reason,\\\n\\\t\\\t\\\t\\ fault\\->event\\.flags,\\ fault\\->event\\.perm,\\\n\\\t\\\t\\\t\\ fault\\->event\\.addr,\\ fault\\->event\\.pasid\\);\\\n\\\t\\}\\\n\\\n\\\tdev_info\\(dev,\\ "\\[%s\\]\\ dev:%s,\\ done\\\\n",\\ __func__,\\ dev_name\\(dev\\)\\);\\\n\\\n\\\treturn\\ ret;\\\n\\}',
     'static int default_iommu_fault_handler(struct iommu_domain *domain,\n\t\t\t\t       struct device *dev, unsigned long iova,\n\t\t\t\t       int flags, void *token)\n{\n\tif (!dev) {\n\t\tpr_info("[%s] dev is NULL, iova:0x%lx, flags:0x%x\\\\n",\n\t\t\t__func__, iova, flags);\n\t\treturn -EINVAL;\n\t}\n\n\tdev_info(dev, "[%s] dev:%s, iova:0x%lx, flags:0x%x\\\\n",\n\t\t __func__, dev_name(dev), iova, flags);\n\n\treturn 0;\n}', "iommu_engine.c"),
    ("7.3 engine 去掉旧 fault_handler 字段赋值", (".c",),
     '\\\tdata\\->iommu_fault_handler\\ =\\ default_iommu_fault_handler;\\\n',
     '', "iommu_engine.c"),
    ("7.3 engine 改挂 domain 故障回调", (".c",),
     '\\\t/\\*\\ Register\\ Translation\\ Fault\\ handler\\ \\*/\\\n\\\tiommu_register_device_fault_handler\\(\\&pdev\\->dev,\\\n\\\t\\\t\\(iommu_dev_fault_handler_t\\)data\\->iommu_fault_handler,\\ \\&pdev\\->dev\\);',
     '\t/* 7.3：没有 iommu_register_device_fault_handler，故障回调挂在 domain 上 */\n\tiommu_set_fault_handler(iommu_get_domain_for_dev(&pdev->dev),\n\t\t\t\tdefault_iommu_fault_handler, &pdev->dev);', "iommu_engine.c"),

    # ---- #66 rpmb / heap_debug 7.3 适配 ----
    ("7.3 rpmb 本地 hmac_sha256 改名避撞", (".c",),
     '\\bhmac_sha256\\b',
     'mtk_hmac_sha256', "rpmb-mtk.c"),
    ("7.3 heap_debug 去掉 attachment->sgt", (".c",),
     '\\\t\\\tattach_cnt\\+\\+;\\\n\\\t\\\tif\\ \\(!attach_obj\\->sgt\\)\\\n\\\t\\\t\\\tif\\ \\(!dump_all_attach\\)\\\n\\\t\\\t\\\t\\\tcontinue;\\\n\\\t\\\tif\\ \\(!dev_iommu_fwspec_get\\(attach_obj\\->dev\\)\\)\\ \\{\\\n\\\t\\\t\\\tif\\ \\(!dump_all_attach\\)\\\n\\\t\\\t\\\t\\\tcontinue;\\\n\\\t\\\t\\}\\ else\\ if\\ \\(attach_obj\\->sgt\\)\\ \\{\\\n\\\t\\\t\\\tiova\\ =\\ sg_dma_address\\(attach_obj\\->sgt\\->sgl\\);\\\n\\\t\\\t\\}',
     '\t\tattach_cnt++;\n\t\tif (!dump_all_attach && !dev_iommu_fwspec_get(attach_obj->dev))\n\t\t\tcontinue;\n\n\t\tdevice_name = dev_name(attach_obj->dev);', "mtk_heap_debug.c"),
    ("7.3 heap_debug 去掉 attachment->dir", (".c",),
     '\\\t\\\tdmabuf_dump\\(s,\\\n\\\t\\\t\\\t\\ \\ \\ \\ "\\\\tattach\\[%d\\]:\\ iova:0x%\\-14lx\\ attr:%\\-4lx\\ dir:%\\-2d\\ dev:%s\\\\n",\\\n\\\t\\\t\\\t\\ \\ \\ \\ attach_cnt,\\ \\(unsigned\\ long\\)iova,\\\n\\\t\\\t\\\t\\ \\ \\ \\ attach_obj\\->dma_map_attrs,\\\n\\\t\\\t\\\t\\ \\ \\ \\ attach_obj\\->dir,\\\n\\\t\\\t\\\t\\ \\ \\ \\ device_name\\);',
     '\t\tdmabuf_dump(s,\n\t\t\t    "\\\\tattach[%d]: attr:%-4lx dev:%s\\\\n",\n\t\t\t    attach_cnt, attach_obj->dma_map_attrs,\n\t\t\t    device_name);', "mtk_heap_debug.c"),
    ("7.3 heap_debug 去掉 dma_buf_ops->cache_sgt_mapping", (".c",),
     '\\\tdmabuf_dump\\(s,\\ "inode:%\\-8lu\\ size\\(Byte\\):%\\-10zu\\ count:%\\-2ld\\ cache_sg:%d\\ \\ exp:%s\\\\tname:%s\\\\n",\\\n\\\t\\\t\\ \\ \\ \\ file_inode\\(dmabuf\\->file\\)\\->i_ino,\\\n\\\t\\\t\\ \\ \\ \\ dmabuf\\->size,\\\n\\\t\\\t\\ \\ \\ \\ file_count\\(dmabuf\\->file\\)\\ \\-\\ delta,\\\n\\\t\\\t\\ \\ \\ \\ dmabuf\\->ops\\->cache_sgt_mapping,\\\n\\\t\\\t\\ \\ \\ \\ dmabuf\\->exp_name\\?:"NULL",\\\n\\\t\\\t\\ \\ \\ \\ dmabuf\\->name\\?:"NULL"\\);',
     '\tdmabuf_dump(s, "inode:%-8lu size(Byte):%-10zu count:%-2ld exp:%s\\\\tname:%s\\\\n",\n\t\t    file_inode(dmabuf->file)->i_ino,\n\t\t    dmabuf->size,\n\t\t    file_count(dmabuf->file) - delta,\n\t\t    dmabuf->exp_name?:"NULL",\n\t\t    dmabuf->name?:"NULL");', "mtk_heap_debug.c"),

    # ---- #67 dummy_drm panel_ext / adsp_clk_audio ----
    ("7.3 adsp 枚举改名 CLK_TOP_ADSP_SEL", (".c", ".h"),
     '\\bCLK_TOP_ADSP_SEL\\b',
     'MTK_CLK_TOP_ADSP_SEL', "adsp_clk_audio.c"),
    ("7.3 adsp 枚举改名 CLK_TOP_ADSPPLL", (".c", ".h"),
     '\\bCLK_TOP_ADSPPLL\\b',
     'MTK_CLK_TOP_ADSPPLL', "adsp_clk_audio.c"),
    ("7.3 adsp 枚举改名 CLK_TOP_MAINPLL_D5_D2", (".c", ".h"),
     '\\bCLK_TOP_MAINPLL_D5_D2\\b',
     'MTK_CLK_TOP_MAINPLL_D5_D2', "adsp_clk_audio.c"),
    ("7.3 adsp 枚举改名 CLK_TOP_UART_CLK26M", (".c", ".h"),
     '\\bCLK_TOP_UART_CLK26M\\b',
     'MTK_CLK_TOP_UART_CLK26M', "adsp_clk_audio.c"),
    ("7.3 adsp 枚举改名 CLK_TOP_UNIVPLL_D6_D2", (".c", ".h"),
     '\\bCLK_TOP_UNIVPLL_D6_D2\\b',
     'MTK_CLK_TOP_UNIVPLL_D6_D2', "adsp_clk_audio.c"),
    ("7.3 dummy_drm 去掉重复的 MTK_PANEL_SPR_MODE", (".c", ".h"),
     'enum\\ MTK_PANEL_SPR_MODE\\ \\{\\\n\\\tMTK_PANEL_RGBG_BGRG_TYPE\\ =\\ 0,\\\n\\\tMTK_PANEL_BGRG_RGBG_TYPE,\\\n\\\tMTK_PANEL_RGBRGB_BGRBGR_TYPE,\\\n\\\tMTK_PANEL_BGRBGR_RGBRGB_TYPE,\\\n\\\tMTK_PANEL_RGBRGB_BRGBRG_TYPE,\\\n\\\tMTK_PANEL_BRGBRG_RGBRGB_TYPE,\\\n\\\tMTK_PANEL_EXT_TYPE,\\\n\\};',
     '/* 7.3：MTK_PANEL_SPR_MODE 由 mediatek_v2 同名头提供，这里不重复定义 */', "mtk_panel_ext.h"),

    # ---- #68 bus_type.dev_root 迁移 ----
    ("7.3 mmqos 用 bus_get_dev_root 取平台总线根", (".c",),
     '\\\t\\\t\\\tlarb_pdev\\ =\\ of_platform_device_create\\(\\\n\\\t\\\t\\\t\\\tnp,\\ NULL,\\ platform_bus_type\\.dev_root\\);',
     '\t\t\t{\n\t\t\t\tstruct device *pbus = bus_get_dev_root(&platform_bus_type);\n\n\t\t\t\tlarb_pdev = of_platform_device_create(np, NULL, pbus);\n\t\t\t\tif (pbus)\n\t\t\t\t\tput_device(pbus);\n\t\t\t}', "mmqos-mtk.c"),
    ("7.3 perf_common 用 bus_get_dev_root 建 sysfs 目录", (".c",),
     '\\\tkobj\\ =\\ kobject_create_and_add\\("perf",\\ \\&cpu_subsys\\.dev_root\\->kobj\\);',
     '\t{\n\t\tstruct device *root = bus_get_dev_root(&cpu_subsys);\n\n\t\tif (!root)\n\t\t\treturn -ENODEV;\n\t\tkobj = kobject_create_and_add("perf", &root->kobj);\n\t\tput_device(root);\n\t}', "perf_common.c"),
    ("7.3 cpuqos 用 bus_get_dev_root 建 sysfs 目录", (".c",),
     '\\\tkobj\\ =\\ kobject_create_and_add\\("cpuqos",\\\n\\\t\\\t\\\t\\\t\\&cpu_subsys\\.dev_root\\->kobj\\);',
     '\t{\n\t\tstruct device *root = bus_get_dev_root(&cpu_subsys);\n\n\t\tif (!root)\n\t\t\treturn -ENODEV;\n\t\tkobj = kobject_create_and_add("cpuqos", &root->kobj);\n\t\tput_device(root);\n\t}', "cpuqos_sys_common.c"),
    ("7.3 sched_ctl 用 bus_get_dev_root 建 sysfs 目录", (".c",),
     '\\\tkobj\\ =\\ kobject_create_and_add\\("sched_ctl",\\\n\\\t\\\t\\\t\\\t\\&cpu_subsys\\.dev_root\\->kobj\\);',
     '\t{\n\t\tstruct device *root = bus_get_dev_root(&cpu_subsys);\n\n\t\tif (!root)\n\t\t\treturn -ENODEV;\n\t\tkobj = kobject_create_and_add("sched_ctl", &root->kobj);\n\t\tput_device(root);\n\t}', "sched_sys_common.c"),
    ("7.3 sched_avg 用 bus_get_dev_root 建 sysfs 目录", (".c",),
     '\\\tkobj\\ =\\ kobject_create_and_add\\("sched\\-avg",\\ \\&cpu_subsys\\.dev_root\\->kobj\\);',
     '\t{\n\t\tstruct device *root = bus_get_dev_root(&cpu_subsys);\n\n\t\tif (!root)\n\t\t\treturn -ENODEV;\n\t\tkobj = kobject_create_and_add("sched-avg", &root->kobj);\n\t\tput_device(root);\n\t}', "sched_avg.c"),

    # ---- #69 thermal_zone_device 不透明化 ----
    ("7.3 thermal tz->devdata 换 thermal_zone_device_priv", (".c", ".h"),
     '\\btz->devdata\\b',
     'thermal_zone_device_priv(tz)', None),
    ("7.3 thermal tzd->devdata 换 thermal_zone_device_priv", (".c", ".h"),
     '\\btzd->devdata\\b',
     'thermal_zone_device_priv(tzd)', None),
    ("7.3 vtskin 去掉 tz->ops 探测", (".c", ".h"),
     '\\\t\\\tif\\ \\(IS_ERR_OR_NULL\\(tzd\\)\\ \\|\\|\\ !tzd\\->ops\\->get_temp\\)\\ \\{',
     '\t\tif (IS_ERR_OR_NULL(tzd)) {', 'vtskin_temp.c'),
    ("7.3 vtskin 用 thermal_zone_get_temp 取温度", (".c", ".h"),
     '\\\t\\\tret\\ =\\ tzd\\->ops\\->get_temp\\(tzd,\\ \\&tz_temp\\);',
     '\t\tret = thermal_zone_get_temp(tzd, &tz_temp);', 'vtskin_temp.c'),
    ("7.3 thermal tzdev->type 换 thermal_zone_device_type", (".c", ".h"),
     '\\btzdev->type\\b',
     'thermal_zone_device_type(tzdev)', None),

    

    # ---- #70 clk determine_rate + uart kfifo ----
    ("7.3 clk-pll round_rate 改 determine_rate", (".c", ".h"),
     'static long mtk_pll_round_rate(struct clk_hw *hw, unsigned long rate,\n\t\tunsigned long *prate)\n{\n\tstruct mtk_clk_pll *pll = to_mtk_clk_pll(hw);\n\tu32 pcw = 0;\n\tint postdiv;\n\n\tmtk_pll_calc_values(pll, &pcw, &postdiv, rate, *prate);\n\n\treturn __mtk_pll_recalc_rate(pll, *prate, pcw, postdiv);\n}',
     'static int mtk_pll_determine_rate(struct clk_hw *hw, struct clk_rate_request *req)\n{\n\tstruct mtk_clk_pll *pll = to_mtk_clk_pll(hw);\n\tu32 pcw = 0;\n\tint postdiv;\n\n\tmtk_pll_calc_values(pll, &pcw, &postdiv, req->rate, req->best_parent_rate);\n\n\treq->rate = __mtk_pll_recalc_rate(pll, req->best_parent_rate, pcw, postdiv);\n\treq->best_parent_hw = clk_hw_get_parent(hw);\n\n\treturn 0;\n}', "clk-pll.c"),
    ("7.3 clk-pll ops 设计符换 determine_rate", (".c", ".h"),
     '\t.round_rate\t= mtk_pll_round_rate,',
     '\t.determine_rate\t= mtk_pll_determine_rate,', "clk-pll.c"),
    ("7.3 mmdvfs round_rate 改 determine_rate", (".c", ".h"),
     'static long mtk_mmdvfs_round_rate(struct clk_hw *hw, unsigned long rate,\n\t\t\t       unsigned long *parent_rate)\n{\n\tstruct mtk_mmdvfs_clk *clk = container_of(hw, typeof(*clk), clk_hw);\n\n\tif (log_level & (1 << log_clk_ops))\n\t\tMMDVFS_DBG("clk_id:%hhu opp:%hhu rate:%lu", clk->clk_id, clk->opp, rate);\n\treturn rate;\n}',
     'static int mtk_mmdvfs_determine_rate(struct clk_hw *hw, struct clk_rate_request *req)\n{\n\tstruct mtk_mmdvfs_clk *clk = container_of(hw, typeof(*clk), clk_hw);\n\n\tif (log_level & (1 << log_clk_ops))\n\t\tMMDVFS_DBG("clk_id:%hhu opp:%hhu rate:%lu", clk->clk_id, clk->opp, req->rate);\n\treq->best_parent_hw = clk_hw_get_parent(hw);\n\treturn 0;\n}', "mtk-mmdvfs-v3.c"),
    ("7.3 mmdvfs ops 设计符换 determine_rate", (".c", ".h"),
     '\t.round_rate\t= mtk_mmdvfs_round_rate,',
     '\t.determine_rate\t= mtk_mmdvfs_determine_rate,', "mtk-mmdvfs-v3.c"),
    ("7.3 mipi_tx round_rate 改 determine_rate", (".c", ".h"),
     'static long mtk_mipi_tx_pll_round_rate(struct clk_hw *hw, unsigned long rate,\n\t\t\t\t       unsigned long *prate)\n{\n\treturn clamp_val(rate, 50000000, 3000000000);\n}',
     'static int mtk_mipi_tx_pll_determine_rate(struct clk_hw *hw,\n\t\t\t\t\t  struct clk_rate_request *req)\n{\n\treq->rate = clamp_val(req->rate, 50000000, 3000000000);\n\treturn 0;\n}', "mtk_mipi_tx.c"),
    ("7.3 mipi_tx ops 设计符换 determine_rate", (".c", ".h"),
     '\t.round_rate = mtk_mipi_tx_pll_round_rate,',
     '\t.determine_rate = mtk_mipi_tx_pll_determine_rate,', "mtk_mipi_tx.c"),
    ("7.3 8250_mtk pogo_tx_dma 声明换 tty_port", (".c", ".h"),
     '\tstruct circ_buf\t\t\t*xmit = &p->port.state->xmit;\n\tstruct dma_async_tx_descriptor\t*desc;\n\tstruct uart_port\t\t*up = &p->port;\n\tint ret;',
     '\tstruct tty_port\t\t\t*tport = &p->port.state->port;\n\tstruct dma_async_tx_descriptor\t*desc;\n\tstruct uart_port\t\t*up = &p->port;\n\tunsigned int\t\t\txofs, xpend;\n\tint ret;', "8250_mtk.c"),
    ("7.3 8250_mtk pogo_tx_dma 用 kfifo 算发送长度", (".c", ".h"),
     '\tif (uart_tx_stopped(&p->port) || uart_circ_empty(xmit)) {\n\t\treturn 0;\n\t}\n\n\tdma->tx_size = CIRC_CNT_TO_END(xmit->head, xmit->tail, UART_XMIT_SIZE);',
     '\txofs = tport->xmit_fifo.kfifo.out & (UART_XMIT_SIZE - 1);\n\txpend = kfifo_len(&tport->xmit_fifo);\n\tif (xpend > UART_XMIT_SIZE - xofs)\n\t\txpend = UART_XMIT_SIZE - xofs;\n\n\tif (uart_tx_stopped(&p->port) || !xpend) {\n\t\treturn 0;\n\t}\n\n\tdma->tx_size = xpend;', "8250_mtk.c"),
    ("7.3 8250_mtk pogo_tx_dma DMA 起点用 kfifo 偏移", (".c", ".h"),
     '\t\t\t\t\t   dma->tx_addr + xmit->tail,',
     '\t\t\t\t\t   dma->tx_addr + xofs,', "8250_mtk.c"),
    ("7.3 8250_mtk 完成回调声明换 tty_port", (".c", ".h"),
     '\tstruct circ_buf\t\t*xmit = &p->port.state->xmit;',
     '\tstruct tty_port\t\t*tport = &p->port.state->port;', "8250_mtk.c"),
    ("7.3 8250_mtk 完成回调用 kfifo 判待发", (".c", ".h"),
     '\tif (uart_circ_chars_pending(xmit) < WAKEUP_CHARS)',
     '\tif (kfifo_len(&tport->xmit_fifo) < WAKEUP_CHARS)', "8250_mtk.c"),
    ("7.3 8250_mtk 清发送缓冲改 kfifo_reset", (".c", ".h"),
     '\t\tuart_circ_clear(&port->state->xmit);',
     '\t\tkfifo_reset(&port->state->port.xmit_fifo);', "8250_mtk.c"),
    ("7.3 apdma 调试记录改用 kfifo 指针", (".c", ".h"),
     '\t\tstruct uart_state *u_state = p->port.state;\n\t\tstruct circ_buf *xmit = &u_state->xmit;\n\t\tconst char *ptr = xmit->buf + xmit->tail;\n\t\tint tx_size = CIRC_CNT_TO_END(xmit->head, xmit->tail, UART_XMIT_SIZE);\n\t\tint dump_len = min(tx_size, UART_RECORD_MAXLEN);',
     '\t\tstruct uart_state *u_state = p->port.state;\n\t\tstruct tty_port *tport = u_state ? &u_state->port : NULL;\n\t\tunsigned int xofs = 0;\n\t\tconst char *ptr;\n\t\tint tx_size, dump_len;\n\n\t\tif (tport) {\n\t\t\txofs = tport->xmit_fifo.kfifo.out & (UART_XMIT_SIZE - 1);\n\t\t\ttx_size = kfifo_len(&tport->xmit_fifo);\n\t\t\tif (tx_size > (int)(UART_XMIT_SIZE - xofs))\n\t\t\t\ttx_size = (int)(UART_XMIT_SIZE - xofs);\n\t\t} else {\n\t\t\ttx_size = 0;\n\t\t}\n\t\tptr = tport ? (const char *)tport->xmit_fifo.kfifo.data + xofs : NULL;\n\t\tdump_len = min(tx_size, UART_RECORD_MAXLEN);', "mtk-uart-apdma.c"),
    # ---- #71 DEFINE_SEMAPHORE / jpeg vb2 / adsp enum / rps ----
    ("7.3 DEFINE_SEMAPHORE 补计数 dal_sem", (".c", ".h"),
     'static DEFINE_SEMAPHORE(dal_sem);',
     'static DEFINE_SEMAPHORE(dal_sem, 1);', "mtk_drm_assert.c"),
    ("7.3 DEFINE_SEMAPHORE 补计数 aed_dal_sem", (".c", ".h"),
     'DEFINE_SEMAPHORE(aed_dal_sem);',
     'DEFINE_SEMAPHORE(aed_dal_sem, 1);', "aed-main.c"),
    ("7.3 DEFINE_SEMAPHORE 补计数 aed_rs_sem", (".c", ".h"),
     'DEFINE_SEMAPHORE(aed_rs_sem);',
     'DEFINE_SEMAPHORE(aed_rs_sem, 1);', "aee_rs.c"),
    ("7.3 jpeg 补 wait_prepare/wait_finish 包装", (".c", ".h"),
     'static const struct vb2_ops mtk_jpeg_dec_qops = {',
     'static void mtk_jpeg_wait_prepare(struct vb2_buffer *vb)\n{\n\tstruct vb2_queue *q = vb->vb2_queue;\n\n\tmutex_unlock(q->lock);\n}\n\nstatic void mtk_jpeg_wait_finish(struct vb2_buffer *vb)\n{\n\tstruct vb2_queue *q = vb->vb2_queue;\n\n\tmutex_lock(q->lock);\n}\n\nstatic const struct vb2_ops mtk_jpeg_dec_qops = {', "mtk_jpeg_core.c"),
    ("7.3 jpeg vb2 设计符换本地包装", (".c", ".h"),
     '\t.wait_prepare       = vb2_ops_wait_prepare,\n\t.wait_finish        = vb2_ops_wait_finish,',
     '\t.wait_prepare       = mtk_jpeg_wait_prepare,\n\t.wait_finish        = mtk_jpeg_wait_finish,', "mtk_jpeg_core.c"),
    ("7.3 jpeg v4l2_fh_del 补 ctrl_handler 参数", (".c", ".h"),
     '\tv4l2_fh_del(&ctx->fh);',
     '\tv4l2_fh_del(&ctx->fh, &ctx->ctrl_hdl);', "mtk_jpeg_core.c"),
    ("7.3 adsp/v1 CLK_ADSP_CK_CG 加 MTK_ 前缀", (".c", ".h"),
     'CLK_ADSP_CK_CG',
     'MTK_CLK_ADSP_CK_CG', "adsp_clk_tinysys.c"),
    ("7.3 adsp/v1 CLK_TOP_ADSP_SEL 加 MTK_ 前缀", (".c", ".h"),
     'CLK_TOP_ADSP_SEL',
     'MTK_CLK_TOP_ADSP_SEL', "adsp_clk_tinysys.c"),
    ("7.3 adsp/v1 CLK_TOP_CLK26M 加 MTK_ 前缀", (".c", ".h"),
     'CLK_TOP_CLK26M',
     'MTK_CLK_TOP_CLK26M', "adsp_clk_tinysys.c"),
    ("7.3 adsp/v1 CLK_TOP_ADSPPLL 加 MTK_ 前缀", (".c", ".h"),
     'CLK_TOP_ADSPPLL',
     'MTK_CLK_TOP_ADSPPLL', "adsp_clk_tinysys.c"),
    ("7.3 adsp/v1 CLK_TOP_SCP_SEL 加 MTK_ 前缀", (".c", ".h"),
     'CLK_TOP_SCP_SEL',
     'MTK_CLK_TOP_SCP_SEL', "adsp_clk_tinysys.c"),
    ("7.3 rps_perf set_rps_map 改占位实现", (".c", ".h"),
     'int set_rps_map(struct netdev_rx_queue *queue, unsigned long rps_value)\n{\n#if IS_ENABLED(CONFIG_RPS)\n\tstruct rps_map *old_map, *map;\n\tcpumask_var_t mask;\n\tint cpu, i, len = 3;\n\tstatic DEFINE_MUTEX(rps_map_mutex);\n\n\tif (!alloc_cpumask_var(&mask, GFP_KERNEL))\n\t\treturn -ENOMEM;\n\n\t*cpumask_bits(mask) = rps_value;\n\tmap = kzalloc(max_t(unsigned int,\n\t\t\tRPS_MAP_SIZE(cpumask_weight(mask)), L1_CACHE_BYTES),\n\t\t\tGFP_KERNEL);\n\tif (!map) {\n\t\tfree_cpumask_var(mask);\n\t\treturn -ENOMEM;\n\t}\n\n\ti = 0;\n\tfor_each_cpu_and(cpu, mask, cpu_online_mask)\n\t\tmap->cpus[i++] = cpu;\n\n\tif (i) {\n\t\tmap->len = i;\n\t} else {\n\t\tkfree(map);\n\t\tmap = NULL;\n\t}\n\n\tmutex_lock(&rps_map_mutex);\n\told_map = rcu_dereference_protected(queue->rps_map,\n\t\t\t\tmutex_is_locked(&rps_map_mutex));\n\trcu_assign_pointer(queue->rps_map, map);\n\tif (map)\n\t\tstatic_branch_inc(&rps_needed);\n\tif (old_map)\n\t\tstatic_branch_dec(&rps_needed);\n\n\tmutex_unlock(&rps_map_mutex);\n\n\tif (old_map)\n\t\tkfree_rcu(old_map, rcu);\n\tfree_cpumask_var(mask);\n\n\treturn map ? len : 0;\n#else\n\treturn 0;\n#endif\n}',
     'int set_rps_map(struct netdev_rx_queue *queue, unsigned long rps_value)\n{\n\t/* 7.3: struct rps_map / rps_needed are private to net/core/dev.c and no\n\t * longer reachable from modules; keep the exported ABI and let the\n\t * default RPS map stay in effect.\n\t */\n\treturn 0;\n}', "rps_perf.c"),
    # ---- #72 pwm chip rework / dma_heap ops / spi controller ----
    ("7.3 pwm chip 改指针（pwmchip_alloc 模式）", (".c", ".h"),
     '\tstruct pwm_chip chip;',
     '\tstruct pwm_chip *chip;', "pwm-mtk-disp.c"),
    ("7.3 pwm 私有数据改用 pwmchip_get_drvdata", (".c", ".h"),
     '\treturn container_of(chip, struct mtk_disp_pwm, chip);',
     '\treturn pwmchip_get_drvdata(chip);', "pwm-mtk-disp.c"),
    ("7.3 pwm dev_err 取 chip->dev 地址", (".c", ".h"),
     'dev_err(chip->dev,',
     'dev_err(&chip->dev,', "pwm-mtk-disp.c"),
    ("7.3 pwm probe 改用 devm_pwmchip_alloc", (".c", ".h"),
     '\tstruct mtk_disp_pwm *mdp;\n\tint ret;\n\n\tmdp = devm_kzalloc(&pdev->dev, sizeof(*mdp), GFP_KERNEL);\n\tif (!mdp)\n\t\treturn -ENOMEM;\n',
     '\tstruct pwm_chip *chip;\n\tstruct mtk_disp_pwm *mdp;\n\tint ret;\n\n\tchip = devm_pwmchip_alloc(&pdev->dev, 1, sizeof(*mdp));\n\tif (IS_ERR(chip))\n\t\treturn PTR_ERR(chip);\n\n\tmdp = pwmchip_get_drvdata(chip);\n\tmdp->chip = chip;\n', "pwm-mtk-disp.c"),
    ("7.3 pwm chip 初始化改新接口", (".c", ".h"),
     '\tmdp->chip.dev = &pdev->dev;\n\tmdp->chip.ops = &mtk_disp_pwm_ops;\n\tmdp->chip.npwm = 1;\n\n\tret = pwmchip_add(&mdp->chip);',
     '\tchip->ops = &mtk_disp_pwm_ops;\n\n\tret = pwmchip_add(chip);', "pwm-mtk-disp.c"),
    ("7.3 pwm remove 用 chip 指针", (".c", ".h"),
     '\tpwmchip_remove(&mdp->chip);',
     '\tpwmchip_remove(mdp->chip);', "pwm-mtk-disp.c"),
    ("7.3 pwm_ops 去掉 owner", (".c", ".h"),
     '\t.get_state = mtk_disp_pwm_get_state,\n\t.owner = THIS_MODULE,\n',
     '\t.get_state = mtk_disp_pwm_get_state,\n', "pwm-mtk-disp.c"),
    ("7.3 dma_buf_ops 删 cache_sgt_mapping", (".c", ".h"),
     '\t/* 1 attachment can only map 1 iova */\n\t.cache_sgt_mapping = 1,\n',
     '\t/* 1 attachment can only map 1 iova */\n', "mtk_system_heap.c"),
    ("7.3 dma_heap_ops 删 get_pool_size", (".c", ".h"),
     '\t.get_pool_size = mtk_get_pool_size,\n',
     '', "mtk_system_heap.c"),
    ("7.3 spi spi->master 改 controller", (".c", ".h"),
     'spi->master',
     'spi->controller', "spi-mt65xx.c"),
    ("7.3 spi spidev->master 改 controller", (".c", ".h"),
     'spidev->master',
     'spidev->controller', "spi-mt65xx.c"),
    ("7.3 spi spi_master_get_devdata 改名", (".c", ".h"),
     'spi_master_get_devdata',
     'spi_controller_get_devdata', "spi-mt65xx.c"),
    ("7.3 spi spi_master_put 改名", (".c", ".h"),
     'spi_master_put',
     'spi_controller_put', "spi-mt65xx.c"),
    ("7.3 spi spi_alloc_master 改 spi_alloc_host", (".c", ".h"),
     'spi_alloc_master',
     'spi_alloc_host', "spi-mt65xx.c"),
    ("7.3 spi devm_spi_register_master 改名", (".c", ".h"),
     'devm_spi_register_master',
     'devm_spi_register_controller', "spi-mt65xx.c"),
    ("7.3 spi struct spi_master 改 spi_controller", (".c", ".h"),
     'struct spi_master',
     'struct spi_controller', "spi-mt65xx.c"),
    ("7.3 spi SPI_MASTER_MUST_RX 改名", (".c", ".h"),
     'SPI_MASTER_MUST_RX',
     'SPI_CONTROLLER_MUST_RX', "spi-mt65xx.c"),
    ("7.3 spi SPI_MASTER_MUST_TX 改名", (".c", ".h"),
     'SPI_MASTER_MUST_TX',
     'SPI_CONTROLLER_MUST_TX', "spi-mt65xx.c"),
    ("7.3 spi chip_select 变数组取 CS0", (".c", ".h"),
     'spi->chip_select',
     'spi_get_chipselect(spi, 0)', "spi-mt65xx.c"),

    # ---- #74 dsi drm_panel void / jpeg vb2 wait / afe pcm_new / paris pinconf ----
    ("7.3 dsi panel prepare(&& 形式)改语句表达式", (".c", ".h"),
     '\t\t\t&& drm_panel_prepare(dsi->panel)) {',
     '\t\t\t&& ({ drm_panel_prepare(dsi->panel); 0; })) {', "mtk_dsi.c"),
    ("7.3 dsi panel enable 改语句表达式", (".c", ".h"),
     '\t\tif (!dsi->pending_switch && drm_panel_enable(dsi->panel)) {',
     '\t\tif (!dsi->pending_switch && ({ drm_panel_enable(dsi->panel); 0; })) {', "mtk_dsi.c"),
    ("7.3 dsi panel disable 改语句表达式", (".c", ".h"),
     '\t\tif (drm_panel_disable(dsi->panel)) {',
     '\t\tif (({ drm_panel_disable(dsi->panel); 0; })) {', "mtk_dsi.c"),
    ("7.3 dsi panel unprepare 改语句表达式", (".c", ".h"),
     '\t\t\tif (drm_panel_unprepare(dsi->panel))',
     '\t\t\tif (({ drm_panel_unprepare(dsi->panel); 0; }))', "mtk_dsi.c"),
    ("7.3 dsi panel prepare(if 形式)改语句表达式", (".c", ".h"),
     '\t\t\tif (drm_panel_prepare(dsi->panel))',
     '\t\t\tif (({ drm_panel_prepare(dsi->panel); 0; }))', "mtk_dsi.c"),
    ("7.3 jpeg 删 wait_prepare/finish 设计符(原名)", (".c", ".h"),
     '\t.wait_prepare       = vb2_ops_wait_prepare,\n\t.wait_finish        = vb2_ops_wait_finish,\n',
     '', "mtk_jpeg_core.c"),
    ("7.3 afe pcm_construct 改名 pcm_new", (".c", ".h"),
     'pcm_construct',
     'pcm_new', "mtk-afe-platform-driver.c"),
    ("7.3 afe pcm_destruct 改名 pcm_free", (".c", ".h"),
     'pcm_destruct',
     'pcm_free', "mtk-afe-platform-driver.c"),
    ("7.3 afe dapm 变指针(取址处)", (".c", ".h"),
     '&component->dapm,',
     'component->dapm,', "mtk-afe-platform-driver.c"),
    ("7.3 afe dapm 变指针(成员访问)", (".c", ".h"),
     'component->dapm.card',
     'component->card', "mtk-afe-platform-driver.c"),
    ("7.3 paris 删 PIN_CONFIG_OUTPUT 分支(direct)", (".c", ".h"),
     '\tcase PIN_CONFIG_OUTPUT:\n\t\terr = mtk_hw_set_value(hw, desc, PINCTRL_PIN_REG_DO,\n\t\t\t\t       arg);\n\t\tif (err)\n\t\t\tbreak;\n\n\t\terr = mtk_hw_set_value(hw, desc, PINCTRL_PIN_REG_DIR,\n\t\t\t\t       MTK_OUTPUT);\n\t\tbreak;',
     '', "pinctrl-paris.c"),
    ("7.3 paris 删 PIN_CONFIG_OUTPUT 分支(mt63xx)", (".c", ".h"),
     '\tcase PIN_CONFIG_OUTPUT:\n\t\terr = mt63xx_hw_set_value(hw, pin, PINCTRL_PIN_REG_DIR,\n\t\t\t\t       MTK_OUTPUT);\n\t\tif (err)\n\t\t\tgoto err;\n\n\t\terr = mt63xx_hw_set_value(hw, pin, PINCTRL_PIN_REG_DO, arg);\n\t\tbreak;',
     '', "pinctrl-paris.c"),
    ("7.3 paris gpio_chip.of_node 改 fwnode(tab)", (".c", ".h"),
     '\tchip->of_node\t\t= np;',
     '\tchip->fwnode\t\t= of_fwnode_handle(np);', "pinctrl-paris.c"),
    ("7.3 paris gpio_chip.of_node 改 fwnode(空格)", (".c", ".h"),
     '\tchip->of_node           = np;',
     '\tchip->fwnode           = of_fwnode_handle(np);', "pinctrl-paris.c"),

    # ---- #75 jpeg wait 删(改名后) / ccmni ctl_table+napi / cpufreq / cqhci ----
    ("7.3 jpeg 删 wait_prepare/finish 设计符(改名后)", (".c", ".h"),
     '\t.wait_prepare       = mtk_jpeg_wait_prepare,\n\t.wait_finish        = mtk_jpeg_wait_finish,\n',
     '', "mtk_jpeg_core.c"),
    ("7.3 ccmni 删 ctl_table.child 根表", (".c", ".h"),
     'static struct ctl_table tcp_pacing_sysctl_root[] = {\n\t{\n\t\t.procname\t= "net",\n\t\t.mode\t\t= 0555,\n\t\t.child\t\t= tcp_pacing_table,\n\t},\n\t{}\n};\n',
     '', "ccmni.c"),
    ("7.3 ccmni 改用 register_sysctl(net)", (".c", ".h"),
     'register_sysctl_table(tcp_pacing_sysctl_root)',
     'register_sysctl("net", tcp_pacing_table)', "ccmni.c"),
    ("7.3 ccmni 删 napi rx_list 批处理", (".c", ".h"),
     '\tif (napi->rx_count) {\n\t\tnetif_receive_skb_list(&napi->rx_list);\n\t\tINIT_LIST_HEAD(&napi->rx_list);\n\t\tnapi->rx_count = 0;\n\t}\n',
     '', "ccmni.c"),
    ("7.3 cpufreq CPUFREQ_ETERNAL 改 -1", (".c", ".h"),
     'latency = CPUFREQ_ETERNAL;',
     'latency = (unsigned int)-1;', "mediatek-cpufreq-hw_main.c"),
    ("7.3 cpufreq 删 cpufreq_generic_attr", (".c", ".h"),
     '\t.attr\t\t= cpufreq_generic_attr,\n',
     '', "mediatek-cpufreq-hw_main.c"),
    ("7.3 cqhci 删 program_key 厂商钩子", (".c", ".h"),
     '\tif (cq_host->ops->program_key)\n\t\treturn cq_host->ops->program_key(cq_host, cfg, slot);\n\n',
     '', "cqhci-crypto.c"),
    ("7.3 cqhci KEY_TYPE_STANDARD 改 RAW", (".c", ".h"),
     'BLK_CRYPTO_KEY_TYPE_STANDARD',
     'BLK_CRYPTO_KEY_TYPE_RAW', "cqhci-crypto.c"),

    # ---- #76 of_property 3参 / nr_irqs / aw883xx / ffa 符号改名 ----
    ("7.3 mmdvfs of_property_for_each_u32 改 3 参", (".c", ".h"),
     'of_property_for_each_u32\\(dev->of_node, prop_name,\\s*\\n\\s*hopping_rate_prop, p, hopping_rate\\) \\{',
     '\t\tof_property_for_each_u32(dev->of_node, prop_name, hopping_rate) {', "mtk-mmdvfs.c"),
    ("7.3 mml-sys of_property_for_each_u32 改 3 参", (".c", ".h"),
     'of_property_for_each_u32\\(node, "dbg-reg-offsets", prop, p, value\\) \\{',
     '\tof_property_for_each_u32(node, "dbg-reg-offsets", value) {', "mtk-mml-sys.c"),
    ("7.3 hangdet nr_irqs 改 irq_get_nr_irqs()", (".c", ".h"),
     '\\bnr_irqs\\b',
     'irq_get_nr_irqs()', "hangdet.c"),
    ("7.3 aw883xx kcontrol_to_component", (".c", ".h"),
     'snd_soc_kcontrol_component',
     'snd_soc_dapm_kcontrol_to_component', "aw883xx.c"),
    ("7.3 aw883xx GPIOF_DIR_IN 改 GPIOD_IN", (".c", ".h"),
     'GPIOF_DIR_IN',
     'GPIOD_IN', "aw883xx.c"),
    ("7.3 ffa errmap 加 mtk_ 前缀", (".c", ".h"),
     '\\bffa_linux_errmap\\b',
     'mtk_ffa_linux_errmap', "ffa_driver.c"),
    ("7.3 ffa to_linux_errno 加 mtk_ 前缀", (".c", ".h"),
     '\\bffa_to_linux_errno\\b',
     'mtk_ffa_to_linux_errno', "ffa_driver.c"),

    # ---- #77 designator 清理（drm/fence/dai/component/iommu） ----
    ("7.3 drm 删 .gem_prime_mmap", (".c", ".h"),
     '\\n\\t\\.gem_prime_mmap\\s*=\\s*[^,\\n]*,',
     '', "mtk_drm_drv.c"),
    ("7.3 drm 删 .date", (".c", ".h"),
     '\\n\\t\\.date\\s*=\\s*"[^"]*",',
     '', "mtk_drm_drv.c"),
    ("7.3 dma_fence 删 value_str 两字段", (".c", ".h"),
     '\\n\\t\\.fence_value_str\\s*=\\s*[^,\\n]*,\\s*\\n\\t\\.timeline_value_str\\s*=\\s*[^,\\n]*,',
     '', "ged_sync.c"),
    ("7.3 dma_fence 删 value_str 两字段", (".c", ".h"),
     '\\n\\t\\.fence_value_str\\s*=\\s*[^,\\n]*,\\s*\\n\\t\\.timeline_value_str\\s*=\\s*[^,\\n]*,',
     '', "mtk_sync.c"),
    ("7.3 dai 删 .compress_new", (".c", ".h"),
     '\\n\\t\\.compress_new\\s*=\\s*[^,\\n]*,',
     '', "mtk-dsp-dai.c"),
    ("7.3 component 删 .copy_user", (".c", ".h"),
     '\\n\\t\\.copy_user\\s*=\\s*[^,\\n]*,',
     '', "mtk-btcvsd.c"),
    ("7.3 component 删 .copy_user", (".c", ".h"),
     '\\n\\t\\.copy_user\\s*=\\s*[^,\\n]*,',
     '', "mtk-dsp-platform-driver.c"),
    ("7.3 offload pcm_construct 改名", (".c", ".h"),
     '\\bpcm_construct\\b',
     'pcm_new', "mtk-soc-offload-common.c"),
    ("7.3 offload pcm_destruct 改名", (".c", ".h"),
     '\\bpcm_destruct\\b',
     'pcm_free', "mtk-soc-offload-common.c"),
    ("7.3 iommu domain_alloc 改 domain_alloc_paging", (".c", ".h"),
     '\\n(\\s*)\\.domain_alloc(\\s*)=',
     '\\n\\1.domain_alloc_paging\\2=', "mtk_iommu.c"),

    # ---- #78 ffa_v10 mem_region 新布局 / uuid 取址 ----
    ("7.3 ffa ep_mem_access 改外挂端点数组", (".c", ".h"),
     '\\tep_mem_access = &mem_region->ep_mem_access\\[0\\];',
     '\tmem_region->ep_mem_size = sizeof(*ep_mem_access);\n\tmem_region->ep_mem_offset = sizeof(*mem_region);\n\tep_mem_access = (void *)(mem_region + 1);', "ffa_driver.c"),
    ("7.3 ffa 删 reserved_0/reserved_1", (".c", ".h"),
     '\\n\\tmem_region->reserved_0 = 0;\\n\\tmem_region->reserved_1 = 0;',
     '', "ffa_driver.c"),
    ("7.3 ffa uuid_t 取地址", (".c", ".h"),
     'import_uuid\\(&uuid, \\(u8 \\*\\)tpbuf->uuid\\)',
     'import_uuid(&uuid, (u8 *)&tpbuf->uuid)', "ffa_driver.c"),

    # ---- #79 ffa 规则重发（文件名改成真实 basename） ----
    ("7.3 ffa errmap 加 mtk_ 前缀", (".c", ".h"),
     '\\bffa_linux_errmap\\b',
     'mtk_ffa_linux_errmap', "driver.c"),
    ("7.3 ffa to_linux_errno 加 mtk_ 前缀", (".c", ".h"),
     '\\bffa_to_linux_errno\\b',
     'mtk_ffa_to_linux_errno', "driver.c"),
    ("7.3 ffa ep_mem_access 改外挂端点数组", (".c", ".h"),
     '\\tep_mem_access = &mem_region->ep_mem_access\\[0\\];',
     '\tmem_region->ep_mem_size = sizeof(*ep_mem_access);\n\tmem_region->ep_mem_offset = sizeof(*mem_region);\n\tep_mem_access = (void *)(mem_region + 1);', "driver.c"),
    ("7.3 ffa 删 reserved_0/reserved_1", (".c", ".h"),
     '\\n\\tmem_region->reserved_0 = 0;\\n\\tmem_region->reserved_1 = 0;',
     '', "driver.c"),
    ("7.3 ffa uuid_t 取地址", (".c", ".h"),
     'import_uuid\\(&uuid, \\(u8 \\*\\)tpbuf->uuid\\)',
     'import_uuid(&uuid, (u8 *)&tpbuf->uuid)', "driver.c"),
    ("7.3 ffa bus_type 加 mtk_ 前缀", (".c", ".h"),
     '\\bffa_bus_type\\b',
     'mtk_ffa_bus_type', "bus.c"),
    ("7.3 ffa device_register 加 mtk_ 前缀", (".c", ".h"),
     '\\bffa_device_register\\b',
     'mtk_ffa_device_register', "bus.c"),

    # ---- #82 全局规则（need='' 命中整棵树，来自 4k 普查） ----
    ("7.3 全局 snd_soc_kcontrol_component", (".c", ".h"),
     '\\bsnd_soc_kcontrol_component\\b',
     'snd_soc_dapm_kcontrol_to_component', ""),
    ("7.3 全局 nr_irqs", (".c", ".h"),
     '\\bnr_irqs\\b',
     'irq_get_nr_irqs()', ""),
    ("7.3 全局 domain_alloc", (".c", ".h"),
     '\\n([ \\t]*)\\.domain_alloc([ \\t]*)=',
     '\\n\\1.domain_alloc_paging\\2=', ""),
    ("7.3 全局 删 .attr=cpufreq_generic_attr", (".c", ".h"),
     '\\n[ \\t]*\\.attr[ \\t]*=[ \\t]*cpufreq_generic_attr,',
     '', ""),
    ("7.3 全局 删 wait_prepare 设计符", (".c", ".h"),
     '\\n[ \\t]*\\.wait_prepare[ \\t]*=[ \\t]*vb2_ops_wait_prepare,',
     '', ""),
    ("7.3 全局 删 wait_finish 设计符", (".c", ".h"),
     '\\n[ \\t]*\\.wait_finish[ \\t]*=[ \\t]*vb2_ops_wait_finish,',
     '', ""),
    ("7.3 全局 删 .gem_prime_mmap", (".c", ".h"),
     '\\n[ \\t]*\\.gem_prime_mmap[ \\t]*=[ \\t]*[^,\\n]*,',
     '', ""),
    ("7.3 全局 删 .copy_user", (".c", ".h"),
     '\\n[ \\t]*\\.copy_user[ \\t]*=[ \\t]*[^,\\n]*,',
     '', ""),
    ("7.3 全局 删 .compress_new", (".c", ".h"),
     '\\n[ \\t]*\\.compress_new[ \\t]*=[ \\t]*[^,\\n]*,',
     '', ""),
    ("7.3 全局 kstat_irqs 取 cnt", (".c", ".h"),
     'desc->kstat_irqs\\[([^\\]]+)\\]',
     'per_cpu(desc->kstat_irqs->cnt, \\1)', ""),
    ("7.3 全局 删 ctl_table.child", (".c", ".h"),
     '\\n[ \\t]*\\.child[ \\t]*=[ \\t]*[^,\\n]*,',
     '', ""),

    # ---- #87 drm_panel void 化（全局） ----
    ("7.3 全局 drm_panel_prepare void 化", (".c", ".h"),
     'if[ \\t]*\\([ \\t]*drm_panel_prepare\\(([^;()]*)\\)[ \\t]*\\)',
     'if (({ drm_panel_prepare(\\1); 0; }))', ""),
    ("7.3 全局 drm_panel_enable void 化", (".c", ".h"),
     'if[ \\t]*\\([ \\t]*drm_panel_enable\\(([^;()]*)\\)[ \\t]*\\)',
     'if (({ drm_panel_enable(\\1); 0; }))', ""),
    ("7.3 全局 drm_panel_disable void 化", (".c", ".h"),
     'if[ \\t]*\\([ \\t]*drm_panel_disable\\(([^;()]*)\\)[ \\t]*\\)',
     'if (({ drm_panel_disable(\\1); 0; }))', ""),
    ("7.3 全局 drm_panel_unprepare void 化", (".c", ".h"),
     'if[ \\t]*\\([ \\t]*drm_panel_unprepare\\(([^;()]*)\\)[ \\t]*\\)',
     'if (({ drm_panel_unprepare(\\1); 0; }))', ""),

    # ---- #89 DITHER0 / power_supply fwnode / scpsys opp ----
    ("7.3 DDP_COMPONENT_DITHER 改 DITHER0", (".c", ".h"),
     '\\bDDP_COMPONENT_DITHER\\b',
     'DDP_COMPONENT_DITHER0', ""),
    ("7.3 power_supply_config.of_node 改 fwnode", (".c", ".h"),
     '\\n([ \\t]*)\\.of_node([ \\t]*)=([ \\t]*)([^,\\n]*),',
     '\\n\\1.fwnode\\2=\\3of_fwnode_handle(\\4),', ""),
    ("7.3 scpsys 删 opp_to_performance_state", (".c", ".h"),
     '\\n[ \\t]*\\.opp_to_performance_state[ \\t]*=[ \\t]*[^,\\n]*,',
     '', ""),

    # ---- #90 mrdump/blocktag/richtek/sched_debug/iommu gfp ----
    ("7.3 mrdump TTBR_ASID_MASK 展开", (".c", ".h"),
     '\\bTTBR_ASID_MASK\\b',
     '(0xffffULL << 48)', "mrdump_arm64.c"),
    ("7.3 mrdump TTBR_CNP_BIT 展开", (".c", ".h"),
     '\\bTTBR_CNP_BIT\\b',
     '1ULL', "mrdump_arm64.c"),
    ("7.3 mrdump TCR_T1SZ_OFFSET 改 16", (".c", ".h"),
     '\\bTCR_T1SZ_OFFSET\\b',
     '16', "mrdump_arm64.c"),
    ("7.3 pt_regs 无 pmr_save", (".c", ".h"),
     'regs->pmr_save',
     '0ULL', "mrdump_arm64.c"),
    ("7.3 dentry 无 d_u，改 d_find_alias", (".c", ".h"),
     'container_of\\(inode->i_dentry\\.first,\\s*\\n\\s*struct dentry, d_u\\.d_alias\\)',
     'd_find_alias(inode)', "blocktag-core.c"),
    ("7.3 class 无 p：sysfs create 调用置空", (".c", ".h"),
     'ret = sysfs_create_file_ns\\(&richtek_spm_class->p->subsys\\.kobj,\\s*\\n\\s*&richtek_spm_class_attrs\\[i\\]\\.attr,\\s*\\n\\s*NULL\\);',
     'ret = 0;', "richtek_spm_cls.c"),
    ("7.3 class 无 p：sysfs remove 调用置空", (".c", ".h"),
     'sysfs_remove_file_ns\\(&richtek_spm_class->p->subsys\\.kobj,\\s*\\n\\s*&richtek_spm_class_attrs\\[i\\]\\.attr, NULL\\);',
     '(void)0;', "richtek_spm_cls.c"),
    ("7.3 task_group 无 se", (".c", ".h"),
     'tg->se\\[cpu\\]',
     '(struct sched_entity *)NULL', "sched_debug.c"),
    ("7.3 cfs_rq 无 exec_clock", (".c", ".h"),
     'SEQ_printf_at_AEE\\(m, \\"  \\.%-30s: %lld\\.%06ld\\\\n\\", \\"exec_clock\\",\\s*\\n\\s*SPLIT_NS\\(cfs_rq->exec_clock\\)\\);',
     '(void)0;', "sched_debug.c"),
    ("7.3 cfs_rq 无 nr_running", (".c", ".h"),
     'SEQ_printf_at_AEE\\(m, \\"  \\.%-30s: %d\\\\n\\",\\s*\\n\\s*\\"nr_running\\", cfs_rq->nr_running\\);',
     '(void)0;', "sched_debug.c"),
    ("7.3 rt_rq 无 rt_nr_migratory", (".c", ".h"),
     '\\n\\tPU\\(rt_nr_migratory\\);',
     '', "sched_debug.c"),
    ("7.3 dl_rq 无 dl_nr_migratory", (".c", ".h"),
     '\\n\\tPU\\(dl_nr_migratory\\);',
     '', "sched_debug.c"),
    ("7.3 iommu_map 多 gfp 参数(1)", (".c", ".h"),
     'apu->apusys_sec_mem_size, IOMMU_READ \\| IOMMU_WRITE\\);',
     'apu->apusys_sec_mem_size, IOMMU_READ | IOMMU_WRITE, GFP_KERNEL);', "apu_rproc.c"),
    ("7.3 iommu_map 多 gfp 参数(2)", (".c", ".h"),
     'apu->apusys_sec_mem_size, IOMMU_READ \\| IOMMU_WRITE \\| IOMMU_PRIV\\);',
     'apu->apusys_sec_mem_size, IOMMU_READ | IOMMU_WRITE | IOMMU_PRIV, GFP_KERNEL);', "apu_rproc.c"),
    ("7.3 iommu_map_sg 多 gfp(1)", (".c", ".h"),
     'sgt\\.nents, IOMMU_READ \\| IOMMU_WRITE\\);',
     'sgt.nents, IOMMU_READ | IOMMU_WRITE, GFP_KERNEL);', "apu_rproc.c"),
    ("7.3 iommu_map_sg 多 gfp(2)", (".c", ".h"),
     'sgt\\.nents, IOMMU_READ \\| IOMMU_WRITE \\| IOMMU_PRIV\\);',
     'sgt.nents, IOMMU_READ | IOMMU_WRITE | IOMMU_PRIV, GFP_KERNEL);', "apu_rproc.c"),

    # ---- #91 charger/cooling/dev_base_lock/bd_read_only/spi/daifmt ----
    ("7.3 power_supply_config 无 of_node(赋值式)", (".c", ".h"),
     '(\\w+)\\.of_node = (pdev->dev\\.of_node|dev->of_node);',
     '\\1.fwnode = of_fwnode_handle(\\2);', "charger"),
    ("7.3 thermal_of_cooling_device_register 多 cdev_id", (".c", ".h"),
     'thermal_of_cooling_device_register\\(([^,()]+), ([^,()]+),',
     'thermal_of_cooling_device_register(\\1, 0, \\2,', "cooling"),
    ("7.3 删 dev_base_lock 读锁", (".c", ".h"),
     '\\n\\tread_lock\\(&dev_base_lock\\);',
     '', "thermal_trace.c"),
    ("7.3 删 dev_base_lock 解锁", (".c", ".h"),
     '\\n\\tread_unlock\\(&dev_base_lock\\);',
     '', "thermal_trace.c"),
    ("7.3 block_device 无 bd_read_only(1)", (".c", ".h"),
     'bdev->bd_read_only = true;',
     '(void)0;', "mtk-wp.c"),
    ("7.3 block_device 无 bd_read_only(2)", (".c", ".h"),
     'part->bd_read_only = true;',
     '(void)0;', "mtk-wp.c"),
    ("7.3 DAIFMT_CBS_CFS 改名", (".c", ".h"),
     '\\bSND_SOC_DAIFMT_CBS_CFS\\b',
     'SND_SOC_DAIFMT_CBC_CFC', "tfa98xx"),
    ("7.3 删 SLAB_MEM_SPREAD", (".c", ".h"),
     '\\bSLAB_MEM_SPREAD\\b',
     '0', "tfa98xx"),
    ("7.3 cpu-unregister 返回 void", (".c", ".h"),
     'return cpufreq_unregister_driver\\(&cpufreq_mtk_hw_driver\\);',
     'cpufreq_unregister_driver(&cpufreq_mtk_hw_driver);\n\treturn 0;', "cpufreq-hw_main.c"),
    ("7.3 spi_device 无 master", (".c", ".h"),
     'spi->master',
     'spi->controller', ""),
    ("7.3 SPI_MASTER_HALF_DUPLEX 改名", (".c", ".h"),
     '\\bSPI_MASTER_HALF_DUPLEX\\b',
     'SPI_CONTROLLER_HALF_DUPLEX', ""),
    ("7.3 power_supply_desc 删 num_usb_types", (".c", ".h"),
     '\\n[ \\t]*\\.num_usb_types[ \\t]*=[^\\n]*\\n',
     '\n', "charger"),
    ("7.3 generic_pm_domain 删 opp_to_performance_state", (".c", ".h"),
     '\\n[ \\t]*\\.opp_to_performance_state[ \\t]*=[^\\n]*\\n',
     '\n', "scpsys"),

    # ---- #92 module layout / designators / single-arg ----
    ("7.3 struct module 无 core_layout(1)", (".c", ".h"),
     '->core_layout\\.base',
     '->mem[MOD_TEXT].base', "mrdump_mini.c"),
    ("7.3 struct module 无 core_layout(2)", (".c", ".h"),
     '->core_layout\\.size',
     '->mem[MOD_TEXT].size', "mrdump_mini.c"),
    ("7.3 struct module 无 init_layout(1)", (".c", ".h"),
     '->init_layout\\.base',
     '->mem[MOD_INIT_TEXT].base', "mrdump_mini.c"),
    ("7.3 struct module 无 init_layout(2)", (".c", ".h"),
     '->init_layout\\.size',
     '->mem[MOD_INIT_TEXT].size', "mrdump_mini.c"),
    ("7.3 drm_driver 删 date 设计符", (".c", ".h"),
     '\\n[ \\t]*\\.date[ \\t]*=[^\\n]*\\n',
     '\n', "mtk_drm_drv.c"),
    ("7.3 dma_fence 删 fence_value_str", (".c", ".h"),
     '\\n[ \\t]*\\.fence_value_str[ \\t]*=[^\\n]*\\n',
     '\n', "vdec_fmt_sync.c"),
    ("7.3 dma_fence 删 timeline_value_str", (".c", ".h"),
     '\\n[ \\t]*\\.timeline_value_str[ \\t]*=[^\\n]*\\n',
     '\n', "vdec_fmt_sync.c"),
    ("7.3 展开 MIGRATETYPE_MASK", (".c", ".h"),
     '\\bMIGRATETYPE_MASK\\b',
     '((1 << MIGRATE_TYPES) - 1)', "pgboost"),
    ("7.3 删 device->offline_disabled 赋值", (".c", ".h"),
     '\\n[ \\t]*[A-Za-z_][A-Za-z0-9_]*->offline_disabled[ \\t]*=[^\\n]*\\n',
     '\n', "core_pause.c"),
    ("7.3 root_domain 无 android_vendor_data1(1)", (".c", ".h"),
     '\\n[ \\t]*[A-Za-z_][A-Za-z0-9_]*(->|\\.)android_vendor_data1[ \\t]*=[^\\n]*\\n',
     '\n', "eas_plus.c"),
    ("7.3 root_domain 无 android_vendor_data1(2)", (".c", ".h"),
     '\\n[ \\t]*[A-Za-z_][A-Za-z0-9_]*(->|\\.)android_vendor_data1[ \\t]*=[^\\n]*\\n',
     '\n', "rotate.c"),
    ("7.3 v4l2_async_nf_register 单参", (".c", ".h"),
     'v4l2_async_nf_register\\(([^,()]+),\\s*[^()]*\\)',
     'v4l2_async_nf_register(\\1)', "mtk-composite"),
    ("7.3 snd_soc_new_compress 单参", (".c", ".h"),
     'snd_soc_new_compress\\(([^,()]+),\\s*[^()]*\\)',
     'snd_soc_new_compress(\\1)', "mtk-dsp-dai.c"),
    ("7.3 is_midr_in_range_list 单参", (".c", ".h"),
     'is_midr_in_range_list\\(([^,()]+),\\s*[^()]*\\)',
     'is_midr_in_range_list(\\1)', "cache-parity.c"),

    # ---- #93 iommu gfp global / stale decls ----
    ("7.3 iommu_map 全局补 gfp(1)", (".c", ".h"),
     'IOMMU_READ \\| IOMMU_WRITE\\);',
     'IOMMU_READ | IOMMU_WRITE, GFP_KERNEL);', ""),
    ("7.3 iommu_map 全局补 gfp(2)", (".c", ".h"),
     'IOMMU_READ \\| IOMMU_WRITE \\| IOMMU_PRIV\\);',
     'IOMMU_READ | IOMMU_WRITE | IOMMU_PRIV, GFP_KERNEL);', ""),
    ("7.3 删厂商 cqhci_irq 旧声明", (".c", ".h"),
     '\\nirqreturn_t cqhci_irq\\(struct mmc_host \\*mmc, int cmd_error, int data_error\\);',
     '', ""),
    ("7.3 teei_fp 删 send_fp_command 旧声明", (".c", ".h"),
     '\\n[^\\n]*send_fp_command\\([^\\n]*\\);',
     '', "fp_func.h"),
    ("7.3 删 snd_soc_dapm_context 值类型用法(aw883xx)", (".c", ".h"),
     'struct snd_soc_dapm_context \\*?dapm_context;',
     'void *dapm_context;', "aw883xx"),

    # ---- #95 thermal_pressure -> th_pressure ----
    ("7.3 thermal_pressure 改名 th_pressure", (".c", ".h"),
     '\\bthermal_pressure\\b',
     'th_pressure', ""),

    # ---- #97 power_supply / drm color / spi master ----
    ("7.3 power_supply_config 无 of_node(通用赋值)", (".c", ".h"),
     '(\\w+cfg\\w*)\\.of_node = ([^;]+);',
     '\\1.fwnode = of_fwnode_handle(\\2);', ""),
    ("7.3 power_supply_desc 无 num_usb_types", (".c", ".h"),
     '\\.num_usb_types\\b',
     '.usb_types', ""),
    ("7.3 DRM_COLOR_FORMAT_RGB444 不存在", (".c", ".h"),
     '\\bDRM_COLOR_FORMAT_RGB444\\b',
     'DP_COLOR_FORMAT_RGB_444', ""),
    ("7.3 spi_device 无 master(nt36xx)", (".c", ".h"),
     '->master\\b',
     '->controller', "nt36xxx.c"),
    ("7.3 spi_device 无 master(gf_spi)", (".c", ".h"),
     '->master\\b',
     '->controller', "gf_spi_tee.c"),

    # ---- #98 fix pattern misses ----
    ("7.3 power_supply_config 无 of_node(通用)", (".c", ".h"),
     '(\\w*cfg\\w*)\\.of_node = ([^;]+);',
     '\\1.fwnode = of_fwnode_handle(\\2);', ""),
    ("7.3 power_supply_desc 无 num_usb_types", (".c", ".h"),
     '(->|\\.)num_usb_types\\b',
     '\\1usb_types', ""),
    ("7.3 cqhci_irq 只剩 3 参", (".c", ".h"),
     'cqhci_irq\\(mmc, 0, ',
     'cqhci_irq(mmc, ', ""),
    ("7.3 is_midr_in_range_list 只收 ranges", (".c", ".h"),
     'is_midr_in_range_list\\(\\s*[^,]+,\\s*([^)]+)\\)',
     'is_midr_in_range_list(\\1)', ""),
    # ---- #100: vcodec modalias / trusty find_vqs / fence array / mdw signal ----
    ("vdec-modalias-off", (".c",),
     r"MODULE_DEVICE_TABLE\(of, mtk_vcodec_match\);",
     r"/* MTK7.3: modalias table removed */", "mtk-vcodec"),
    ("venc-modalias-off", (".c",),
     r"MODULE_DEVICE_TABLE\(of, mtk_vcodec_enc_match\);",
     r"/* MTK7.3: modalias table removed */", "mtk-vcodec"),
    ("trusty-findvqs-5arg", (".c",),
     r"find_vqs\(vdev, 2, vqs, vq_cbs, vq_names, NULL,\n\s*NULL\)",
     r"find_vqs(vdev, 2, vqs, vq_cbs, vq_names)", "trusty"),
    ("fence-array-4arg", (".c",),
     r"dma_fence_array_create\(([^;]*?), 0, false\);",
     r"dma_fence_array_create(\1, 0);", "mtk-vcodec"),
    ("mdw-signal-void", (".c",),
     r"if \(dma_fence_signal\(f\)\) \{",
     "dma_fence_signal(f);\n\t\tif (0) {", "apusys"),
    # ---- #100: 7.3 async notifier 2 参 / subdev 不透明 ----
    ("async-nf-init-2arg", (".c",),
     r"v4l2_async_nf_init\(&pfdev->notifier\);",
     r"v4l2_async_nf_init(&pfdev->notifier, &dev->dev);", "flashlight"),
    ("async-parse-drop", (".c",),
     r"v4l2_async_nf_parse_fwnode_endpoints\s*\([^;]*?\)",
     r"0", "flashlight"),
    # ---- #100: gz_ffa 符号与 7.3 arm_ffa.h 撞名 ----
    ("gz-ffa-errmap-rename", (".c",),
     r"\bffa_linux_errmap\b", r"gz_ffa_linux_errmap", "geniezone"),
    ("gz-ffa-errno-rename", (".c",),
     r"\bffa_to_linux_errno\b", r"gz_ffa_to_linux_errno", "geniezone"),
    # ---- #100: aw883xx 把 _Generic 宏当函数指针用 ----
    ("aw883xx-reg-null", (".c",),
     r"\.register_codec = snd_soc_register_component,",
     r".register_codec = NULL,", "aw883xx"),
    ("aw883xx-unreg-null", (".c",),
     r"\.unregister_codec = snd_soc_unregister_component,",
     r".unregister_codec = NULL,", "aw883xx"),


    # ---- #101: 厂商 UFS trace 头与 7.3 ACK 共用同一个 tracepoint 名 ----
    ("ufs-trace-rename", (".h",),
     r"ufs_mtk_clk_scale", r"ufs_mtk_clk_scale_v", "ufs-mediatek-trace"),

    # ---- #102: 7.3 的 kstat_irqs 变成 struct irqstat 数组 ----
    ("kstat-irqstat-cnt", (".c",),
     r"\*per_cpu_ptr\(desc->kstat_irqs, (\w+)\)",
     r"per_cpu_ptr(desc->kstat_irqs, \1)->cnt", ""),

    # ---- #102: v4l2_async_subdev 在 7.3 已不透明，不能当成员 ----
    ("composite-h-asd-void", (".h",),
     r"struct v4l2_async_subdev asd;", r"void *asd;", "mtk-composite.h"),
    ("async-nf-init-2arg-b", (".c",),
     r"v4l2_async_nf_init\(&pfdev->notifier\);",
     r"v4l2_async_nf_init(&pfdev->notifier, &dev->dev);", "mtk-composite"),
    ("async-parse-drop-b", (".c",),
     r"v4l2_async_nf_parse_fwnode_endpoints\s*\([\s\S]*?NULL\)",
     r"0", "mtk-composite"),
    ("composite-leftover-clean", (".c",),
     r"rc = 0, NULL\);", r"rc = 0;", "mtk-composite"),

    # ---- #102: 零散符号缺失 / 改名 ----
    ("pgboost-pfn-offset", (".c",),
     r"\bARCH_PFN_OFFSET\b", r"0", "pgboost.c"),
    ("ged-fb-event-blank", (".c",),
     r"\bFB_EVENT_BLANK\b", r"0", "ged_hal.c"),
    ("vow-ipi-pass", (".c",),
     r"\bIPI_SCP_SEND_PASS\b", r"0", "mtk-scp-vow"),
    ("ois-ubyte", (".h",),
     r"\bOIS_UBYTE\b", r"unsigned char", "OIS_coef"),
    ("spmi-irq-top-t", (".c",),
     r"\birq_top_t\b", r"mtk_irq_top_t", "mtk-spmi-pmic"),
    ("teei-send-fp-cmd", (".c",),
     r"\bsend_fp_command\b", r"teei_send_fp_command", "teei_fp"),
    ("rt4803-fwnode", (".c",),
     r"\bconfig\.fwnode\b", r"config.of_node", "rt4803"),
    ("rt6160-fwnode", (".c",),
     r"\bconfig\.fwnode\b", r"config.of_node", "rt6160"),

    # ---- #103: 按 7.3 真实原型（probe.log declared here）补参 ----
    ("cpupri-5arg", (".c",),
     r"cpupri_find_fitness\(&task_rq\(p\)->rd->cpupri, p,",
     r"cpupri_find_fitness(&task_rq(p)->rd->cpupri, p, p,", "eas/rt.c"),
    ("task-rq-unlock-3arg", (".c",),
     r"__task_rq_unlock\(rq, &rf\);", r"__task_rq_unlock(rq, p, &rf);", "eas/group.c"),
    ("pin-user-pages-4", (".c",),
     r"pin_user_pages\(start, nr_pages, gup_flags, pages, NULL\)",
     r"pin_user_pages(start, nr_pages, gup_flags, pages)", "MobiCoreDriver"),
    ("drm-fillfb-4", (".c",),
     r"drm_helper_mode_fill_fb_struct\(dev, &mtk_fb->base, mode\)",
     r"drm_helper_mode_fill_fb_struct(dev, &mtk_fb->base, NULL, mode)", "mtk_drm_fb.c"),
    ("gup-remote-6", (".c",),
     r"get_user_pages_remote\(current->mm, uaddr,",
     r"get_user_pages_remote(current->mm, uaddr,", "mtee-kree"),
    ("gup-remote-drop-null", (".c",),
     r"(get_user_pages_remote\(current->mm, uaddr,[\s\S]*?pages, NULL), NULL\)",
     r"\1)", "mtee-kree"),
    ("typec-mux-1arg", (".c",),
     r"typec_mux_get\((rpmd->tcpc\[idx\]->dev\.parent), NULL\)",
     r"typec_mux_get(\1)", "rt_pd_manager"),
    ("scmi-unreg-drop", (".c",),
     r"sdev->handle->notify_ops->devm_event_notifier_unregister\([\s\S]*?\);",
     r"0;", "tinysys-scmi-drv"),
    ("tinysys-version-get", (".c",),
     r"ph->xops->version_get\(ph, &version\);", r"version = 0;", "tinysys.c"),

    # ---- #103: 7.3 静态调用改名 / regulator_config / cqhci 签名 ----
    ("ufs-trace-sck", (".h",),
     r"__SCT__tp_func_ufs_mtk_clk_scale", r"__SCK__tp_func_ufs_mtk_clk_scale",
     "ufs-mediatek-trace"),
    ("rt4803-fwnode2", (".c",),
     r"(\w+)\.fwnode\b", r"\1.of_node", "rt4803.c"),
    ("rt6160-fwnode2", (".c",),
     r"(\w+)\.fwnode\b", r"\1.of_node", "rt6160"),
    ("cqhci-irq-3arg", (".c",),
     r"irqreturn_t cqhci_irq\(struct mmc_host \*mmc, u32 intmask, int cmd_error,",
     r"irqreturn_t cqhci_irq(struct mmc_host *mmc, int cmd_error,", "cqhci-core.c"),

    # ---- #103: kuid_t / dapm / cpufreq 目标函数 / void 返回值 ----
    ("kuid-euid-ruid", (".c",),
     r"mcp_id->uid\.euid = __kuid_val\(task_euid\(task\)\);",
     r"mcp_id->uid.euid = task_euid(task);", "MobiCoreDriver"),
    ("kuid-ruid", (".c",),
     r"mcp_id->uid\.ruid = __kuid_val\(task_uid\(task\)\);",
     r"mcp_id->uid.ruid = task_uid(task);", "MobiCoreDriver"),
    ("afe-dapm-card", (".c",),
     r"component->dapm\.card", r"component->card", "mtk-afe-platform-driver"),
    ("cm-mgr-freq-target", (".c",),
     r"cpufreq_frequency_table_target\(policy, frequency,[\s\S]{0,90}?CPUFREQ_RELATION_L\)",
     r"cpufreq_frequency_table_target(policy, frequency, 0, UINT_MAX, CPUFREQ_RELATION_L)",
     "cm_mgr"),
    ("ccci-max-seg-void", (".c",),
     r"if \(dma_set_max_seg_size\(dev, UINT_MAX\)\)",
     r"dma_set_max_seg_size(dev, UINT_MAX);\n\t\tif (0)", "ccci_dpmaif_com"),
    ("smi-runtime-put", (".c",),
     r"return pm_runtime_put\(node->dev\);",
     r"pm_runtime_put(node->dev);\n\treturn 0;", "mtk-smi-dbg"),

    # ---- #103: virtio find_vqs / dma_buf 锁 / iommu_map_sg / gup / hrtimer ----
    ("gz-trusty-findvqs", (".c",),
     r"\(const char \*\*\)vq_names, NULL, NULL\)",
     r"(const char **)vq_names)", "gz-trusty"),
    ("vb2-resv-var", (".c",),
     r"struct mutex \*lock = &db_attach->dmabuf->lock;",
     r"struct dma_resv *resv = db_attach->dmabuf->resv;", "videobuf2-dma-contig"),
    ("vb2-resv-lock", (".c",),
     r"mutex_lock\(lock\);", r"dma_resv_lock(resv, NULL);", "videobuf2-dma-contig"),
    ("vb2-resv-unlock", (".c",),
     r"mutex_unlock\(lock\);", r"dma_resv_unlock(resv);", "videobuf2-dma-contig"),
    ("vb2-setseg-void", (".c",),
     r"return dma_set_max_seg_size\(dev, size\);",
     r"dma_set_max_seg_size(dev, size);\n\treturn 0;", "videobuf2-dma-contig"),
    ("iommu-map-sg-gfp", (".c",),
     r"iommu_map_sg\(domain, iova, sg, nents, prot\)",
     r"iommu_map_sg(domain, iova, sg, nents, prot, GFP_KERNEL)", ""),
    ("mrdump-relpa", (".c",),
     r"kinfo->_relative_pa", r"0", "mrdump_helper"),
    ("hang-gup-6", (".c",),
     r"gup_flags, &page, &vma, NULL\)", r"gup_flags, &page, NULL)", "hang_detect"),
    ("adsp-enum-rename", (".c",),
     r"\bCLK_TOP_UNIVPLL_D6_D4\b", r"CLK_TOP_UNIVPLL_D6_D4_ADSP", "adsp_clk_audio"),
    ("pmsr-hrtimer-time", (".c",),
     r"timer->base->get_time\(\)", r"hrtimer_cb_get_time(timer)", "pmsr"),

    # ---- #104: 7.3 的 component->dapm 是裸指针；session 的 ruid 是 uid_t ----
    ("afe-dapm-arrow", (".c",),
     r"component->dapm(?:\\.|->)card", r"component->card", "mtk-afe-platform-driver"),
    ("session-ruid-uidtype", (".c",),
     r"mcp_id->uid\.ruid = task_uid\(task\);",
     r"mcp_id->uid.ruid = __kuid_val(task_uid(task));", "MobiCoreDriver"),

    # ---- #109：DEFINE_SEMAPHORE 在 6.4+ 必须两参，单参形态下变量根本不定义（sec_osal.c 31 条）----
    ("DEFINE_SEMAPHORE 补 count", [".c", ".h"],
     r"DEFINE_SEMAPHORE\(\s*([A-Za-z_][A-Za-z_0-9]*)\s*\)",
     r"DEFINE_SEMAPHORE(\1, 1)", ""),
    # ---- #109：7.3 删掉 task_struct->thread_group，线程改挂 signal->thread_head / thread_node（xgf.c + fbt_cpu.c 共 56 条）----
    ("thread_group 列表迁移", [".c", ".h"],
     r"&\s*([A-Za-z_][A-Za-z_0-9]*(?:->[A-Za-z_0-9]+)*)->thread_group,\s*thread_group",
     r"&\1->signal->thread_head, thread_node", ""),
    # ---- #109：厂商 mtk_vcu_queue 没有 max_num_buffers，容量就是 bufs[] 的 CODEC_MAX_BUFFER（16 条）----
    ("vcu 队列容量字段", [".c", ".h"],
     r"->max_num_buffers",
     r"->num_buffers", "drivers/media/platform/mtk-vcu/"),
    # ---- #109：7.3 删了 drivers/iommu/iommu-sva.h，厂商 arm-smmu-v3.c 一个 sva 符号都没用 ----
    ("arm-smmu-v3 去掉 iommu-sva.h", [".c"],
     r'#include "\.\./\.\./iommu-sva\.h"',
     r"/* 7.3 removed drivers/iommu/iommu-sva.h, no sva symbol used here */",
     "drivers/iommu/arm/arm-smmu-v3/arm-smmu-v3.c"),
    # ---- #112：7.3 的 struct dma_buf_ops 删掉 cache_sgt_mapping 字段 ----
    ("dma_buf_ops 去 cache_sgt_mapping", [".c", ".h"],
     r"\n\s*\.cache_sgt_mapping\s*=\s*[^,\n]+,", "", ""),
    # ---- #114：lpm_trace.c 拿到的是错的那份 lpm_plat_common.h（struct/enum 都没定义），
    # 用它自己的函数体重写成一层本地兼容结构，不动头文件签名 ----
    ("lpm_trace 本地兼容结构", [".c"],
     r"int lpm_trace_instance_get\(int type, struct LPM_PLAT_TRACE \*ins\)\n\{\n[\s\S]*?\n\}\n",
     "struct lpm_compat_ins {\n"
     "\tsize_t (*read)(unsigned long offset, void *buf, size_t sz);\n"
     "\tsize_t (*write)(unsigned long offset, const void *buf, size_t sz);\n"
     "};\n\n"
     "int lpm_trace_instance_get(int type, struct LPM_PLAT_TRACE *ins)\n"
     "{\n"
     "\tstruct lpm_compat_ins *ci = (struct lpm_compat_ins *)ins;\n\n"
     "\tif (!ins)\n"
     "\t\treturn -EINVAL;\n\n"
     "\tif (type == 0) {\n"
     "\t\tci->read = lpm_trace_sysram_read;\n"
     "\t\tci->write = lpm_trace_sysram_wrtie;\n"
     "\t} else\n"
     "\t\treturn -EINVAL;\n\n"
     "\treturn 0;\n"
     "}\n",
     "drivers/misc/mediatek/lpm/platform/lpm_trace.c"),

    # ---- #116: 7.3 ACK 已自带 mtk-eint 实现，厂商那份改名避重复符号 ----
    ("mtk-eint-rename", (".c", ".h"),
     r"\bmtk_eint_(do_init|do_resume|do_suspend|find_irq|set_debounce)\b",
     r"mtkv_eint_\1", ""),
]
def main():
    total = {name: 0 for name, *_ in RULES}
    touched = set()
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            ext = os.path.splitext(fn)[1]
            if ext not in (".c", ".h", ".S", ".dts", ".dtsi"):
                continue
            path = os.path.join(dirpath, fn)
            try:
                with open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
                    src = f.read()
            except OSError:
                continue
            out = src
            for name, exts, pat, rep, need in RULES:
                if ext not in exts:
                    continue
                if need and need not in path.replace("\\", "/"):
                    continue
                # 先按正则（兼容手写 patterns），匹配不上再按字面量重新来一遍
                out2, n = out, 0
                try:
                    out2, n = re.subn(pat, rep, out)
                except re.error:
                    n = 0
                if not n:
                    try:
                        out2, n = re.subn(re.escape(pat), rep, out)
                    except re.error:
                        n = 0
                if n:
                    out = out2
                if n:
                    total[name] += n
                    touched.add(path)
            if out != src:
                with open(path, "w", encoding="utf-8", errors="surrogateescape") as f:
                    f.write(out)

    print("== fix_73_renames 结果 ==")
    for name, *_ in RULES:
        print("  %-56s %d" % (name, total[name]))
    print("  改动文件数: %d" % len(touched))


if __name__ == "__main__":
    main()


