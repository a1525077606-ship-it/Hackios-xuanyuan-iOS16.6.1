# 小米 15 Ultra Wi‑Fi 调试记录

[返回项目首页](../README.md)

设备为小米 15 Ultra（`xuanyuan`，SM8750），无线芯片为 Peach/QCC2072，系统为 HakiOS / iOS 16.6.1（`20G81`）。本文记录 2026-11-21 至 2026-11-28 的代表性真机实验。每轮使用 `fastboot boot` 临时启动，以 EFI 导出的日志核对连接阶段。QEMU 用于检查镜像启动和快照保存、恢复，Wi‑Fi 结果取自真机。文中的时间为每轮启动后的相对时间，镜像哈希用于识别实验样本。

## 2026-11-21 · 从固件启动到完成扫描

EFI 完成板级 PCIe 链路准备，XNU 接手后建立 MHI、QRTR/WLFW、HTC 和 WMI 通道。早期镜像可以把命令送到 Copy Engine（CE），但在配置部分 HTT 接收环后，WMI Echo 回包和 HTC 额度停止返回。CE 读指针仍会前进，WLFW 查询仍可应答。

逐笔对照时，配置 RX 补充环后 WMI Echo 仍正常，部分 MAC RX 环设置后开始超时。按原厂 Android 的记录核对环顺序、容量和共享指针。对齐指针槽以及连续提交的两轮实验中，增加第二个 PHY 的环后依然遇到 Echo 超时。

单 PHY 版本请求固件通告的模式 0，只配置 MAC0 的环和 RX 筛选。两轮收到 WMI Echo 及额度返还，随后在 2412–2472 MHz 完成扫描。

| 真机轮次 | 扫描结果 |
| --- | --- |
| 1 | `scans=1 networks=27 error=0` |
| 2，同镜像 | `scans=1 networks=28 error=0` |

镜像 SHA‑256 为 `6e702448f27d0f111966583f08facecdd065c9857732df4417a87db78b97d0e1`。双 PHY 配置在哪里失去应答仍待确认。

## 2026-11-26 · 同一镜像的认证和 DHCP 对照

以下三轮使用同一份带 IORegistry 观察点的镜像。用 CE2 管理帧、EAPOL、连接结果和 DHCP 日志交叉判断进度。

| 轮次 | 认证与连接 | DHCP |
| --- | --- | --- |
| 3 | 认证尝试 8 次，未记录到 EAPOL M1。驱动上报 `join result=2 error=60`。 | 未进入。 |
| 4 | 首次认证提交约 7 ms 后，CE2 收到 AP 的事务 2 回复，状态为 0。随后收到 M1 和 M3，驱动上报 `join result=0 error=0`。 | Discover 重试后使用 IPv4 链路本地地址。 |
| 5 | 进入 DHCP。 | 首个 Discover 提交后 17 ms 收到同一事务的 Offer，后续 Request 得到 ACK，接口获得局域网 IPv4 地址。 |

第 3 轮缺少同步空口抓包，AP 是否回复、回复是否到达手机仍待确认。第 5 轮的抓包比首个 Discover 晚约 2.4 秒，表里的 DHCP 交换由主机日志确认。第 5 轮中首发 Discover 的日志字段摘录如下，事务标识以占位符代替。

```text
t=87821 ms  DHCP Discover submitted, xid=<redacted>
t=87824 ms  TCL published, cookie=4
t=87836 ms  WBM completion, cookie=4
t=87841 ms  DHCP Offer, xid=<redacted>
t=88842 ms  DHCP Request, xid=<redacted>
t=88857 ms  DHCP ACK, xid=<redacted>
```

这段摘录按事件顺序整理，时间单位为毫秒。WBM 是发送缓冲完成记录的来源。

### 取得 IPv4 后的路由

