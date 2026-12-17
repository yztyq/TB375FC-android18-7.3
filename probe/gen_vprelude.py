#!/usr/bin/env python3
"""
生成「强制厂商版优先」的前置头（vprelude）。

问题：厂商树和 7.3 主树里同名头文件共用同一个 include guard
（如 linux/rpmb.h 都是 __RPMB_H__）。只要 7.3 那份先被任何路径包含进来，
厂商那份就整份被 #ifndef 跳过 —— 结构体、typedef、函数声明全部消失，
于是报 incomplete definition / no member named / unknown type name。

靠调 -I 顺序不可靠（kbuild 自己的 -I 在中间，且不同 TU 入口不同）。
这里改成最直接的办法：给厂商 TU 强制包含一个前置头，
它先 #undef 掉那份 guard，再用【厂商文件的绝对路径】把厂商版拉进来。
于是厂商版一定先进，7.3 那份反而被 guard 挡住 —— 对厂商 TU 而言正确。

用法：
  gen_vprelude.py <vendor_include_root> <k73_include_root> <out_file>
"""
import os
import re
import sys

GUARD_RE = re.compile(r'^\s*#\s*(ifndef|define)\s+([A-Za-z_]\w*)')


def find_guard(path):
    """取文件头部的 ifndef/define guard 名"""
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            lines = [next(f, '') for _ in range(40)]
    except OSError:
        return None
    pending = None
    for line in lines:
        m = GUARD_RE.match(line)
        if not m:
            continue
        kind, name = m.group(1), m.group(2)
        if kind == 'ifndef':
            pending = name
        elif kind == 'define' and pending == name:
            return name
    return None


SKIP_SUBSTR = (
    '/rpmsg/',                 # 成员里直接用 struct rpmsg_device，前置会 4392 条 incomplete
    'mediatek_v2/',            # 厂商 DRM 内部头，前置会连带 cmdq/drm 原型混战
    '/drm/',
    'mtk-cmdq',                # cmdq 另有专门前置（base + ext），这里不能碰：ext 和 base 共用 guard
    'mfd/mt6397/rtc.h',        # 7.3 自带同名头（mainline mt6397）。前置厂商版会全局注入
                               # mtk_rtc_spare_enum / rtc_reg_set / struct mtk_rtc_data，
                               # 于是 mt6685/rtc.h 整份被判重定义（#53 里 16 条），
                               # 且 mt6685 驱动拿到的是 mt6397 的结构体
                               # （no member 'chip_version'/'cali_reg_fields' 17 条）。
                               # 这个头只给 mt6397 PMIC 用，6685 平台不需要全局前置。
)


def main():
    if len(sys.argv) != 4:
        print(__doc__)
        return 2
    vroot, kroot, outfile = sys.argv[1], sys.argv[2], sys.argv[3]
    if not os.path.isdir(vroot) or not os.path.isdir(kroot):
        print('vprelude: 源目录不存在，跳过 (%s / %s)' % (vroot, kroot))
        return 0
    entries = []
    skipped = []
    for dirpath, _d, files in os.walk(vroot):
        for fn in files:
            if not fn.endswith('.h'):
                continue
            vpath = os.path.join(dirpath, fn)
            rel = os.path.relpath(vpath, vroot)
            if not os.path.isfile(os.path.join(kroot, rel)):
                continue
            # rpmsg 系列的厂商头把 struct rpmsg_device/endpoint 直接当成员用，
            # 前置包含时基类还没定义，一次能炸出 4000+ 条 "field has incomplete type"。
            # 这类「不自洽」的头不能强制前置，交给普通 -I 顺序处理。
            rel_u = rel.replace(os.sep, '/')
            if any(s in rel_u for s in SKIP_SUBSTR):
                skipped.append(rel)
                continue
            entries.append((rel, os.path.abspath(vpath), find_guard(vpath)))
    entries.sort()
    with open(outfile, 'w', encoding='utf-8') as f:
        f.write('/* 自动生成：强制厂商版同名头优先。勿手改。*/\n')
        f.write('/* 共 %d 个同名头 */\n\n' % len(entries))
        for rel, abspath, guard in entries:
            f.write('/* %s */\n' % rel.replace(os.sep, '/'))
            if guard:
                f.write('#ifdef %s\n#undef %s\n#endif\n' % (guard, guard))
            f.write('#include "%s"\n\n' % abspath.replace(os.sep, '/'))
    print('vprelude: 强制包含 %d 个厂商同名头 -> %s' % (len(entries), outfile))
    if skipped:
        print('vprelude: 跳过不自洽的头 %d 个: %s' % (len(skipped), ', '.join(skipped[:5])))
    return 0


if __name__ == '__main__':
    sys.exit(main())

