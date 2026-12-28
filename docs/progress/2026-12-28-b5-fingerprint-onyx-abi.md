# B5 短焦指纹：K90 `/dev/annibale-fp` ABI 反汇编取证与 onyx 阶段 1 骨架（2026-12-28）

> 离线移植与编译验收，**未上机测试**。阶段 2（Goodix QTEE TA 认证/录入/匹配）明确未实现，见「发布边界」。

## 1. 为何先反汇编取证

本地 K90 v0.3.9 发布包与 `hackios-xnu-kernel` 源码树均**没有** `annibale_fp.c` / `annibale_fp.h`：内核指纹栈是预编译进 `payload/kernel.bin`（Mach-O 64-bit arm64，23,495,312 B）的，用户态工具为 `root/bin/fptool`（Mach-O 64-bit arm64e，67,552 B）。因此 ioctl 常量与结构字段只能从二进制取证，不可猜值。

取证方法：`otool -xV` 全段反汇编 + `nm -m` 符号表 + `__TEXT,__const` 字符串池 + `__DATA_CONST,__const` `fp_cdevsw` 指针表 + fptool 对 ioctl 返回缓冲的字段读取。

## 2. K90 ABI 取证结果

### 2.1 初始化与访问控制（`_annibale_fp_init` / `_fp_ioctl`，地址 `0xfffffff0076ca5f0` / `0xfffffff0076caf8c`）

| 项 | 取证值 | 依据 |
|---|---|---|
| boot-arg 门控 | `PE_parse_boot_argn("mesa", &val, 4)`，非零且 `annibale_platform_is_annibale()` | `0xfffffff0076ca604..0x624`；字符串池 `0xfffffff0070cfd50="mesa"` |
| 设备节点 | `cdevsw_add(-1, &fp_cdevsw)` + `devfs_make_node(..., 0600, "annibale-fp")` | `0xfffffff0076ca628..0x65c`，日志 `annibale-fp: registered %s (mode 0600, rails passive until session)` |
| `fp_cdevsw` | `d_open=_fp_open`, `d_close=_fp_close`, `d_read=d_write=enodev`, `d_ioctl=_fp_ioctl` | `__DATA_CONST,__const` `0xfffffff00723f7e8` 指针表核对 nm |
| 特权校验 | `IOCurrentTaskHasEntitlement("com.apple.private.applemesa.allow")` 或当前进程可执行路径 `/usr/libexec/biometrickitd` | `0xfffffff0076cb0d4`、`0xfffffff0076cb0f0`；字符串 `0xfffffff0070cfe95` / `0xfffffff0070cfec8` |
| 解锁重置 | `MiniAppleKeyStoreDropBioUnlock()` + `MiniAppleCredentialManagerClearAllBiometry()` | `0xfffffff0076cafec..0xff0`（`0x2000460b`） |
| K90 默认 AOI | `_fp_aoi_x0/y0/x1/y1 = 479/1817/675/1999` | `__DATA,__data` `0xfffffff007fa46b8..0xc4`；与 onyx 明显不同，必须替换 |

### 2.2 ioctl 常量表（`_fp_ioctl` 全部 `mov/movk` + `cmp x1/w9` 对照 `fptool` 调用点）

| 常量 | 方向/大小 | fptool / 内核语义 |
|---|---|---|
| `0x40604600` / `0x40604601` | OUT 0x60 | `GET_STATUS` |
| `0x40304602` | OUT 0x30 | `probe`（经 `fp_ensure_session_ready`） |
| `0x41c04603` / `0x40284603` | OUT 0x1c0 / 0x28 | `token-test` / 身份与 challenge 查询 |
| `0x41c04604` / `0xc05c4604` | OUT 0x1c0 / INOUT 0x5c | `list` / `enroll` 内部阶段 |
| `0xc05c4605` | INOUT 0x5c | `ENROLL_BEGIN`（`strlcpy` 写 name 后调用） |
| `0xc0204605` | INOUT 0x20 | 内部 enrol step |
| `0xc0204606` | INOUT 0x20 | `ENROLL_STEP` / FOD 等待 |
| `0xc0c04607` | INOUT 0xc0 | `match` / `token-test` / `enroll_step` 分支（`fp_ioctl_match`、`fp_ioctl_token_test`、`fp_ioctl_enroll_step`、`fp_ids_load_once`） |
| `0x20004608`（fptool `orr #3` → `0x2000460b`） | IN 0x00 | `cancel` / `drop-unlock` / `revoke` |
| `0xc0204609` | INOUT 0x20 | `delete`（`fp_delete_ids`） |
| `0x8004460a` | IN 0x04 | `annibale_fp_panel()` |
| `0xc004460c` | INOUT 0x04 | `WAIT_FINGER`（超时 ms；`fp_run_tap_hook` / `fp_wait_fod_state` / `msleep`） |

