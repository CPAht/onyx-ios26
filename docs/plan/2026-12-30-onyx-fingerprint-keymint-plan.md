# onyx Goodix 光学指纹 + KeyMint onyx 适配计划（2026-12-30）

适用：`onyx`（Redmi Turbo 4 Pro / POCO F7，SM8735），目标是在 B 槽 HackiOS 上实现 Goodix 光学屏下指纹与 KeyMint/Gatekeeper 鉴权。本文写于 2026-12-30，是原始计划与验收门；取证依据见[指纹栈只读取证](../analysis/2026-12-30-onyx-goodix-fod-forensics.md)。

> **2026-12-31 状态更新**：本计划中的 P0/P1 已有实际代码与真机进展，不再“全部未开始”。QTEE 兼容层、`/dev/xiaomi-fp`/`/dev/onyx-fp`、Goodix HAL 命令、KeyMint HMAC sharing、Gatekeeper pre/post enroll 框架已落地；设置页已显示「触控 ID 与密码」「添加指纹…」，v17 真机已进入 KeyMint Gatekeeper enroll handler `0x5758` 但返回 `-30`，录入仍未成功。详见[Touch ID v8–v18 进展](../progress/2026-12-31-touchid-v8-v18-status.md)与[Gatekeeper enroll 路径分析](../analysis/2026-12-31-onyx-keymint-gatekeeper-enroll-path.md)。下文“全部未上机验证”等表述为 2026-12-30 原始计划口径。

## 1. 总路线

以 K90 v0.3.13 的 `annibale_qtee.c`、`annibale_fp.c`、`annibale_fp_km.inc` 为架构参考，按 onyx 的 Goodix 光学硬件和 KeyMint 3 TA 重写协议层。不要直接套用 K90 的 QFS4008 超声、`fingerpr_ann` 或 `bkdm1` 采集代码。

## 2. P0：QTEE 基础层

- 在 onyx `drivers/board/` 增加 QTEE 支持，复用 K90 `annibale_qtee.c` 的调用框架：
  - ShmBridge：`QTEE_SMC_SHM_ENABLE (0x42000c1c)` / `0x42000c1e`；
  - SMCInvoke：`0x72000602`；
  - `QTEE_UID_APPLOADER = 3` 与 legacy compat loader UID `122`；
  - SCM waitq / completion 处理。
- onyx Android 侧确认真实路径是 QTEE（`qtee-15` / `qtee-25`），没有 `/dev/qseecom`；先做最小 SMC 探测，确认 SM8735 上 ShmBridge 与 SMCInvoke 的返回码、共享内存注册是否可用。
- 加载对象：
  - `fpapp`：split MBN（`.mdt/.b00..`）；
  - KeyMint TA：`keymaster_a.img`（ELF64）；
  - 先不引入 K90 的 `annibale_ufshc` 依赖，FS/RPMB listener 先做最小桩，保留接口语义。

**验收**：QTEE `clientEnv` 打开成功；`fpapp`/`android_keymaster` 能加载并返回有效 TA 应答；日志可打印 SMC 返回码与共享内存注册结果。

## 3. P0：`/dev/xiaomi-fp` 等价驱动与 FOD 高亮节点

- TLMM GPIO130 复位、GPIO131 中断、L16B 3.3 V 上电时序；
- 实现 `/dev/xiaomi-fp` 的 `GF_IOC_*` 等价 ioctl：
  `GF_IOC_INIT`、`GF_IOC_ENABLE_POWER`、`GF_IOC_ENABLE_IRQ`、`GF_IOC_DISABLE_IRQ`、`GF_IOC_DISABLE_POWER`、`GF_IOC_REMOVE`、`GF_IOC_EXIT`；
- 提供 `mfp-daemon`/HAL 所需的节点或内核等价物：
  `fod_press_status`、`fod_low_attn`、`resolution_factor`、`fingerdown`、`intr2`，以及 `/dev/mi_display/disp_feature` 的局部 HBM 接口；
- 触摸坐标通道：对接现有 Novatek 触摸事件（GPIO78、SPI），把按下坐标交给 FOD 状态机。

**验收**：手指按下能触发 GPIO131 中断；上电/复位时序可复现；HBM 能按 cmd 1/2/3/10 的点亮/熄灭顺序同步。

## 4. P1：Goodix HAL 协议与裸数据链路