另一份加了路由观察点的镜像在第 2 轮关联成功并收到 DHCP ACK。接口 `en0` 已激活，有 IPv4 地址和接口限定的默认路由，全局默认路由为空。采样显示 `configd` 在取得租约前后均持有 `en0` 的 `Never` 排名。已有记录尚未捕获 `configd` 选择该排名的分支。这个结果说明取得 DHCP 租约之后还需要分别核对接口状态、路由和实际流量。[Apple configd 的 IPMonitor 实现](https://github.com/apple-oss-distributions/configd/blob/main/Plugins/IPMonitor/ip_plugin.c)

## 2026-11-27 · 原厂 Android 主机侧对照

以 MiCode 的 `xuanyuan-v-oss` 源码为参照，将 XNU 候选的开放系统认证重试条件、按信标间隔计算的重试周期、默认 1000 ms 总超时和管理帧序号范围对齐。实验记录使用的源码提交为 `0472ba05a6b748c657ed70db9825f379f31d4226`。候选镜像的前两次真机启动都在第一次认证时收到 AP 回复，随后看到 M1 和 M3。两轮均未触发失败重试，因此这部分仍缺真机覆盖。候选镜像 SHA‑256 为 `e27caa6f27b6b8bda1a8789c48f37e84aca61a7bf5a4f5b2578905ffd7b35962`。[原厂 WLAN 驱动分支](https://github.com/MiCode/vendor_qcom_opensource_wlan/tree/xuanyuan-v-oss)

| 两轮结果 | 观察 |
| --- | --- |
| 第 1 轮 | `join result=0 error=0`。同一事务提交 6 次 DHCP Discover，导出中未见 Offer。 |
| 第 2 轮 | 收到两条状态为 0 的密钥安装事件，随后 XNU 报告重复释放。与日志 UUID 匹配的符号指出，检测发生于 CE 发送完成回调的 `kfree_skb`。首次释放位置仍待确认。 |

### M2/M4 在主机提交时的差异

原厂 Android 的 7 轮抓取共记录 14 个 M2/M4，当前 XNU 认证候选的 2 轮共记录 4 个。下表是主机提交给芯片时的记录。长度包含主机侧头部，空口帧长需要另行测量。

| 项目 | 原厂 Android | XNU 认证候选 |
| --- | --- | --- |
| 帧格式 | Ethernet | 802.11 QoS 帧，带 LLC/SNAP |
| M2 / M4 长度 | 135 / 113 字节 | 155 / 133 字节 |
| TCL 发送环 | 1 | 0 |
| TID | 6 | 7 |
| 返回缓冲管理器（RBM） | 9 | 5 |
| DMA 描述符 | 直接缓冲 | 扩展描述符 |

第 1 轮记录到 M4 对应的硬件完成事件，但主机密钥安装逻辑在 300 ms 处仍记录 `ack=0`。目前可确认两个观察点的结果有差异，尚未确定该完成事件是否带有有效 ACK，以及 ACK 状态是否送回了对应的握手实例。

### CE 调度对照与后续验证

单独调整 CE 调度的镜像，将省电定时器推进集中到 Wi‑Fi worker。真机第 1 轮收到了 M1/M3 和两条成功的密钥事件，驱动上报连接成功，导出中未复现内核 panic。此次握手仍用 ring 0 和扩展描述符。两个 DHCP 事务累计提交 15 次 Discover，未见 Offer。一轮结果不足以判断重复释放是否已经消失。

贴近原厂 M2/M4 发送字段的候选已构建。本记录截至日期内尚无该候选的真机结论。后续对照将核对同一帧的提交字段、硬件完成事件和握手层 ACK 状态，再单独跟踪 DHCP 事务以及 `en0` 的路由发布。

## 2026-11-28 · 修复日志导出越界并复测

此前手动松开 EFI 导出按键时，图形调度事件导出器会按记录中的窗口数量读取固定数组之外的事件。符号化后的第 4 轮 PC 对应读取窗口 `ready` 标志的指令，下标已到 142，而该镜像只分配 1 个窗口。运行时窗口读取和导出循环均增加容量上限。

同一修复镜像的真机记录为 SHA‑256 `ce48a2efbd29cb97826cb72ec197c4791eb95a7c54f054eb1497212b555439dd`。手动导出一次正常完成。该轮 DHCP 记录有 Discover 和 Request，mDNS responder 在 `en0` 就绪。四轮日志中三轮取得租约，一轮在观测开始前已进入 Request。暂未观察到之前的导出卡住。Safari 打开苹果官网的结果仍需单独记录，因此本页不把该现象作为网页访问已通过的证据。