### 2.3 结构字段偏移（fptool printf 实参装填反汇编）

`GET_STATUS`（0x60 B）：`+0x00 version`、`+0x04 powered`、`+0x08 fw_open`、`+0x0c km_ready`、`+0x10 gk_ready`、`+0x14 panel_on`、`+0x18 identities`、`+0x1c active_op`、`+0x20 last_ta`、`+0x24 last_errno`、`+0x48 chip_id`、`+0x50 gk_sid`、`+0x58 authenticator_id`。

`PROBE`（0x30 B）：`+0x00 fpapp_chip_id`、`+0x08 authenticator_id`、`+0x10 fpapp_ok`、`+0x14 open_fw`、`+0x18 bge`、`+0x1c enc_key`、`+0x20 storage`、`+0x24 retrieve`、`+0x28 ta_fingers`、`+0x2c synced_identities`。

## 3. onyx 硬件真值

| 项 | 值 | 证据 |
|---|---|---|
| 指纹节点 | `xiaomi_fingerprint`，`compatible = "xiaomi,xiaomi-fp"`，`status = "ok"` | `evidence/Turbo4Pro/dtb/live-merged.dts:34661` |
| IRQ | `xiaomi,gpio_irq = <0x37 0x83 0x00>` → TLMM GPIO131，`fingerprint_irq_default` pull-down | DTS `34663` / `6893` |
| RESET | `fingerprint_reset_high` / `fingerprint_reset_low` on GPIO130 | DTS `6861` / `6877` |
| 供电/事件 | `fp_3v3_vreg-supply`、`netlink-event = <0x19>` (25) | DTS `34665` / `34666` |
| 模组名 | `xiaomi,vendor_names = "O10U_n2_113_311"` | DTS `34664` |
| 设备节点 | `/dev/xiaomi-fp (487,0)`、`/dev/mifp_id (487,1)`、`/dev/ir_spi (10,269)` | `evidence/Turbo4Pro/fingerprint/turbo-fp-hal.txt` |
| HAL/TA | `/odm/lib64/hw/fingerprint.goodix_fod.so` + `libgf_hal.so`（`QSEECom_start_app` / `send_cmd` / `IonMemory` carveout / `GF_CMD_*` / `gf_hal_set_hbm_cyan_status`） | `evidence/Turbo4Pro/fingerprint/*.so` 字符串 |
| 触摸 FOD | NVT-ts `nvt_set_fod_downup`、`fod_press_status`、`Touch_Fod_Enable`、`TOUCH_FINGERPRINT_AUTHSTATE` | `turbo-fp-hal.txt` dmesg |
| AOI | 1280×2772 像素（`ABS_MT_POSITION/100`），center `(646.5, 2513)`，椭圆 `((x-646.5)/100)^2+((y-2513)/118)^2<=1`，矩形 `[546,2395,747,2631]`，LHBM 圆 `(647,2513) r=130` | `aoi-calibration/aoi-result.json`（9 命中 / 1 未命中） |

## 4. 本次落地代码

- 新增 `xnu/files/bsd/dev/annibale/annibale_fp_onyx.c`（~620 行），boot-arg `mesa_onyx=1` 且 `annibale_platform_is_onyx()` 才启动；与 K90 `mesa` 隔离。
- `/dev/annibale-fp`，mode 0600，cdevsw 与 K90 一致（`eno_rdwrt` for read/write）；权限沿用 `com.apple.private.applemesa.allow` entitlement 或 `/usr/libexec/biometrickitd` 路径，调试可 `fp_onyx_allow_all=1`。
- TLMM `0x0f100000`：GPIO130 输出高（reset_high）、GPIO131 输入下拉（irq_default，含 eGPIO bit12 归属位）；AOI 椭圆命中判断；`annibale_fp_notify_touch()`、LHBM 提示、sysctl `kern.annibale.fp_log` / `fp_lock_target`、导出 `annibale_fp_*` 钩子。
- `annibale_nvt.c`：`onyx_contact` 增 `raw_x/raw_y`，`onyx_touch_report()` 在归一化到 65535 前把 1280×2772 原始触点送 `annibale_fp_notify_touch()`；抬起时仅当坐标接近 FOD 按下点（±80 px）才清除，避免多指误清。
- `annibale_input.c`：`annibale_input_init()` 调 `annibale_fp_onyx_init()`；`sys/annibale_input.h` 声明导出函数；`04-bsd%conf%files.patch` 登记编译。

