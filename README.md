# TB375FC · Android 18 / 7.3 GKI 云端编译

联想小新 Pad Pro 12.7 2025（TB375FC，MT6897 天玑 8300）高版本内核移植的 CI 脚手架。

## 这个仓库做什么

用 GitHub Actions（ubuntu-24.04，4 核 16GB，单次最长 5 小时 50 分）从官方 ACK 拉取
`kernel/manifest` 的 `common-android18-7.3-lts`（Linux 7.3.x）分支，用 Kleaf 编出
**纯 GKI aarch64 内核**，产物以 artifact 形式回传：

- `Image`：内核镜像（后续替换 `boot.img` 用）
- `System.map`：符号表
- `build.log` / `kernel-version.txt`：构建日志与基线版本

再往后才是本仓库存在的真正意义：把 `kquieter-debug` 那套 `kernel_aarch64_tb375fc_*`
Kleaf 目标和 `kernel_device_modules-7.3` 厂商模块接进来，编出**能在 TB375FC 上跑**的
`boot.img` + `vendor_dlkm`。

## 怎么跑

1. 打开仓库 **Actions** → 左侧 `build-gki-7.3` → 右侧 **Run workflow**
2. `target` 保持默认 `//common:kernel_aarch64`，`bazel_config` 选 `fast`
3. 跑完在本次 run 页面底部下载 `gki-7.3-<run_number>` artifact

> Actions 里 `repo sync` 大约 15–25 分钟，`bazel build --config=fast` 在 4 核上约 40–70 分钟。
> 首次运行前 10 分钟基本都在清磁盘和拉源码，属正常。

## 目录

```
.github/workflows/build-gki-7.3.yml   # 唯一的工作流
patches/                              # 可选，*.patch 会在编译前按文件名顺序打到 common/
```

## 基线

- manifest 分支：`common-android18-7.3-lts`
- kernel/common：Linux `7.3.1`，HEAD `e412b1a5c`（2026-12-11，Merge branch 'android18-7.3' into android18-7.3-lts）
- 说明：`android18-7.3` 目前没有 quarterly tag，基线随 `-lts` 分支浮动；要锁死就改 workflow 第 3 步为固定 commit

## 已知坑（后续接 TB375FC 时）

- `//common:kernel_aarch64` 只是纯 GKI，**不含** MTK 驱动；TB375FC 的 DTS 在厂商模块树里（`arch/arm64/boot/dts/mediatek/tb8792p1_64.dts`），不在 `common/`
- 厂商模块树要做 `kernel_device_modules-6.1 → -7.3` 迁移，关掉 `COMMON_CLK_MEDIATEK` / `PINCTRL_MTK_V2` / `CONFIG_MTK_AEE_FEATURE` / `CONFIG_MTK_IOMMU_MISC_TEST`
- 模块三处必须同步：`vendor_boot` ramdisk（222 个）、`vendor_dlkm` 镜像（271 个）、`modules.load`（192 项，顺序沿用原厂）
- GPU 侧 7.3 很可能要配 `libmali v1.r54p1` 用户态 blobs
