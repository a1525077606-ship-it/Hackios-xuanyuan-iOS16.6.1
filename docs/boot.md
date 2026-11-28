# 15U 的 EFI、设备树与临时启动镜像

[项目首页](../README.md) · [内核构建](build.md) · [真机记录](wifi-bringup.md)

这套配方适用于小米 15 Ultra（`xuanyuan` / SM8750）。用公开内核、板级 EFI 和 HakiOS 的 `hello` 程序可以生成单核 RAM 诊断镜像。20G81 的系统卷另从构建者本地的 iPhone X IPSW 生成。图形版还需要第 5 节列出的 UFS 接入；历史真机结果对应 [项目首页](../README.md) 中记录的实验镜像。

## 1. 从原厂镜像重建设备树

沿用 [内核构建](build.md) 中的 `PORT`、`BUILD`，准备 DTC（提供 `fdtoverlay` 和 `fdtget`）、mtools（提供 `mformat`、`mmd` 和 `mcopy`）、Python 3 和 LLVM。设 `LLVM` 为含 `clang`、`lld-link`、`ld.lld`、`llvm-objcopy`、`llvm-ar` 及 `llvm-lib` 的绝对路径。以下命令在 Bash 中运行。

从自己设备对应的原厂包准备 `vendor_boot.img` 和 `dtbo.img`，或使用同一槽位已导出的 `vendor_boot_a.img` 与 `dtbo_a.img`。参考输入来自原厂 `OS3.0.312.0.WOACNXM` 的备份。

```bash
OUT="$BUILD/boot-xuanyuan"
mkdir -p "$OUT"
python3 "$PORT/tools/package-boot.py" dtb \
  "$BUILD/stock/vendor_boot.img" "$BUILD/stock/dtbo.img" "$OUT/xuanyuan.dtb"
```

脚本从 `vendor_boot` 取首个 FDT，再应用 DTBO 的唯一 overlay。参考输出根节点的 `compatible` 为 `qcom,sun`，SHA‑256 为 `c58087f5fe0e830ef18a3d17d58e0da3ea38d8542a8314f37c929d2aea259c3e`。同一份 DTB 用于板级 EFI 源码包和 Android 容器末尾。第 4 节的 `DeviceTree.d22ap.im4p` 用于产生 XNU 的 Apple 平台描述。

## 2. 构建板级 EFI

准备相邻的 `uefi-dada` 和 `UniXNU` 工作目录。Mu 子模块和板级二进制依赖由 `uefi-dada` 固定，DarwinBoot 由 UniXNU 固定。保留这些依赖各自的许可条款。

```bash
cd "$BUILD"
git init uefi-dada
git -C uefi-dada fetch --depth 1 https://github.com/7Night-kqx/uefi-dada.git 794a84469fa576489a9fe4877ae6505478c8b126
git -C uefi-dada checkout --detach FETCH_HEAD
git -C uefi-dada submodule update --init --recursive

git init UniXNU
git -C UniXNU fetch --depth 1 https://github.com/UniXNU/UniXNU.git 82b847c4ac3f68a57024b3082ffa3a03442defd9
git -C UniXNU checkout --detach FETCH_HEAD
git -C UniXNU submodule update --init --recursive drivers/DarwinBoot

python3 "$PORT/tools/build-xuanyuan-efi.py" stage-board "$BUILD/uefi-dada" "$OUT/xuanyuan.dtb"
```

DarwinBoot 的预期提交是 `3c75734014cdab0acd9541e88057b7606ee7ae08`。用专用 EFI 工作目录应用上游 Mu 补丁并生成本机 BaseTools。macOS 需要 Xcode 命令行工具和 Python 虚拟环境。

```bash
cd "$BUILD/uefi-dada"
python3 -m venv "$BUILD/uefi-env"
source "$BUILD/uefi-env/bin/activate"
python -m pip install -r pip-requirements.txt

BASE="$PWD/Mu_Basecore"
git -C "$BASE" apply "$PWD"/Resources/MuPatches/*.patch
make -C "$BASE/BaseTools/Source/C" -j8
export EDK_TOOLS_BIN="$BASE/BaseTools/Source/C/bin"
export PATH="$LLVM:$BASE/BaseTools/BinWrappers/PosixLike:$EDK_TOOLS_BIN:$PATH"
export CLANG_BIN="$LLVM/" PYTHON_COMMAND="$(command -v python)"

BOARD=Platforms/Xiaomi/xuanyuanHighMem2gPkg/DeviceBuild.py
python "$BOARD" --update
python "$BOARD" TARGET=DEBUG ENABLE_SECUREBOOT=0 \
  FD_BASE=0xA7100000 FD_SIZE=0x300000 FD_BLOCKS=0x300 DEVICE_MODEL=0
FD="$PWD/Build/xuanyuanHighMem2gPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd"
test "$(wc -c < "$FD" | tr -d ' ')" = 3145728
```

固件映射地址为 `0xA7100000`，大小为 3 MiB。板级代码的许可见源文件与 [Mu‑Silicium 许可](../LICENSES/Mu-Silicium.txt)。

## 3. 生成 RAM 诊断镜像

