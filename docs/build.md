# 构建小米 15 Ultra 的 HakiOS 内核和 Peach Wi‑Fi 驱动

[项目首页](../README.md) · [Wi‑Fi 真机记录](wifi-bringup.md) · [临时启动镜像](boot.md)

这套补丁提供三个构建单元。首先生成独立的 arm64 Mach‑O Wi‑Fi 驱动对象，再用 HakiOS 构建 XNU。启用 Wi‑Fi 时还要在本机生成固件对象，一同链接进内核。

| 补丁 | 应用位置 | 内容 |
| --- | --- | --- |
| [xnu-xuanyuan-touch.patch](../patches/xnu-xuanyuan-touch.patch) | HakiOS 源码根目录 | S3910 触控协议和板级接入，正常返回 EFI 时停止触控。 |
| [xnu-xuanyuan-wifi.patch](../patches/xnu-xuanyuan-wifi.patch) | 上一补丁之后的 HakiOS 根目录 | EFI 交接读取、PCIe 和 DMA 接入、原厂固件加载及 HakiOS 网络接口。 |
| [peach-ath12k.patch](../patches/peach-ath12k.patch) | 构建脚本生成的驱动源码树 | Peach 的 MHI、QMI、HTC/WMI、HTT 和站点代码改动。构建脚本应用此补丁。 |

公开配置使用已归档的早期驱动源码，禁用了依赖实验室 AP 标识和探测报文的分支。调试记录中的后续 CE 调度、原厂 M2/M4 对齐和 DHCP 诊断镜像使用了额外探针。它们的 SHA‑256 用于识别原始实验样本。

## 1. 准备源码

使用 Apple Silicon Mac、Xcode 命令行工具、Git 和 Python 3。HakiOS 还需要其上游脚本准备的 SDK 和工具链。构建路径使用无空格的绝对路径，以下示例假定当前发布仓库位于 `$HOME/src/hakios-xuanyuan-20g81`。

```bash
PORT="$HOME/src/hakios-xuanyuan-20g81"
mkdir -p "$HOME/src/xuanyuan-build"
cd "$HOME/src/xuanyuan-build"
BUILD="$PWD"

git init hakios
git -C hakios fetch --depth 1 https://github.com/oosexgang/hakios-xnu-kernel.git 63fc2b4633bac3af8e57dadab9f5a8d4cb940438
git -C hakios checkout --detach FETCH_HEAD

git init pagani
git -C pagani fetch --depth 1 https://github.com/IssacL04/UniXNU-Pagani-Drivers.git c888efd3ce1b817d13f28783a77cf689cb2255c9
git -C pagani checkout --detach FETCH_HEAD

git clone --depth 1 --branch v7.0.14 --filter=blob:none --sparse https://github.com/gregkh/linux.git linux
git -C linux sparse-checkout set drivers/net/wireless/ath/ath12k drivers/bus/mhi drivers/soc/qcom include
```