## 5. 发布边界（不把能编译说成已能用）

| 能力 | 状态 |
|---|---|
| `/dev/annibale-fp` + ioctl ABI + entitlement 校验 | ✅ 已实现，真值驱动 |
| `GET_STATUS` / `PROBE` | ✅ 返回 0x60 / 0x30 取证布局；`powered` 为真实 GPIO131 读数，`panel_on` 真实；`fw_open/km_ready/gk_ready/fpapp_ok/open_fw` 如实置 0 |
| `WAIT_FINGER` / `SET_PANEL` / `REVOKE` | ✅ 基于真实 NVT 触摸 FOD AOI 命中，可离线读代码验收 |
| ENROLL / MATCH / LIST / DELETE / TOKEN_TEST / Gatekeeper / keymaster | ❌ **TA_BRIDGE_PENDING**，返回 `EOPNOTSUPP`；真机已定案 Goodix TA 名 `gfonyx`、`keymaster64` 握手包 `{0x205,0x2}`、`GF_TARGET_*`/`GF_CMD_*` 编号、`{cmd_class,id0}` 命令头与 Ion 缓冲/`sb_buf` 分工、`GF_CMD_AUTH_*` 请求负载、模板 28 B 头 + IEEE CRC32 大端写回 + `auth_token` 9 B PDU 与 RPMB 体系、小米三级 ECDSA P-256 签名链、Android 17 `/dev/smcinvoke` + UID 122 外部 TA 加载调用约定及 `tz.mbn` 安全世界 SPI（见 `...-gfonyx-ta-protocol.md`、`...-keystore-signing.md`、`...-qtee-apploader-spi-truth.md`、`...-gf-auth-payload-template.md`、`...-ios-uid122-apploader-chain.md`、`...-gf-template-binary-layout.md`）；iOS 侧 5 项缺项已有实施方案（`...-b5-ios-uid122-implementation-plan.md`）但未落代码，模板内部加密字节布局仍缺，绝不伪造成功 |

## 6. 离线编译验收

- XNU `xnu-12377.121.6` 增量编译 + 链接 `rc=0`，`annibale_fp_onyx.c` 0 error / 0 warning。
- `mach.development.bcm2837` sha256 `a0f993695164b1147c90cbf553428345d49e808f2f33e183bb090202adc17d28`。
- `nm` 确认 `_annibale_fp_onyx_init`、`_annibale_fp_notify_touch`、`_sysctl__kern_annibale_fp_log`、`_sysctl__kern_annibale_fp_lock_target` 均已链接且唯一。

## 7. 阶段 2 下一步（取证后再写）

1. ~~从真机提取 TA app name~~ → **已定案**：`/vendor/firmware_mnt/image/gfonyx.{mdt,b00..b08}`（另存 `fpapp.*`）；从 `gfonyx.b01` 明文字符串确认 TA 走 `qsee_spi_open`/`qsee_spi_full_duplex`/`qsee_tlmm_gpio_id_out` + `gf_sz_algo`。~~仍缺 `GF_CMD_*` 数值~~ → **已从 `libgf_hal.so` `.data@0x58030..0x58320` 精确还原 `GF_TARGET_*` / `GF_CMD_*`**；续篇还原 `keymaster64` 路径/握手包与 `.mdt` 小米三级 ECDSA P-256 签名链（`...-keystore-signing.md`），并由 `tz.mbn` + `libQSEEComAPI.so` + `libminkdescriptor.so` 还原 Android 17 `/dev/smcinvoke` + UID 122 + `arginfo 0x1011` 加载链，纠正「缺 QSEE SPI listener」误判（`...-qtee-apploader-spi-truth.md`）。最新补采纠正 `sendCommand` 的 `cmd_buf` 走 Ion carveout、64 B `sb_buf` 仅元数据，还原 `{cmd_class,id0}` 命令头、`GF_CMD_AUTH_*` 请求负载与模板容器/存储体系（`...-gf-auth-payload-template.md`），并补齐 iOS 侧 UID 122 外部 TA 加载调用约定与 5 项缺口对照（`...-ios-uid122-apploader-chain.md`）。仍缺模板内部加密字节布局与 iOS 侧 UID 122 / DMA heap / SMCInvoke / QUP SE4 归属实现。
2. 复用内核已有 `annibale_qtee.c`（766 行，已实现 SM8750/SM8735 QTEE ShmBridge + SMCInvoke + QSEE listeners，当前仅暴露 CPFM 客户端）扩展 Goodix TA 客户端。
3. 对接 `MiniAppleKeyStore` / `MiniAppleCredentialManager` 的 biometric unlock（注意这些符号在本 onyx 内核树中尚不存在，需要单独移植，不能假设可用）。

