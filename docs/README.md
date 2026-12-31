# 文档入口

项目概况见[仓库 README](../README.md)，维护规则见 [AGENTS.md](../AGENTS.md)。本文按用途索引文档；每篇文档开头的适用范围（镜像版本、机器、日期）决定它的适用条件，设备操作以现行手册为准。

## 1. 当前进展与任务

- [当前总体进展与 Touch ID v8–v18 状态（2026-12-31）](progress/2026-12-31-touchid-v8-v18-status.md)：全项目「做到/没做到」总表；Touch ID 从 v9 设置页入口推进到 v17 真机进入 KeyMint Gatekeeper enroll handler `0x5758` 返回 `-30`，v18 诊断镜像已刷 `boot_b` 待验证；附各版本 sha256 与下一步。
- [onyx KeyMint Gatekeeper enroll 路径反汇编与 SFS 错误码嫌疑（2026-12-31）](analysis/2026-12-31-onyx-keymint-gatekeeper-enroll-path.md)：命令表基址 `0x65578` 与正确布局、`0x5758` enroll → `0x19044 gk_storage_init` → `gk_is_sfs_file_present`/`qsee_get_uptime`/`qsee_kdf` 路径、FS listener `ENOENT=2` 与 TA 期望 `4` 的嫌疑。
- [持久双系统引导修复、v7 镜像与无线/指纹现状（2026-12-30）](progress/2026-12-30-persistent-dualboot-v7-and-peripheral-status.md)：v7-touch2 写入 `boot_b` 后真机菜单可进 iOS；Wi‑Fi/蓝牙尚未修好（新日志待取）；指纹当时仅完成取证与方案（2026-12-31 后续见上）。
- [onyx Goodix 光学 FOD 与 QTEE KeyMint 只读取证（2026-12-30）](analysis/2026-12-30-onyx-goodix-fod-forensics.md)：GPIO130/131、L16B、`/dev/xiaomi-fp`、`mfp-daemon`/`libgf_hal.so`、`fpapp`+`gfonyx`、`keymaster_a.img` 与 K90 差异。
- [onyx 光学指纹 + KeyMint 适配计划（2026-12-30）](plan/2026-12-30-onyx-fingerprint-keymint-plan.md)：P0 QTEE/`/dev/xiaomi-fp` → P1 Goodix HAL/KeyMint → P2 iOS 集成；文首与 §8 已补 2026-12-31 执行进展对照。
- [diag27 A/B 与 B2/B3 外设批上机（2026-12-29）](progress/2026-12-29-gpu-ab-and-b2-b3-ondevice.md)：`adreno8_tlbiva=0` 清除 SMMU 写权限故障但转出 `unmap range` BO 故障；diag29/30 GPU 判据 PASS；B2/B3 外设判据未取得日志证据。
- [unmap range 根因 + diag31 B3 probe 移位复跑（2026-12-29）](progress/2026-12-29-unmap-range-and-b3-probe.md)：根因是 `reap()` 把 `address=0` 未映射 buffer 送入 `gpuReleaseMapping()`；AW8697 日志移位后在 USBCDC 抓到 `no ACK at 0x5a on GPIO12/13`。根因分析见 [GPU unmap range 取证](analysis/2026-12-29-gpu-unmap-range-rootcause.md)。
- [AW8697 I2C 分步失败、供电/复位真值与屏幕文字解读（2026-12-29）](analysis/2026-12-29-aw8697-i2c-step-diagnosis-and-screen.md)：diag32 定位 `addr_w 0xb4` NACK 并修 `aw_line()`/GPIO38/5 µs 时序；Android 只读补采证实 `5-005a` AW8697 正常，剩余嫌疑为 iOS 侧 VDD 未使能；附 diag26 复跑 PASS 与 loader 自动重启画面释义。
- [B3 分步诊断与 diag26 竞态复跑进展（2026-12-29）](progress/2026-12-29-b3-step-diagnosis-and-diag26-rerun.md)：diag32/33/34 + diag26 复跑四轮判据、sha256 与 Android 只读补采汇总。
- [外部 API + GitHub 交叉分析后的 CP GPU 修复与合并驱动测试（2026-12-29）](progress/2026-12-29-gpu-fix-api-github-merged-test.md)：diag35 零地址解映射修复 PASS（diag36g 复验 PASS）、`NO_RANGE` 细因（PTE 冲突，非碎片）、外脑与 GitHub 思路索引；合并驱动臂 0 字节已定位到 `sensors_onyx`/`mesa_onyx`/`modem` 开关本身，非 cmdline 长度。
- [进展合并到 GitHub 与桌面归档整理（2026-12-29）](progress/2026-12-29-github-merge-and-desktop-bundle.md)：内核 `0026`–`0036` 补导出、README/CHANGELOG/补丁索引同步、桌面归档结构与验收边界。
- [基于 UniXNU + NativeMetal 深度分析的 onyx 移植适配方案（2026-12-29）](plan/2026-12-29-unixnu-native-metal-adaptation-plan.md)：两项目一手解剖、延伸手机方案对照、onyx 真值表、P0–P4 分阶段路线与止损边界。**当前最新方案。**
- [onyx 移植协作 AI 提示词集（2026-12-29）](plan/2026-12-29-unixnu-adaptation-ai-prompts.md)：总纲、只读分析、单变量改码、上机判据与四类专项提示词。
- [diag17：内核页对齐批量修复（2026-12-28）](progress/2026-12-28-diag17-16k-page-fix.md)：`diag16` 的纹理创建失败根因、修改清单、构建与注入校验、待上机验收项。
- [diag14～diag16：SpringBoard 首帧与 A8XX 描述符（2026-12-28）](progress/2026-12-28-diag14-16-springboard-draw.md)：per-client IOVA、LRZ base、A8XX 描述符修复，fence 全部 `wrc=0` 的实测证据。
- [分区与用户态重建（2026-12-24）](progress/2026-12-24-partition-and-userland.md)：清除 iOS18 残留、`darwin` 16 GiB / `darwin_var` 240 GiB / `darwin_nvram` 32 MiB 的划分依据。
- [RAM-only bring-up 第一轮（2026-12-21）](progress/2026-12-21-ram-only-bringup.md)：从 fastboot 临时引导到 GPU step14 的完整链路。
- [签名绕过突破（2026-12-21）](progress/2026-12-21-signature-bypass.md)：三个 boot-arg 消除 `ContextService.xpc` panic。
- [早期现状快照（2026-12-21）](progress/2026-12-21-status-snapshot.md)：当时的能力表，保留作对照。
- [路线图（2026-12-28）](plan/2026-12-28-roadmap.md)：阶段划分、验收门禁、仓库形态演进。
- [待办与候选](backlog/README.md)：按图形、系统、外设、工程分类的下一步候选。

