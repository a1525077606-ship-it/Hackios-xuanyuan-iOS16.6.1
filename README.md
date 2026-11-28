# 小米 15 Ultra 上的 HakiOS 20G81

这是在小米 15 Ultra（`xuanyuan`，Snapdragon 8 Elite / SM8750）上运行 iOS 16.6.1（`20G81`）用户态的移植记录。内核基于 HakiOS 的 XNU 8796.121.2，真机测试通过 `fastboot boot` 临时启动。下列实验未刷写启动分区，Wi‑Fi 对照轮次导出日志后确认设备回到原厂 Android。

## 真机状态

| 功能 | 已观察到的结果 |
| --- | --- |
| 系统启动 | 进入 SpringBoard 桌面，可用触控打开「设置」，GPU驱动已适配，120高刷，电源键音量键与屏幕激发完成。 |
| UFS | 验证了读取路径。 |
| Wi‑Fi 扫描 | 同一单 PHY 镜像两次完成 2.4 GHz 扫描，分别发现 27 和 28 个网络。 |
| Wi‑Fi 关联 | 最新候选镜像在多轮真机测试中完成 WPA2 关联，取得 DHCP 租约，未观察到此前的导出卡死。 |
| IPv4 和路由 | DHCP 获得 IPv4 地址，接口 `en0` 的 mDNS responder 已就绪。Safari 官网访问结果仍需单独确认。 |

从 [Wi‑Fi 调试记录](docs/wifi-bringup.md) 可查看同镜像多轮对照、原厂 Android 与 XNU 的 M2/M4 描述符差异，以及 DHCP 和路由的实测结果。记录截至 2026-11-28。

## 从源码构建

[内核构建](docs/build.md) 提供固定的上游版本、arm64 Wi‑Fi 驱动和内核补丁。[15U 临时启动镜像](docs/boot.md) 提供原厂 DTB 重建、EFI、单核 RAM 镜像打包和 20G81 用户态卷配方，并记录图形版还需要的 UFS 接入。

## 项目参考

- 内核和用户态移植基于 HakiOS。实验记录中的归档提交为 `63fc2b4633bac3af8e57dadab9f5a8d4cb940438`。[HakiOS 上游仓库](https://github.com/oosexgang/hakios-xnu-kernel)
- 同机型 XNU 12377 移植提供板级启动和 Peach Wi‑Fi 初始化参考。[HakiOS 15 Ultra 移植](https://github.com/hchyhchyxh/hakios-arm64e-xuanwu)
- XNU 上的 ath12k 移植参考 UniXNU，原厂主机驱动对照使用 MiCode 的设备分支。[UniXNU Ath12kWifi](https://github.com/UniXNU/Ath12kWifi) · [MiCode xuanyuan WLAN 源码](https://github.com/MiCode/vendor_qcom_opensource_wlan/tree/xuanyuan-v-oss)
