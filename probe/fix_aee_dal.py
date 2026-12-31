#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把厂商 aee_rs.c 里 4 处 DAL_* 调用守卫改成「只有编译成模块时才调」。

背景：我们把 MTK AEE 三件套从 =m 改成 =y（为了控制台/panic 早注册），
aee_rs.c 里原先在 `#if IS_ENABLED(CONFIG_DEVICE_MODULES_DRM_MEDIATEK)` 下直接调
DAL_Printf / DAL_SetColor / DAL_Clean / DAL_SetScreenColor。当 aed 是模块时这些
符号由 drm 模块在运行期解析，没问题；一旦 aed 编进 vmlinux，链接期就要求 vmlinux
里存在这些符号 —— 实际不存在，于是：

    ld.lld: error: undefined symbol: DAL_SetColor
    ld.lld: error: undefined symbol: DAL_Clean
    ld.lld: error: undefined symbol: DAL_SetScreenColor
    ld.lld: error: undefined symbol: DAL_Printf
    make[3]: *** [scripts/Makefile.vmlinux:72: vmlinux.unstripped] Error 1

结果 vmlinux/Image 根本没产出，CI 却因为脚本吞错显示 success、artifact 里只有
一个 IMAGE-MISSING.txt。

修法：把守卫加上 `&& defined(MODULE)`，语义与官方一致 —— aed 是模块才走 DAL，
编进 vmlinux 时走进 #else 分支（只打印一句 pr_info）。脚本幂等。
用法：python3 fix_aee_dal.py <KDM 路径>
"""
import io
import os
import sys

OLD = "#if IS_ENABLED(CONFIG_DEVICE_MODULES_DRM_MEDIATEK)\n"
NEW = "#if IS_ENABLED(CONFIG_DEVICE_MODULES_DRM_MEDIATEK) && defined(MODULE)\n"


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    kdm = sys.argv[1]
    path = os.path.join(kdm, "drivers", "misc", "mediatek", "aee", "aed", "aee_rs.c")
    if not os.path.isfile(path):
        raise SystemExit("缺文件: %s" % path)
    with io.open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
        src = f.read()
    if "CONFIG_DEVICE_MODULES_DRM_MEDIATEK) && defined(MODULE)" in src:
        print("  aee_rs.c 已打过 DAL 守卫补丁，跳过")
        return
    n = src.count(OLD)
    if n == 0:
        raise SystemExit("aee_rs.c 里找不到守卫 `%s`，源码可能变了" % OLD.strip())
    src = src.replace(OLD, NEW)
    with io.open(path, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(src)
    print("  aee_rs.c 打好：%d 处 DAL 守卫改成「仅模块内启用」" % n)


if __name__ == "__main__":
    main()
