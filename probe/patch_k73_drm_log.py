#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""K73 #195：给厂商 mediatek-drm 驱动挂 7.3 的 in-kernel DRM log client（屏幕日志）。

背景：
  - 7.3 新增 drivers/gpu/drm/clients/：CONFIG_DRM_CLIENT_SELECTION + CONFIG_DRM_CLIENT_LOG
    会在 DRM 设备上注册一个 nbcon console，把 printk 文本直接画到屏幕上，直到用户态
    SurfaceFlinger/DRM master 接管为止。
  - 厂商 mediatek_v2 驱动在 mtk_drm_bind() 里 drm_dev_register() 之后【没有任何】
    drm_client/fbdev 调用（mtk_drm_fbdev.c 全树无调用者），所以必须就地补一行
    drm_client_setup(drm, NULL)。
  - 该文件会被 fix_73_renames.py 就地修过（7.3 API 改名），所以不能整文件 overlay 覆盖，
    只能在所有修复脚本跑完之后就地改这一处。

用法：python3 patch_k73_drm_log.py <KDM 树根>
幂等：已打过（含 'k73-diag drm_client_setup' 标记）直接跳过。
"""
import io
import os
import sys

REL = "drivers/gpu/drm/mediatek/mediatek_v2/mtk_drm_drv.c"
MARK = "k73-diag drm_client_setup"
INC_ANCHOR = "#include <drm/drm_drv.h>\n"
INC_ADD = "#include <drm/clients/drm_client_setup.h> /* k73-diag: DRM log client */\n"
BIND_ANCHOR = "\tret = drm_dev_register(drm, 0);\n\tif (ret < 0)\n\t\tgoto err_deinit;\n"
BIND_ADD = (
    "\t/* k73-diag drm_client_setup: in-kernel DRM log client (printk -> screen) */\n"
    "#ifdef CONFIG_DRM_CLIENT_LOG\n"
    "\tdrm_client_setup(drm, NULL);\n"
    "#endif\n"
)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    tree = sys.argv[1]
    path = os.path.join(tree, REL)
    if not os.path.isfile(path):
        raise SystemExit("缺文件: %s" % path)
    with io.open(path, "r", encoding="utf-8", errors="surrogateescape") as f:
        src = f.read()
    if MARK in src:
        print("  mtk_drm_drv.c 已打过 DRM log client 补丁，跳过")
        return
    if INC_ANCHOR not in src:
        raise SystemExit("mtk_drm_drv.c 找不到 drm_drv.h include 锚点")
    if src.count(BIND_ANCHOR) != 1:
        raise SystemExit("mtk_drm_drv.c 里 drm_dev_register 锚点出现 %d 次（期望 1）"
                         % src.count(BIND_ANCHOR))
    src = src.replace(INC_ANCHOR, INC_ANCHOR + INC_ADD, 1)
    src = src.replace(BIND_ANCHOR, BIND_ANCHOR + BIND_ADD, 1)
    if src.count("{") != src.count("}"):
        raise SystemExit("大括号不平衡，放弃写入")
    with io.open(path, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(src)
    print("  mtk_drm_drv.c 打好：drm_client_setup() 已挂在 drm_dev_register() 之后")


if __name__ == "__main__":
    main()