## 2. 使用与部署

- [体验说明](user-guide.md)：在另一台同机型手机上复现的完整步骤。
- [双系统分区与持久化部署](plan/dual-boot-setup.md)：B 槽 + `darwin*` 分区，含回滚。
- [真机调试手册](plan/device-test-playbook.md)：刷机、抓日志、判据、失败回退。
- [排查与协作手册](plan/debugging-and-collaboration.md)：与外部模型协作、批量修复、证据留存。
- [K90 路线外设适配总表与批次计划（2026-12-28）](plan/2026-12-28-k90-route-peripheral-plan.md)：GPU 冻结、S3–S8 外设真值表与 B1–B9 批次。
- [早期 UEFI 启动壳手册](plan/uboot-boot-shell.md)：RAM-only 阶段怎么搭启动链，仍适用于排查 loader 问题。
- [BRINGUP 完整执行手册](plan/bringup-playbook.md)：2026-12-21 版全流程，历史参考。

## 3. 架构与契约

- [架构总览](plan/architecture.md)：启动链、内存、GPU、用户态注入、数据流。
- [跨层契约登记](contracts/README.md)：内核 sysctl / IOKit selector / boot-arg / 分区号等会跨仓库变动的常量。
- [硬件规格对账（2026-12-21）](analysis/2026-12-21-hardware-audit.md)：真机 DTB 与 bugreport 逐项核对。

## 4. 专题分析

