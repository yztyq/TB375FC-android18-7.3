#
# Copyright (C) 2015 MediaTek Inc.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 2 as
# published by the Free Software Foundation.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#

#
# Makefile for misc devices that really don't fit anywhere else.
#

MTK_CUSTOM_PATH  := $(DEVICE_MODULES_PATH)/drivers/misc/mediatek


subdir-ccflags-y += -I$(MTK_CUSTOM_PATH)/lens/vcm/proprietary/main2/inc
subdir-ccflags-y += -I$(MTK_CUSTOM_PATH)/lens/vcm/proprietary/main2/common/lc898212xdaf_f/inc

obj-$(CONFIG_MTK_LENS)    += main2af.o

main2af-y  += main2_lens.o
main2af-y  += common/ak7371af/AK7371AF.o
main2af-y  += common/ak7374af/AK7374AF.o
main2af-y  += common/bu64748af/bu64748_function.o
main2af-y  += common/bu64748af/bu64748af.o
main2af-y  += common/lc898212xdaf_f/LC89821x_STMV.o
main2af-y  += common/lc898212xdaf_f/LC898212XDAF_F.o
main2af-y  += common/lc898217af/LC898217AF.o
main2af-y  += common/lc898217afa/LC898217AFA.o
main2af-y  += common/lc898217afb/LC898217AFB.o
main2af-y  += common/lc898217afc/LC898217AFC.o
main2af-y  += common/dw9718taf/DW9718TAF.o
main2af-y  += common/gt9772af/GT9772AF.o
# k73：proprietary 下 main / main2 / main3 / sub / sub2 五份 lens_list.h
# 共用同一个 include guard (_LENS_LIST_H)，谁先被包含谁就锁死整条后缀映射
# (函数会落成 _Main / _Main2 / _Main3)。厂商原树靠 -I 顺序决定，出树编译时
# 顺序不稳，导致驱动侧落 _Main 而调用侧要 _Main2，成为未解析符号。
# 这里直接 -include 本槽位的 lens_list.h：它在所有 #include 之前展开，
# 先占住 guard，后面的 lens_info.h -> lens_list.h 自然就跳过了。
subdir-ccflags-y += -include $(MTK_CUSTOM_PATH)/lens/vcm/proprietary/main2/inc/lens_list.h
