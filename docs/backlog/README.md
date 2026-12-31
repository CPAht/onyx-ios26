# 待办与候选

按「能在一轮内验证」的单位拆分。每条写清现状、判据、依赖；做完就删掉，结论进 `docs/progress/`。

## 1. 图形（⏸ 冻结，2026-12-28 转 K90 外设路线）

> GPU 竞态（SMMU 写权限故障 / TLB 假说）暂停修复；保留 diag17–26 证据与 diag27-tlbiva0 镜像。恢复条件与后续见 `docs/plan/2026-12-28-k90-route-peripheral-plan.md` §0。

| 编号 | 事项 | 现状 | 判据 |
|---|---|---|---|
| G1 | 纹理 BO_MAP 修复上机 | `diag19`/`diag20` 已通过：`IoKitError=0`、`Failed to allocate=0` | `newTextureWithDescriptor -> nil` = 0 |
| G2 | 去掉 DRAW-SKIP 后画面完整性 | `diag19`/`diag20` 已通过：`DRAW-SKIP=0`、`wrc=0` 69/81 次 | `DRAW-SKIP` = 0，桌面每 pass 多条 draw |
| G3 | BootUI 退出 | `diag19`/`diag20` 已通过：`removeOverlayWithAnimationSettings` / `didFinishFirstBoot` / `shell launched` 均为 1；`Sustaining` 只是切换期瞬时保持 | overlay 实际 dismiss、桌面无覆盖层 |
| G4 | A8XX 采样器字段回归 | 已按 Mesa 重排 | 带 mip 的纹理采样结果正确（非全黑/全白） |
| G5 | UBWC 解压路径 | 未验证 | 压缩纹理（fmt 43 等）创建成功且内容正确 |
| G6 | `compiler-shim` 的 A740 硬编码分支 | 未审计 | 全量 shader 语料无 A740 分支命中 |
| G7 | SSBO / `ldib` 语义 | 未覆盖 | 计算着色器写回 buffer 校验通过 |
| G8 | 4 KB scanout 锚点与 16 KB 页共存 | `diag19`/`diag20` 无 BO 门禁错误；偶发竞态仍待 `diag20` 谓词压测 | BO_IMPORT 无 `kIOReturnBadArgument` |

## 2. 系统与存储

| 编号 | 事项 | 现状 | 判据 |
|---|---|---|---|
| S1 | `/private/var` 可写链路 | 部分验证：v14 起 Gatekeeper 记录路径为 `/private/var/annibale/fingerprint/gk_ios_501.bin`，但 enroll 尚未成功，落盘与重启保留未验收 | 写入文件后重启仍在 |
| S2 | APFS clonefile / 回滚 | 已移植 K90 v0.3.9 | clone 后再写不影响源文件 |
| S3 | 持久启动（B 槽） | 已做：v7-touch2 写入 `boot_b`，真机菜单可进 iOS（见 `docs/progress/2026-12-30-persistent-dualboot-v7-and-peripheral-status.md`） | 断电重启可进 iOS |
| S4 | 开机菜单与安全模式 | 🟡 Mi8 风格菜单已做（Android / iOS / 高级、Restart / Shut Down）；安全模式未做 | 菜单可选 Android / iOS / 安全模式 |
| S5 | NVRAM 持久化 | 分区已建 | 写入后重启可读 |
| S6 | `xnu26/patches/42` EL0 计时器同步 | 未覆盖 | clean rebuild 后时钟正常 |

## 3. 外设（按 K90 路线分批，当前主线；见 `docs/plan/2026-12-28-k90-route-peripheral-plan.md`）

| 编号 | 事项 | 依赖 |
|---|---|---|
| P1 | 触摸多点与手势 | NT38771 驱动参数、`backboardd` 手势链 |
| P2 | 亮度 / 原彩 / 手电 | 面板 DBV 表、`CoreBrightness` 契约 |
| P3 | 音频（扬声器 / 麦克风） | ADSP 固件、AU 接口、mixer 拓扑 |
| P4 | USB 原生设备模式 | DWC3 地址、`usbmux` 链路 |
| P5 | Wi-Fi（WCN7750） | PCIe/MHI 参数、固件、出厂地址 |
| P6 | 蓝牙 | HCI 传输、固件 |
| P7 | 基带 | MHI/IPA/QMI 真值 |
| P8 | 相机 / 视频编解码 | sensor、Iris 固件 |
| P9 | 传感器（IMU / ALS / 接近） | SSC 订阅、HID 上报 |
| P10 | 屏下指纹（Goodix 光学 FOD） | 已推进到 KeyMint Gatekeeper enroll（v17 返回 `-30`，v18 诊断待测）；待修 SFS 错误码映射、录入/模板/验证/局部 HBM，见 [progress/2026-12-31](../progress/2026-12-31-touchid-v8-v18-status.md) |

## 4. 工程

| 编号 | 事项 | 说明 |
|---|---|---|
| E1 | 内核独立仓库 + 子模块 | 见[路线图 §4](../plan/2026-12-28-roadmap.md#4-仓库形态演进) |
| E2 | 用户态独立仓库 | 同上 |
| E3 | 硬件真值表 | 每个驱动一行：K90 参考 → onyx DT/sysfs → 状态 |
| E4 | 日志自动判据 | 已实现 `tools/check_capture.py`，对 diag17/18/19/20 自动给出 FAIL/FAIL/PASS/PASS |
| E5 | `patches/kernel/` 与 `onyx-port` 自动比对 | 防止补丁序列漂移 |

## 5. 已关闭

- GPU RSC 基址野地址（`0x16520000` → `0x17a20000`）：`patches/legacy-uefi/phase2-gpu-rsc-base.patch`
- GMU 固件别名与 speed bin：`phase2-gpu-firmware-alias.patch`
- 签名 `ContextService.xpc` panic：三个 boot-arg，见[签名绕过记录](../progress/2026-12-21-signature-bypass.md)
- APFS synthetic 目录 `EEXIST`：内核提交 `825ba15`
- per-client GPU IOVA slot：`diag14`
- LRZ base 寄存器：`diag15`
- A8XX 描述符布局：`diag16`
- 16 KB 页对齐与 `DRAW-SKIP` 移除：`diag17`（上机结论见 `diag19/diag20`）
- 825 四项寄存器真值上电读回：`diag18`
- Metal 纹理分配 / IoKitError / BootUI dismiss：`diag19`、`diag20` 连续两轮通过