- [K90 v0.3.9 全量逆向与 onyx 移植矩阵（2026-12-28）](analysis/2026-12-28-k90-v039-codebase-review.md)：六个仓库逐目录拆解，三档可移植性。
- [B4 传感器 onyx 真值补采（2026-12-28）](analysis/2026-12-28-b4-sensors-onyx-truth.md)：四颗物理芯片的 bus_type/bus_instance/地址/IRQ/标定/引脚候选与探测方案，含三份官方数据手册归档与 QMC6308 寄存器冲突裁决。
- [B4 `annibale_sensors_onyx.c` 离线移植（2026-12-28）](progress/2026-12-28-b4-sensors-onyx-driver.md)：SE 候选探测、官方寄存器序列、出厂标定与 XNU 编译验收；SE→bus 定案及 ALS DAF 待上机。
- [B5 短焦指纹 ABI 反汇编取证与 onyx 阶段 1（2026-12-28）](progress/2026-12-28-b5-fingerprint-onyx-abi.md)：从 K90 `kernel.bin`/`fptool` 取证 `/dev/annibale-fp` ioctl 与结构偏移，落地 onyx GPIO/FOD/AOI 骨架；Goodix QTEE TA 明确 `TA_BRIDGE_PENDING`。
- [B6 WCN7750 Wi-Fi / BT 真值与结构性差异（2026-12-28）](analysis/2026-12-28-b6-wcn7750-truth-gaps.md)：ath12k 不支持 WCN7750 的三源证据、BT UART GPIO40–43 适配与 Android 补采命令清单。
- [真机 Android 侧只读补采与方案纠错（2026-12-28）](analysis/2026-12-28-live-android-capture-truth.md)：无 PCI（icnss2+qca_cld3_wcn7750）、无 MHI（PAS+QMI+IPA）、gfonyx Goodix TA 定案、B4 SE 候选引脚全空闲实证、B8 相机节点清单。
- [A8XX 纹理与采样描述符布局（2026-12-28）](analysis/2026-12-28-a8xx-descriptor-layout.md)：对照 Mesa 26.2.5 的 `fd6_view` / `tu_sampler` 重排 packer。
- [内核 16 KB 页与 BO_MAP 冲突（2026-12-28）](analysis/2026-12-28-16k-page-bo-map.md)：`kIOReturnBadArgument` 的完整因果链。
- [LRZ base 寄存器错写（2026-12-28）](analysis/2026-12-28-lrz-base.md)：`diag15` 的 SMMU fault 根因。
- [参考项目跑通机制（2026-12-20）](analysis/2026-12-20-reference-project-mechanism.md)：K90 / 同 SoC 项目为什么能跑起来。
- [评估与适配方案（2026-12-21）](analysis/2026-12-21-adaptation-plan.md)：K90 到 onyx 的分层复用评估。
- [ABC 三路线攻克结论（2026-12-21）](analysis/2026-12-21-abc-three-routes.md)：三条技术路线的实测判定。
- [双内核路线决策（2026-12-21）](analysis/2026-12-21-dual-kernel-decision.md)：路线选择与放弃理由。
- [显示链移植实现方案（2026-12-21）](analysis/2026-12-21-display-chain.md)：源像素到 framebuffer 的方案。
- [源像素合成攻坚（2026-12-21）](analysis/2026-12-21-source-pixel-compositing.md)：与参考项目的对照。
- [GPU step1 野地址根因（2026-12-21）](analysis/2026-12-21-gpu-step1-wild-address.md)：RSC 基址 `0x16520000` → `0x17a20000`。
- [GPU 首帧止损点报告（2026-12-21）](analysis/2026-12-21-gpu-first-frame-stop.md)：L0–L4 判据。

## 5. 放置规则

| 内容 | 位置 |
|---|---|
| 未完成事项、候选方向与验收条件 | [backlog/](backlog/README.md) |
| 批次安排、架构决策、常设手册 | `plan/` |
| 原理、根因、调研与实测数据 | `analysis/` |
| 一轮一事的结果与专题链接 | `progress/` |
| 会跨仓库变动的常量 | [contracts/](contracts/README.md) |
| 脚本参数与产物 | 各脚本的 `--help` 与 [开发指南](development.md) |

新增、移动或改名文档后同步更新本文件与所有引用。