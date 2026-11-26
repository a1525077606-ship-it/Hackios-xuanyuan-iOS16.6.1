# 小米 15 Ultra 上的 HakiOS 20G81

这是在小米 15 Ultra（`xuanyuan`，Snapdragon 8 Elite / SM8750）上运行 iOS 16.6.1（`20G81`）用户态的移植记录。内核基于 HakiOS 的 XNU 8796.121.2，真机测试通过 `fastboot boot` 临时启动。下列实验未刷写启动分区，Wi‑Fi 对照轮次导出日志后确认设备回到原厂 Android。

## 真机状态

| 功能 | 已观察到的结果 |
| --- | --- |
| 系统启动 | 进入 SpringBoard 桌面，可用触控打开「设置」，GPU驱动已适配，120高刷，电源键音量键与屏幕激发完成。 |
| UFS | 验证了读取路径。 |
| Wi‑Fi 扫描 | 同一单 PHY 镜像两次完成 2.4 GHz 扫描，分别发现 27 和 28 个网络。 |
| Wi‑Fi 关联 | WPA2 测试网络有成功关联样本，部分启动轮次仍会在认证、密钥安装或后续收发阶段中断。 |
| IPv4 和路由 | 已在部分轮次完成 DHCP 并获得局域网 IPv4 地址。其中一轮取得地址后有 `en0` 接口限定的默认路由，全局默认路由为空。稳定联网待验证。 |

从 [Wi‑Fi 调试记录](docs/wifi-bringup.md) 可查看同镜像多轮对照、原厂 Android 与 XNU 的 M2/M4 描述符差异，以及 DHCP 和路由的实测结果。记录截至 2026-11-27。

## 从源码构建

[构建说明](docs/build.md) 列出固定的上游版本、三个补丁、arm64 驱动对象和内核的构建步骤，以及完整真机镜像所需的板级输入。

## 项目参考

- 内核和用户态移植基于 HakiOS。实验记录中的归档提交为 `63fc2b4633bac3af8e57dadab9f5a8d4cb940438`。[HakiOS 上游仓库](https://github.com/oosexgang/hakios-xnu-kernel)
- 同机型 XNU 12377 移植提供板级启动和 Peach Wi‑Fi 初始化参考。[HakiOS 15 Ultra 移植](https://github.com/hchyhchyxh/hakios-arm64e-xuanwu)
- XNU 上的 ath12k 移植参考 UniXNU，原厂主机驱动对照使用 MiCode 的设备分支。[UniXNU Ath12kWifi](https://github.com/UniXNU/Ath12kWifi) · [MiCode xuanyuan WLAN 源码](https://github.com/MiCode/vendor_qcom_opensource_wlan/tree/xuanyuan-v-oss)