使用 [内核构建](build.md) 中生成的 arm64 内核。这里建议先使用触控版构建，把测试范围限定到 EFI、XNU 单核交接和最小 PID 1。Receiver 固定接受 `cpus=1`。

```bash
HAKIOS="$BUILD/hakios"
KERNEL="$HAKIOS/xnu-src/xnu-8796.121.2/BUILD/obj/mach.development.bcm2837"
python3 "$PORT/tools/build-xuanyuan-efi.py" receiver "$HAKIOS" \
  "$OUT/XnupReceiver.efi" --llvm "$LLVM" --placeholder

(
  cd "$HAKIOS"
  source xnu-env.sh
  xnu-clang -arch arm64 -Os -static -nostdlib -ffreestanding \
    -fno-stack-protector -fno-builtin -Wl,-e,_start -Wl,-pagezero_size,0x100000000 \
    -o "$OUT/hello" userland/src/hello.c
)
python3 "$HAKIOS/xnuloader/mkpayload.py" --output "$OUT/ram.xnup" --cmdline cpus=1 \
  "kernel=$KERNEL" "ramdisk=$OUT/hello"
python3 "$PORT/tools/package-boot.py" boot "$FD" "$OUT/XnupReceiver.efi" \
  "$OUT/xuanyuan.dtb" "$OUT/ram.xnup" "$OUT/xuanyuan-ram.img" --llvm "$LLVM"
```

打包脚本把 BootShim、3 MiB FD 和 64 MiB FAT32 按顺序压缩进 Android boot v4 的 kernel 区，随后附上原厂合并 DTB。FAT 的 `EFI/UniXNU/unixnu.toml` 选择 receiver，receiver 读取 `EFI/hakios/payload.bin`；XNUP 上限为 63 MiB。脚本会解压回读、核对 FAT 内容并输出各输入与成品的 SHA‑256。

在 Apple Silicon 上，用本地已准备的子模块重建了 BaseTools、板级 FD、ARM64 receiver 和最小 PID 1，并生成可回读的 Android boot v4 镜像。将同一 kernel 区交给上游 `mkbootimg.py` 时，得到的容器逐字节一致。

已解锁的 15U 可在 bootloader fastboot 模式下用以下命令试跑 RAM 诊断镜像。电脑端生成和回读成功之后，仍要在真机分别确认 EFI 画面和 XNU/PID 1 的运行结果。

```bash
fastboot getvar product
# 输出 product: xuanyuan 后再执行下一行
fastboot boot "$OUT/xuanyuan-ram.img"
```

## 4. 从本地 IPSW 生成 20G81 用户态卷

使用自己取得的 iPhone X `20G81` restore IPSW（`iPhone10,3` / `d22ap`）。使用单独的 HakiOS 固定版本工作树，按 [内核构建](build.md) 第 3 节准备 HakiOS 工具链和 SDK。另需可读取 APFS 的 7‑Zip（`7z`，23 或更新版本）以及足够的可用磁盘空间。

```bash
HAKIOS="$BUILD/hakios-userland"
IPSW="$BUILD/inputs/iPhone10,3_iPhone10,6_16.6.1_20G81_Restore.ipsw"
python3 "$PORT/tools/build-20g81-userland.py" "$IPSW" --inspect
python3 "$PORT/tools/build-20g81-userland.py" "$IPSW" --hakios "$HAKIOS"
bash "$HAKIOS/xnuloader/mkidentity.sh" "$HAKIOS/sysimage/DeviceTree.d22ap.im4p"
python3 "$PORT/tools/build-xuanyuan-efi.py" receiver "$HAKIOS" \
  "$OUT/XnupReceiver-20G81.efi" --llvm "$LLVM" --identity "$HAKIOS/xnuloader/identity.h"
```

脚本按 `BuildManifest.plist` 选择根文件系统、SystemOS Cryptex、AppOS Cryptex 和设备树，再调用 HakiOS 的解包和 APFS 生成逻辑，输出 `userland/root.apfs` 与 `userland/system.apfs`。如果此前运行过用户态构建，请从干净的专用工作树重新运行，脚本会拒绝复用旧的解包目录。IPSW、提取物、`identity.h` 和 APFS 均是本机输入或产物。

用 20G81 的清单验证了成员选择，用本地已解包的 20G81 数据重新生成了 4 MiB 的 `root.apfs` 和约 2.4 GiB 的 `system.apfs`，两份卷的 APFS 超级块校验均通过。完整 IPSW 到 APFS 的连续运行待验证。

## 5. 图形版还需要的真机组件

历史图形实验的 boot v4 外壳沿用第 3 节格式，XNUP 里放带对应补丁的内核和小型启动 APFS。数 GB 的系统卷与 OS Cryptex 通过板级 UFS 读取路径提供。第 4 节的 `system.apfs` 是 HakiOS 上游格式的系统卷，超过 63 MiB；公开的单核 receiver 目前只实现 RAM 交接。

要复现桌面，需要同一组 UFS 只读交接源码、启动 APFS 的挂载逻辑、内核侧 UFS 与 Cryptex 接入，以及与这组代码匹配的卷映射。当前脚本在电脑上可用原实验 EFI、DTB 和 XNUP 重建并验证 Android 外壳；从公开源码重建图形版、Wi‑Fi 交接及真机验证仍待补齐。
