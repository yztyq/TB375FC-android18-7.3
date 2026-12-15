#!/usr/bin/env python3
"""
给「厂商增补版头文件」自动生成 shim。

背景：
  厂商树里有很多 include/linux/... 的文件，路径和 7.3 主树同名，
  但不是简单覆盖，而是「7.3 那份 + 一批厂商专用宏」。
  最典型：include/linux/soc/mediatek/mtk_sip_svc.h
      7.3 版本没有 MTK_SIP_TINYSYS_SCP_CONTROL / VCP / SSPM 等
      厂商版本有；两份文件用的是同一个 include guard __MTK_SIP_SVC_H，
  所以只要 7.3 那份先被包含进某个 TU，厂商那份就整份被 guard 掉，
  宏就永远看不到 —— 这正是 scp_helper.h 204 条 undeclared 的根因。

做法：
  逐个比对同名头文件里「定义了哪些宏」。凡是厂商有、7.3 没有的宏，
  把它的定义整段抄进一个 shim：
      #include_next <原路径>      # 先把 7.3 那份（或厂商完整版）拿进来
      ... 缺失的宏定义 ...
  shim 目录放在 -I 的最前面，于是无论谁先包含，宏都一定可见。

用法：
  gen_aug_shims.py <vendor_include_root> <k73_include_root> <out_root>
"""
import os
import re
import sys

DEF_RE = re.compile(r'^\s*#\s*define\s+([A-Za-z_]\w*)')


def collect(path):
    """返回 (有序 [(name, text)], name 集合)"""
    blocks = []
    names = set()
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            lines = f.readlines()
    except OSError:
        return blocks, names
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        m = DEF_RE.match(line)
        if not m:
            i += 1
            continue
        name = m.group(1)
        chunk = [line]
        while chunk[-1].rstrip('\n').endswith('\\') and i + 1 < n:
            i += 1
            chunk.append(lines[i])
        names.add(name)
        blocks.append((name, ''.join(chunk)))
        i += 1
    return blocks, names


def main():
    if len(sys.argv) != 4:
        print(__doc__)
        return 2
    vroot, kroot, oroot = sys.argv[1], sys.argv[2], sys.argv[3]
    made = 0
    macros = 0
    scanned = 0
    for dirpath, _dirnames, filenames in os.walk(vroot):
        for fn in filenames:
            if not fn.endswith('.h'):
                continue
            vpath = os.path.join(dirpath, fn)
            rel = os.path.relpath(vpath, vroot)
            kpath = os.path.join(kroot, rel)
            if not os.path.isfile(kpath):
                continue
            scanned += 1
            vblocks, vnames = collect(vpath)
            _kblocks, knames = collect(kpath)
            missing = [(nm, txt) for nm, txt in vblocks if nm not in knames]
            if not missing:
                continue
            out = os.path.join(oroot, rel)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, 'w', encoding='utf-8') as f:
                f.write('/* 自动生成：厂商增补宏 shim，勿手改。源: %s */\n' % rel)
                f.write('#include_next <%s>\n\n' % rel.replace(os.sep, '/'))
                for nm, txt in missing:
                    f.write('#ifndef %s\n' % nm)
                    f.write(txt if txt.endswith('\n') else txt + '\n')
                    f.write('#endif\n')
            made += 1
            macros += len(missing)
            if made <= 12:
                print('  shim: %s  (+%d 宏)' % (rel, len(missing)))
    print('aug-shim: 比对 %d 个同名头，生成 %d 个 shim，补 %d 个宏' % (scanned, made, macros))
    return 0


if __name__ == '__main__':
    sys.exit(main())