Linux `v7.0.14` 的提交应为 `458c6079fc1d41d564c37679c8ace02cd83ee817`。驱动构建脚本会检查 Linux 和 Pagani 的提交。HakiOS 的 `xnu/apply.sh` 会校验 Apple XNU `c54f35ca767986246321eb901baf8f5ff7923f6a` 与 HFS 输入。[HakiOS 上游](https://github.com/oosexgang/hakios-xnu-kernel) · [Pagani 驱动](https://github.com/IssacL04/UniXNU-Pagani-Drivers) · [Linux v7.0.14](https://github.com/gregkh/linux/tree/v7.0.14)

## 2. 构建驱动对象

```bash
python3 "$PORT/tools/build-wifi.py" "$BUILD/linux" "$BUILD/pagani" "$BUILD/peach"
file "$BUILD/peach/ath12k.o"
```

最后一个参数必须指向尚未创建的目录。脚本会应用补丁、编译并链接 `ath12k.o`，同时写出 `undefined.txt`，列出最终由内核解析的符号。这一步不需要设备或固件。

## 3. 应用内核补丁

在生成 XNU 树之前，先将补丁应用到 HakiOS 源码根目录。上游脚本随后会把修改后的输入驱动和返回 EFI 钩子放到 XNU 的正确位置。

```bash
cd "$BUILD/hakios"
git apply --check "$PORT/patches/xnu-xuanyuan-touch.patch"
git apply "$PORT/patches/xnu-xuanyuan-touch.patch"
git apply --check "$PORT/patches/xnu-xuanyuan-wifi.patch"
git apply "$PORT/patches/xnu-xuanyuan-wifi.patch"
bash xnu/apply.sh
cp -R drivers/input/xuanyuan xnu-src/xnu-8796.121.2/bsd/dev/
bash xnu-deps/setup.sh --stage1
bash xnu-deps/setup.sh --stage2
```

只构建带触控接入的内核时，运行 `bash xnu-build.sh -j8 build`。继续构建 Wi‑Fi 版时，先执行下一节。

## 4. 链接带 Wi‑Fi 的内核

固件输入由构建者从自己的同型号设备或原厂系统准备。实验使用 Android `OS3.0.314.0.WOACNXM`，将 `amss20.bin`、`regdb_xiaomi.bin`、`bd_o1.elf`、`phy_ucode20.elf`、`aux_ucode20.elf` 和 `qdss_trace_config_v2.cfg` 放进同一目录。准备脚本逐一校验这些文件的 SHA‑256，并以未压缩形式生成本地固件对象。

```bash
cd "$BUILD"
git init reference-xuanwu
git -C reference-xuanwu fetch --depth 1 https://github.com/hchyhchyxh/hakios-arm64e-xuanwu.git 45fec237ffc005188432fd00e3b89611564b1d27
git -C reference-xuanwu checkout --detach FETCH_HEAD

python3 "$PORT/tools/prepare-wifi-kernel.py" \
  "$BUILD/hakios" "$BUILD/pagani" "$BUILD/reference-xuanwu" \
  "$BUILD/stock-firmware" "$BUILD/peach-firmware"

cd "$BUILD/hakios"
bash xnu-build.sh -j8 build MEMORY_SIZE=8589934592 SYSCTL_HW_PHYSICALCPU=8 \
  KERNEL_BUILDS_IN_PARALLEL=1 BUILD_DSYM=0 BUILD_XNU_LIBRARY=0 \
  "HAKIOS_OBJECTS=$BUILD/peach/ath12k.o $BUILD/peach-firmware/wifi-firmware.o"

file xnu-src/xnu-8796.121.2/BUILD/obj/mach.development.bcm2837
xcrun nm -j xnu-src/xnu-8796.121.2/BUILD/obj/mach.development.bcm2837 |
  grep -E '^_(hakios_s3910_stop|xuanyuan_wifi_quiesce|nw_wifi_start|peach_fw_0)$'
```

这里从同机型参考树取得 MHI 寄存器头文件，由本仓库的 XNU 补丁接入 20G81 对应的 HakiOS 构建。内核构建产物位于 `xnu-src/xnu-8796.121.2/BUILD/obj/mach.development.bcm2837`。[同机型 MHI 参考](https://github.com/hchyhchyxh/hakios-arm64e-xuanwu)

在 Apple Silicon 和 Xcode 27.2 上，从公开 HakiOS 源码归档重新应用补丁，复用了本机已准备的 SDK 和工具链。驱动对象与带 Wi‑Fi 的 arm64 内核均完成链接，内核符号表包含上述四个符号。命令显式选择上游 `build` 目标，产出此项目所需的独立内核。上游默认 `all` 还会执行符号集和调试脚本的后处理，在此工具链下会报错。

## 5. 真机环境与复现边界

Wi‑Fi 内核预期由 15U 的板级 EFI 在设备树 `/chosen` 写入 `xuanyuan-wifi` 属性。数据布局见内核补丁中的 `xuanyuan-wifi-handoff.h`，依次为 BAR 地址和大小、DMA 地址和大小、SMMU 上下文。EFI 需要先完成端点准备，并提供该板的 64 MiB DMA 窗口。

按 [临时启动镜像](boot.md) 生成板级 EFI、原厂设备树、单核 RAM 诊断镜像和 20G81 用户态卷。图形版还依赖 UFS 只读交接和匹配的启动卷。真机连接结果以 [Wi‑Fi 调试记录](wifi-bringup.md) 中对应镜像的实验为准。

## 源码与许可

补丁保留源码中的 SPDX 标识和版权声明。XNU/HakiOS 代码以各自的许可声明为准。Apple XNU 变更涉及 APSL 2.0，Pagani 的板级和触控代码使用 BSD‑2‑Clause‑Patent。Linux ath12k、MHI 和 QMI 的许可分别以其源文件为准。补丁中的兼容层和生成器来源参见 Pagani 的 `ORIGIN.md` 和同机型参考项目的 `NOTICE.md`。[APSL 2.0 文本](../LICENSES/APSL-2.0.txt) · [BSD‑2‑Clause‑Patent 文本](../LICENSES/BSD-2-Clause-Patent.txt)

仓库提供源码补丁和构建工具。SDK、原厂固件、iOS 用户态及编译产物由构建者在自己的环境中准备。[HakiOS 许可](https://github.com/oosexgang/hakios-xnu-kernel/blob/63fc2b4633bac3af8e57dadab9f5a8d4cb940438/LICENSE.APSL) · [Pagani 许可](https://github.com/IssacL04/UniXNU-Pagani-Drivers/blob/c888efd3ce1b817d13f28783a77cf689cb2255c9/LICENSE) · [同机型项目 NOTICE](https://github.com/hchyhchyxh/hakios-arm64e-xuanwu/blob/main/NOTICE.md) · [同机型项目 MIT 文本](../LICENSES/MIT-xuanwu.txt)