## 8. 2026-12-28 真机 Android 侧补采（只读）

证据目录：`/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/live-20261228/b5-fp/`。

- 设备节点 `/dev/xiaomi-fp` (485,0)、`/dev/mifp_id` (485,1)；`persist.vendor.sys.fp.vendor=goodix_fod`；
  `persist.vendor.sys.fp.fod.location.X_Y=[535,2413]`、`size.width_height=[210,210]`（Android 侧坐标，与 iOS 已标定 AOI 中心 `(646.5,2513)` / 椭圆 `a=100,b=118` 不同，驱动不混用）。
- **TA 名称定案**：`/vendor/firmware_mnt/image/gfonyx.mdt` + `gfonyx.b00..b08`
  （`gfonyx.mdt` sha256 `5b1f5933219cdadf93bb3b3aec6db87ae9712048d306b926468ef2411992e2bf`），
  同目录另有 `fpapp.*`；35 个 TA 清单与全量 sha256 见 `ta-uuid-sha256.txt`。
- `gfonyx.b01`（6,086,096 B）明文字符串 28303 行（`gfonyx-b01-strings.txt`）确认：
  `qsee_spi_open` / `qsee_spi_full_duplex` / `qsee_spi_write` / `qsee_tlmm_gpio_id_out` /
  `qsee_tlmm_select_gpio_id_mode` / `gf_sz_algo` / `gf_pay_biometric` /
  `gf_bio_set_auth_result` / `GF_ERROR_*` / `gf_product_test_cmd_entry`。
- HAL `/odm/lib64/hw/fingerprint.goodix_fod.so` + `/odm/lib64/libgf_hal.so`；
  AIDL manifest `/odm/etc/vintf/manifest/fod-aidl.xml`。
- **续篇取证（2026-12-28 晚）**：`initCustomizedParams` 与 `startTap+0x15c` 还原第二 TA
  `keymaster64` 路径 `/vendor/firmware_mnt/image` 与握手 `QSEECom_send_cmd(handle, {0x205,0x2}, 8, resp, 0x100)`；
  `gfonyx.mdt` 含 256 B 签名与小米三级 ECDSA P-256 证书链；DTS 取得 `qseecom_region` 20 MB /
  `qseecom_ta_region` 200 MB（4 MB 对齐）与 `xiaomi_fingerprint` pinctrl/netlink 真值
  （`docs/analysis/2026-12-28-b5-gfonyx-keystore-signing.md`）。
- **边界不变（已按 QTEE 层级纠错）**：`qsee_spi_*`/`qsee_tlmm_*` 是 `tz.mbn` 内安全世界驱动，
  非 HLOS listener；本内核树 `annibale_qtee.c` 目前只有 ShmBridge/SMCInvoke/QSEE listener(RPMB/FS/TIME)
  + 内嵌 `qwes` CPFM TA，`IAppLoader_loadEmbedded` 不能替代 Android 17 的 UID 122 外部签名 TA 加载。
  `GF_CMD_*` 协议编号、`keymaster64` 握手、AUTH 请求负载与模板外层 28 B 容器/CRC32/9 B auth_token PDU
  虽已取证，但 iOS 侧五项缺项仅形成实施方案（`docs/plan/2026-12-28-b5-ios-uid122-implementation-plan.md`），
  在真实完成 `gfonyx` UID 122 验签加载、DMA heap/FD 描述、SMCInvoke/CBOR、QUP SE4/XPU 归属与时钟门控、
  模板内部加密布局之前，ENROLL/MATCH 仍维持 `EOPNOTSUPP`（见 `...-qtee-apploader-spi-truth.md`、
  `...-gf-auth-payload-template.md`、`...-ios-uid122-apploader-chain.md`、`...-gf-template-binary-layout.md`）。

