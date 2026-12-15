#!/usr/bin/env python3
"""把厂商 trace 头里 __assign_str(dst, src) 的两参数写法改成 7.3 的单参数形式。

7.3 的 include/trace/stages/stage6_event_callback.h：
    #undef __assign_str
    #define __assign_str(dst) do { ... __data_offsets.dst##_ptr_ ... } while (0)
源串由 __string()/__string_len() 自己记进 __data_offsets，不再需要第二个实参，
所以第二个实参直接丢掉，语义不变。

用法：fix_trace_assign.py <厂商树根目录>
"""
import os
import sys

TARGET = "__assign_str("


def split_args(s):
    """在 s 内部按顶层逗号切分（忽略括号内的逗号）。"""
    depth = 0
    args = []
    cur = []
    for ch in s:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            args.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    args.append("".join(cur))
    return args


def rewrite(text):
    """返回 (新文本, 改写处数)。"""
    out = []
    i = 0
    n = 0
    while True:
        j = text.find(TARGET, i)
        if j < 0:
            out.append(text[i:])
            break
        out.append(text[i:j])
        # 找匹配的右括号
        k = j + len(TARGET)
        depth = 1
        while k < len(text) and depth:
            if text[k] == "(":
                depth += 1
            elif text[k] == ")":
                depth -= 1
            k += 1
        if depth:
            out.append(text[j:])
            break
        inner = text[j + len(TARGET):k - 1]
        args = split_args(inner)
        if len(args) >= 2:
            out.append(TARGET + args[0].strip() + ")")
            n += 1
        else:
            out.append(text[j:k])
        i = k
    return "".join(out), n


def main():
    root = sys.argv[1]
    changed = 0
    scanned = 0
    for dirpath, _dirnames, filenames in os.walk(root):
        for fn in filenames:
            if not (fn.endswith(".h") or fn.endswith(".c")):
                continue
            path = os.path.join(dirpath, fn)
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    text = f.read()
            except OSError:
                continue
            if TARGET not in text:
                continue
            scanned += 1
            new, n = rewrite(text)
            if n:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(new)
                changed += n
                print("fix %-90s %d" % (os.path.relpath(path, root), n))
    print("__assign_str 改写 %d 处，扫描 %d 个文件" % (changed, scanned))


if __name__ == "__main__":
    main()
