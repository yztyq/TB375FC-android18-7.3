#!/usr/bin/env python3
"""对 Kleaf/内核编译日志做错误普查：总数、归一化 Top、出错文件 Top、分类计数。"""
import re, sys, collections

p = sys.argv[1] if len(sys.argv) > 1 else "probe.log"
try:
    txt = open(p, errors="replace").read()
except Exception as e:
    print("log not found:", e)
    sys.exit(0)

txt = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", txt)
lines = txt.splitlines()
err = [l for l in lines if re.search(r"\berror:", l)]

print("total lines:", len(lines))
print("error: lines:", len(err))
print()

print("== Top 30 归一化错误（去掉行号/路径/引号内容） ==")
norm = collections.Counter()
for l in err:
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
for l in err:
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

print("== 最后 60 行 error ==")
for l in err[-60:]:
    print(l[:300])
