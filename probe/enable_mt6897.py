#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阶段3-2：把 KDM 里按 `ifneq ($(wildcard $(srctree)/$(src)/X.c),)` 守卫的
MT6897 平台件改成无条件挂载。

背景：#172 实测发现这些文件在 CI 的 O= 输出树里 wildcard 判定为假（源码树里单独
跑 make 判定为真），于是它们静默不进构建；配置项明明都是 =m。这里直接把守卫
那对 ifneq/endif 注释掉，让 obj-$(CONFIG_xxx) 生效。

用法： python3 enable_mt6897.py <KDM 路径>
幂等：已注释过的守卫不会重复处理。
"""
import io
import os
import sys

# 文件 -> 需要去掉 wildcard 守卫的源文件名（就是守卫里判断的那个文件）
TARGETS = {
    "drivers/clk/mediatek/Makefile": ["clk-mt6897.c"],
    "drivers/pinctrl/mediatek/Makefile": ["pinctrl-mt6897.c"],
    "drivers/soc/mediatek/Makefile": ["mtk-scpsys-mt6897.c"],
    "drivers/interconnect/mediatek/Makefile": ["mmqos-mt6897.c"],
    "drivers/misc/mediatek/cmdq/mailbox/Makefile": ["cmdq-platform-mt6897.c"],
    "drivers/misc/mediatek/vmm_spm/Makefile": ["mtk-vmm-spm.c"],
    "drivers/misc/mediatek/dcm/Makefile": ["mt6897_dcm_internal.c"],
    "drivers/misc/mediatek/slbc/Makefile": ["slbc_mt6897.c"],
    "drivers/soc/mediatek/devapc/Makefile": ["devapc-mt6897.c"],
    "drivers/misc/mediatek/mdp/Makefile": ["mdp_mt6897.c"],
    "drivers/gpu/drm/mediatek/mml/Makefile": ["mtk-mml-tp-mt6897.c"],
}
# 另外两个已知的守卫写法错误（slbc 顶层）
FIXUPS = {
    "drivers/misc/mediatek/slbc/Makefile": [
        ("ifneq (strip $(CONFIG_MTK_SLBC),)", "ifneq (, $(CONFIG_MTK_SLBC))"),
    ],
}
MARK = "# k73-forced"


def patch(path, names):
    if not os.path.exists(path):
        print("MISS 文件不存在: %s" % path)
        return 0
    lines = io.open(path, encoding="utf-8", errors="replace").read().split("\n")
    out, i, hits = [], 0, 0
    while i < len(lines):
        s = lines[i].strip()
        matched = None
        for n in names:
            if s.startswith("ifneq") and ("%s)" % n) in s and "wildcard" in s:
                matched = n
                break
        if matched and MARK not in lines[i]:
            out.append("%s ifneq 已移除(wildcard 在 O= 输出树判定为假): %s" % (MARK, lines[i]))
            hits += 1
            # 找同一层级的 endif（这些守卫内部没有嵌套 ifneq）
            j = i + 1
            depth = 0
            while j < len(lines):
                t = lines[j].strip()
                if t.startswith(("ifneq", "ifeq", "ifdef", "ifndef")):
                    depth += 1
                elif t == "endif":
                    if depth == 0:
                        break
                    depth -= 1
                j += 1
            out.extend(lines[i + 1:j])
            if j < len(lines):
                out.append("%s endif 已移除(配套上面): %s" % (MARK, lines[j]))
            i = j + 1
            continue
        out.append(lines[i])
        i += 1
    io.open(path, "w", encoding="utf-8").write("\n".join(out))
    print("OK    %-52s 移除 %d 处 wildcard 守卫 %s" % (path, hits, names))
    return hits


def main():
    if len(sys.argv) < 2:
        sys.exit("用法: python3 enable_mt6897.py <KDM>")
    kdm = sys.argv[1]
    total = 0
    for rel, names in TARGETS.items():
        total += patch(os.path.join(kdm, rel), names)
    for rel, pairs in FIXUPS.items():
        p = os.path.join(kdm, rel)
        if not os.path.exists(p):
            continue
        txt = io.open(p, encoding="utf-8", errors="replace").read()
        for a, b in pairs:
            if a in txt:
                txt = txt.replace(a, b)
                print("FIX   %-52s %s -> %s" % (rel, a, b))
        io.open(p, "w", encoding="utf-8").write(txt)
    print("enable_mt6897: 共移除 %d 处守卫" % total)


if __name__ == "__main__":
    main()