## 9. 上游 GitHub 源码交叉验收与 ABI 纠错（2026-12-28）

按用户许可，从上游 K90 内核子模块 `iola1999/hackios-xnu-kernel-redmi-k90-annibale`
分支 `k90-port`（commit `dbeeae4b6981e9d9509f4f28db8fd88abe47f206`）取回官方源码，
归档于 `/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/k90-upstream-fp/`：
`annibale_fp.h` (5601 B)、`annibale_fp.c` (36095 B)、`annibale_fp_hw.inc` (21176 B)、
`annibale_fp_ids.inc` (8178 B)、`annibale_fp_km.inc` (31547 B)。

**交叉验收结果**：
- 12 个 `ANNIBALE_FP_IOC_*` 编号与 §2 反汇编结果 **100% 吻合**
  （`_IOR('F',1,status)=0x40604601`、`_IOR('F',2,probe)=0x40304602`、`_IOWR('F',12,uint32_t)=0xc004460c` 等）。
  此前认为的 `0x20004608` "fptool OR #3 变体" 实为官方 `ANNIBALE_FP_IOC_CANCEL` (`_IO('F',8)`) 同值，已消除重复 case。
- **发现并纠正结构布局差异**：反汇编推定的 `struct onyx_fp_status` 把 `identities / active_op / last_ta / last_errno`
  放在 +0x18..0x24，而官方 `struct annibale_fp_status` (0x60) 在 +0x18..0x24 是
  `fod_down / fod_px / fod_py / gpio164_cfg`，随后 +0x28..0x44 才是 GPIO/identity/op/errno 字段。
  `struct annibale_fp_probe_res` (0x30) 与推定布局一致。
- **落地修复**：新增 `xnu/files/bsd/sys/annibale_fp_abi.h`，逐字保留官方 ABI 结构、enum 与 12 个 ioctl 宏
  （省略 K90 面板常量、norm helper 与 KERNEL 内部函数原型，避免与 onyx 内部原始像素触摸钩子冲突）；
  `annibale_fp_onyx.c` 改为 include 该头并使用官方 `struct annibale_fp_status` / `annibale_fp_probe_res` /
  `ANNIBALE_FP_IOC_*`，`gpio164/gpio85` 字段填入 onyx GPIO130 RESET / GPIO131 IRQ 的 TLMM CFG+IN_OUT 现场读数，
  `fod_down/fod_px/fod_py` 填入真实 AOI 触点。
- 重新增量编译 + 链接 `rc=0`，0 error / 0 warning；
  `mach.development.bcm2837` sha256 `ad6bd092b34737efc99a20d92e5871e2ab27df1aabf38f24565e01a2c9b11cf1`。

### 9.1 上游源码揭示的阶段 2 边界（关键）

`annibale_fp.c` 头部与 `annibale_qtee_compat_*` 调用证实 K90 的TA栈是：
- Qualcomm **QFS4008 超声波**指纹；
- `annibale_qtee_compat_open_split_fw("fingerpr_ann", "fingerpr_ann", ...)` + `("fpapp", "fpapp", ...)`；
- `QFP_CMD_*` 命令集（`PRE_ENROLL` / `ENROLL_BEGIN` / `VERIFY_ENROLL` / `SET_ENC_KEY` /
  `SET_STORAGE_PATH` / `GET_CONFIG_VALUE` / `SET_FD_MODE` 等）；
- 依赖 `annibale_qtee_vfs_load_apfs()` / `annibale_qtee_vfs_has_bge_bins()` 与
  `MiniAppleKeyStoreArmBioUnlock` / `MiniAppleCredentialManagerGrantBiometry`（本 onyx 树尚无这些符号/接口）。

onyx 真机（§8）则是 **Goodix 光学短焦** + `gfonyx` TA + `qsee_spi_*` + `gf_*` 命令集。
因此 **只能复用 `/dev/annibale-fp` 的 ioctl ABI 层（阶段 1 已完成），不能把上游 `annibale_fp.c`
的 `fingerpr_ann`/`QFP_CMD_*` TA 桥直接搬到 onyx**；阶段 2 必须按 `gfonyx` 重新实现
TA 加载、SPI 传输与模板/认证协议，并补齐 QTEE compat/VFS 与 MiniAKS/MiniACM 生物解锁钩子。
