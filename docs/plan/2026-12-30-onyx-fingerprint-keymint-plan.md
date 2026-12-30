# onyx Goodix 光学指纹 + KeyMint onyx 适配计划（2026-12-30）

适用：`onyx`（Redmi Turbo 4 Pro / POCO F7，SM8735），目标是在 B 槽 HackiOS 上实现 Goodix 光学屏下指纹与 KeyMint/Gatekeeper 鉴权。本文是待执行计划，**当前尚未写任何适配代码，全部未上机验证**。取证依据见[指纹栈只读取证](../analysis/2026-12-30-onyx-goodix-fod-forensics.md)。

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
- 本计划所有阶段均未开始写码、未上机、未验收；每阶段完成离线编译后，再按真机手册做单变量验证。