- 从 `libgf_hal.so` / `mfp-daemon` / `fpapp` 提取 QSEECom 命令与参数格式（`GF_CMD_SENSOR_INIT / DETECT / CAPTURE_IMG`、`GF_CMD_ALGO_AUTHENTICATE` 等），在 iOS 侧实现最小 `fptool`/HAL 等价物；
- 按 Android 实测顺序打通：
  触摸 `FINGER_DOWN` → `setLocalHBM 2` → 坐标 cmd 2/3 → 等 cmd 10 `HBM and Green spot ready` → `CAPTURE_IMG` → `ALGO_AUTHENTICATE` → 抬手 cmd 1/10 清 HBM；
- 先验证裸数据能返回 `match_score` 与成功/失败结果，再做 SpringBoard 锁屏与 BKDM1 集成。

**验收**：日志出现与 Android 同级的 `HBM and Green spot ready`、采集与匹配结果；单次认证耗时目标为 Android 同量级（约 110 ms），不以「TA 已加载」代替认证验收。

## 5. P1：KeyMint 3 + Gatekeeper

- 在 QTEE 上打开 `android_keymaster`（`keymaster_a.img`），验证：
  - `GET_AUTH_TOKEN_KEY`
  - `GET_HMAC_SHARING_PARAMS`
  - `COMPUTE_SHARING_HMAC`
  - Gatekeeper `gk_enroll` / `gk_verify` / `gk_storage_init`
- 按 onyx KeyMint 3 的 CBOR 请求封装逐项对齐，不能直接复制 K90 的 legacy `keymaster64` 封包；鉴权命令号需从 TA 字符串与 Android 侧调用链交叉核对；
- 持久化：明确 `/private/var` 或专用分区的存储介质后再做密钥/解锁凭据落盘，避免只在 ramfs 上「重启即丢」。

**验收**：KeyMint TA 可响应鉴权命令；Gatekeeper  enrolled/verify 链路可重复；重启后凭据可读。

## 6. P2：iOS 集成

- 对接 `BKDM1`/SpringBoard HUD/锁屏解锁与 FOD 高亮，保留 K90 的用户态契约思路但按 onyx 重写；
- 验收：锁屏手指按下→局部 HBM→匹配→解锁；失败/抬手能正确熄灭 HBM；与 Android 相同的低光与坐标参数。

## 7. 风险与边界

- onyx 与 K90 的指纹传感器原理不同，任何超声专用逻辑（BGE/TEAV、`fingerpr_ann`）都不适用；
- KeyMint TA 在 `keymaster_a.img`，不是独立 `keymaster64` 服务，CBOR/命令族必须以本机 TA 为准；
- 本计划原始版本所有阶段均未开始写码；2026-12-31 的执行进展见下节，每阶段完成离线编译后再按真机手册做单变量验证。

## 8. 执行进展对照（2026-12-31）

| 计划阶段 | 当前状态 | 证据 / 说明 |
| --- | --- | --- |
| P0 QTEE 基础层 | 🟡 已落地并跑通到 TA 调用链 | `onyx_qtee.c`、`onyx_qtee_compat.inc`、`onyx_qtee_fs.inc`、`onyx_qtee_persist.inc`；root `/fw-fp/gfonyx.*` 与 `keymaster64.*`；v10–v13 真机 HUD 显示 `fw=1 km=1`、`hm=0` |
| P0 `/dev/xiaomi-fp` 等价驱动 | 🟡 驱动与 ABI 已落地，HBM 仅用户态白色覆盖层 | `onyx_fp.c` + `onyx_fp_abi.h`；`/dev/xiaomi-fp`、`/dev/onyx-fp`、触摸坐标钩子、`libhakios-fod.dylib`；真实局部 HBM/采集未验收 |
| P1 Goodix HAL 协议与裸数据 | 🟡 命令通道与录入流程已实现，录入未成功 | Goodix `1000/1001/1002`、KeyMint HMAC sharing `hm=0`、pre/post enroll 框架；v17 停在 Gatekeeper enroll `-30` |
| P1 KeyMint 3 + Gatekeeper | 🟡 已进入 enroll handler `0x5758`，返回 `-30` | 命令表已校正（`0x65578` / `{u32 cmd,u32 flags,u64 handler}`）；SFS 错误码映射待 v18 实证，详见[进展](../progress/2026-12-31-touchid-v8-v18-status.md) |
| P2 iOS 集成（锁屏/HUD/解锁） | 🟡 仅设置页与 HUD 层 | 设置首页/二级页文案与「添加指纹…」已出现；录入、模板匹配、锁屏解锁未开始验收 |