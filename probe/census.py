#!/usr/bin/env python3
"""对 Kleaf/内核编译日志做错误普查。

区分三类，别混在一起看：
  1) 分析期错误（Bazel `ERROR:` / `Traceback` / `Error: xxx() missing ...`）——构建根本没开始，
     这种数字再小也不能当"错误面小"，必须先修 BUILD/API。
  2) 编译期错误（gcc/clang `error:`）——这才是真正要写兼容层的量。
  3) 链接/打包期（make *** 、ld.bfd error）。
用法: census.py <log>
退出码: 0 无论有没有错误（由 workflow 另行判定）
"""
import re
import sys
import collections

p = sys.argv[1] if len(sys.argv) > 1 else "probe.log"
try:
    txt = open(p, errors="replace").read()
except Exception as e:
    print("log not found:", e)
    sys.exit(0)

txt = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", txt)
lines = txt.splitlines()

# --- 1) 分析期 ---
bazel_err = [l for l in lines if re.match(r"^\s*ERROR:\s", l)]
traceback = [l for l in lines if "Traceback (most recent call last)" in l]
api_err = [l for l in lines if re.search(r"missing \d+ required positional argument|got an unexpected keyword argument", l)]

# --- 2) 编译期 ---
cerr = [l for l in lines if re.search(r"(?<![A-Za-z])error:", l) and not re.match(r"^\s*ERROR:", l)]

print("total lines:", len(lines))
print("bazel ERROR: lines:", len(bazel_err))
print("Traceback blocks:", len(traceback))
print("kleaf API signature errors:", len(api_err))
print("compile error: lines:", len(cerr))
print()

if bazel_err or traceback or api_err:
    print("!! 分析期就挂了，编译期统计无意义，先修 BUILD/Kleaf API")
    print()
    print("== 分析期错误原文（前 40 行） ==")
    shown = 0
    for i, l in enumerate(lines):
        if re.match(r"^\s*ERROR:\s", l) or "Traceback (most recent call last)" in l:
            for j in range(i, min(i + 12, len(lines))):
                print(lines[j][:300])
                shown += 1
                if shown > 40:
                    break
        if shown > 40:
            break
    print()
    print("== 分析期错误归类 ==")
    norm = collections.Counter()
    for l in bazel_err:
        s = re.sub(r"'[^']{0,80}'", "'X'", l)
        s = re.sub(r"\b\d+\b", "N", s)
        norm[s.strip()[:180]] += 1
    for s, c in norm.most_common(20):
        print("%6d  %s" % (c, s))
    print()

print("== Top 30 归一化编译错误（去掉行号/路径/引号内容） ==")
norm = collections.Counter()
for l in cerr:
    m = re.search(r"error:\s*(.*)", l)
    if m:
        s = re.sub(r"'[^']{0,80}'", "'X'", m.group(1))
        s = re.sub(r"\b\d+\b", "N", s)
        norm[s.strip()[:160]] += 1
for s, c in norm.most_common(30):
    print("%6d  %s" % (c, s))
print()

print("== 出错文件 Top 30 ==")
files = collections.Counter()
for l in cerr:
    m = re.match(r"^([^ :]+\.(?:c|h|S|lds)):", l)
    if m:
        files[m.group(1)] += 1
        continue
    m2 = re.search(r"([A-Za-z0-9_./+-]+\.(?:c|h|S|lds)):\d+", l)
    if m2:
        files[m2.group(1)] += 1
for f, c in files.most_common(30):
    print("%6d  %s" % (c, f))
print()

print("== 分类计数 ==")
cats = [
    ("implicit declaration of function（函数不存在）", r"implicit declaration of function"),
    ("no member named（结构体字段没了）", r"no member named"),
    ("unknown type name（类型没了）", r"unknown type name"),
    ("too few/many arguments（签名变了）", r"(too few arguments|too many arguments)"),
    ("No such file or directory（头文件没了）", r"No such file or directory"),
    ("undeclared（符号未声明）", r"undeclared"),
    ("incompatible pointer/type", r"incompatible (pointer|type)"),
    ("make: *** 失败目标", r"make.*\*\*\*"),
]
for name, pat in cats:
    print("%-46s %5d" % (name, len(re.findall(pat, txt))))
print()

print("== 最后 60 行编译错误 ==")
for l in cerr[-60:]:
    print(l[:300])
