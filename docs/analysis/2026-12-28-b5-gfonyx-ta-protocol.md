# B5 阶段 2 深挖：GFONYX QTEE TA 协议取证（2026-12-28）

> **离线二进制取证，未上机、未实现 TA 桥**。本文把此前"缺 `GF_CMD_*` 数值与模板格式"的空白收敛为可落地的命令表与包结构，同时明确 iOS 侧仍缺的能力。

## 1. 证据来源与取证方法

| 文件 | 位置 | 取证手段 |
|---|---|---|
| `libgf_hal.so` (362 KB, ELF64 AArch64) | `evidence/Turbo4Pro/fingerprint/libgf_hal.so`（真机 `/odm/lib64/libgf_hal.so` 副本） | `nm -D`、`strings -t x`、`objdump -d`、Python ELF 节区/`.data` 指针表解析 |
| `gfonyx.{mdt,b00..b08}` | `evidence/Turbo4Pro/live-20261228/b5-fp/gfonyx-ta/` | `strings` / QTEE 能力字符串 |
| `gfonyx-b01-strings.txt` (416 KB) | 同上目录 | 关键字符串交叉索引 |
| 上游 K90 源码 | `evidence/Turbo4Pro/k90-upstream-fp/` | ABI 对照（QFS4008/`fingerpr_ann`/`QFP_CMD_*` 不适用） |

关键突破：`libgf_hal.so` 的 `.data` 区 `0x58030..0x58330` 是**按枚举顺序排列的 16 字节命令描述表** `{const char *name; uint32_t zero; uint32_t cmd_id; uint32_t zero}`，同时给出命令名与**精确命令号**。`.rodata` 中的 `GF_CMD_*` 字符串是日志字面量，不能直接推枚举值；必须以此 `.data` 表为准。

## 2. TA 加载参数（`goodix::CaEntry::startTap`，`0x2c064`）

| 项 | 取证值 | 反汇编依据 |
|---|---|---|
| TA 名称 | `gfonyx`（`initCustomizedParams` `0x30944..0x30968` 以 `0x66676f6e` + `0x7879` 拼出 `"gfonyx\0"` 写入 `QseeParams+0x00`） | `0x30948..0x30968`；真机 `/vendor/firmware_mnt/image/gfonyx.mdt` 佐证 |
| 加载 API | `QSEECom_start_app(struct QSEECom_handle **handle, const char *path, const char *fname, uint32_t sb_size)` | `0x2c0b8..0x2c0cc`（for 循环遍历候选 TA，`w3=0x1000`）、`0x2c1c0..0x2c248` |
| shared buffer 大小 | `0x1000` (4096 B) | `mov w3, #0x1000` at `0x2c0c4` / `0x2c1f8` |
| 路径候选 `TA_PATH_LIST` | `.data@0x58000` 5 项：`/odm/vendor/firmware`、`/vendor/firmware_mnt/image`、`/vendor/firmware`、`/system/etc/firmware`、`/firmware/image` | 指针 0x19317/0x1aeb4/0x1b647/0x18e59/0x1cbc0；`[QseeParams+0x108]=5` |
| 第二 TA | `keymaster64` + `fetchHmacKeyFromKeyMaster()`：`[GF_HAL][CaEntry] start keymaster ta failed`、`fetch hmac key from keymaster failed, response status:0x%x` | `.rodata` 0x18aec/0x18e59/0x1ba7c/0x1c874/0x1e008；`0x2c1c0` helper |
| TA 关闭 | `QSEECom_shutdown_app(&handle)` | `0x2c4b0` |

## 3. GF_TARGET / GF_CMD 完整编号表（`.data@0x58030..0x58320`）

命令号按 target **独立编号**（非全局唯一）；下表是 `.data` 枚举值。**注意**：实际线上请求并非直接发送枚举的 `target` 与 `cmd_id`，而是按 §4 纠错后的两段式 `{cmd_class(0x3e8/9/a/b/f4), id0 = 枚举值 - 1}` 写入 Ion 缓冲命令头；`GF_TARGET_*` 枚举值用于按组归类与 `sendCommand` 条件判断。

### 3.1 `GF_TARGET_*`（`.data@0x58260..0x58320`）

| 值 | 名称 | 值 | 名称 |
|---|---|---|---|
| 0x01 | `GF_TARGET_BIO` | 0x08 | `GF_TARGET_TRACE` |
| 0x02 | `GF_TARGET_ALGO` | 0x09 | `GF_TARGET_FRR_FAR_TEST` |
| 0x03 | `GF_TARGET_SENSOR` | 0x0a | `GF_TARGET_EXT_TOOLS` |
| 0x04 | `GF_TARGET_PRODUCT_TEST` | 0x0b | `GF_TARGET_DEBUG_TOOLS` |
| 0x05 | `GF_TARGET_DUMP` | 0x0d | `GF_TARGET_REPLAY_TEST` |
| 0x06 | `GF_TARGET_INJECTION` | 0x30 | `GF_TARGET_MAX` |
| 0x07 | `GF_TARGET_AUTO_TEST` | | |

### 3.2 `GF_CMD_*` 按 target 分组（均为实测值）

| target | cmd_id | 名称 |
|---|---|---|
| SENSOR(3) | 0x01 | `GF_CMD_SENSOR_PRE_DETECT` |
| SENSOR(3) | 0x02 | `GF_CMD_SENSOR_DETECT_SENSOR` |
| SENSOR(3) | 0x03 | `GF_CMD_SENSOR_INIT` |
| SENSOR(3) | 0x04 | `GF_CMD_SENSOR_CAPTURE_IMG` |
| SENSOR(3) | 0x05 | `GF_CMD_SENSOR_DATA` |
| SENSOR(3) | 0x08 | `GF_CMD_SENSOR_GET_IRQ_TYPE` |
| SENSOR(3) | 0x09 | `GF_CMD_SNESOR_SLEEP`（原拼写） |
| SENSOR(3) | 0x0a | `GF_CMD_SNESOR_WAKEUP`（原拼写） |
| SENSOR(3) | 0x0b | `GF_CMD_SENSOR_MAX` |
| SENSOR(3) | 0x0c | `GF_SZ_CMD_RESET` |
| SENSOR(3) | 0x0d | `GF_SZ_CMD_SET_EXPO` |
| SENSOR(3) | 0x00 | `GF_SZ_CMD_SENSOR_MAX` |
| BIO(1) | 0x01 | `GF_CMD_AUTH_SETACTIVITY_GROUP` |
| BIO(1) | 0x02 | `GF_CMD_AUTH_AUTHENTICATE` |
| BIO(1) | 0x03 | `GF_CMD_AUTH_PRE_ENROLL` |
| BIO(1) | 0x04 | `GF_CMD_AUTH_ENROLL` |
| BIO(1) | 0x05 | `GF_CMD_AUTH_POST_ENROLL` |
| BIO(1) | 0x06 | `GF_CMD_AUTH_GET_ID` |
| BIO(1) | 0x07 | `GF_CMD_AUTH_REMOVE` |
| BIO(1) | 0x08 | `GF_CMD_AUTH_ENUMERATE` |
| BIO(1) | 0x09 | `GF_CMD_AUTH_CANCEL` |
| BIO(1) | 0x0a | `GF_CMD_AUTH_SAVE_TEMPLATES` |
| BIO(1) | 0x0c | `GF_CMD_AUTH_SET_HMAC_KEY` |
| BIO(1) | 0x0d | `GF_CMD_AUTH_POST_AUTHENTICATE` |
| BIO(1) | 0x64 | `GF_CMD_AUTH_INIT_FINISHED` |
| BIO(1) | 0x00 | `GF_CMD_AUTH_MAX` |
| ALGO(2) | 0x01 | `GF_CMD_ALGO_INIT` |
| ALGO(2) | 0x02 | `GF_CMD_ALGO_ENROLL` |
| ALGO(2) | 0x03 | `GF_CMD_ALGO_AUTHENTICATE` |
| ALGO(2) | 0x04 | `GF_CMD_ALGO_POST_AUTHENTICATE` |
| ALGO(2) | 0x15 | `GF_CMD_ALGO_KPI` |
| ALGO(2) | 0x16 | `GF_CMD_ALGO_MAX` |
| ALGO(2) | 0x17 | `GF_SZ_CMD_FORCE_STUDY` |
| ALGO(2) | 0x19 | `GF_SZ_CMD_SET_ENVIRONMENT_LEVEL` |
| ALGO(2) | 0x00 | `GF_SZ_CMD_ALGO_MAX` |

> 另：`.data@0x584f0..0x59a90` 是 232 项 `GF_ERROR_*` 名称/数值表（`err_table@0x584e8`，由 `gf_strerror` 使用），可用于把 TA 返回码翻译为可读错误。

## 4. TA 请求/响应包结构（`goodix::CaEntry::sendCommand`，`0x2c668`）

`HalContext::invokeCommand(void *cmd_buf, uint32_t len)` (`0x2e97c`) 加锁后调用 `CaEntry::sendCommand(cmd_buf, len)` (`0x2c558`)。**2026-12-28 补采纠错**：`memcpy` 的目标是 `IonMemory::allocate()` 返回的 carveout 缓冲（`0x2c720..0x2c724`：`memcpy([x19], x20=cmd_buf, x22=len)`），**不是 `sb_buf`**；`sb_buf` 仅承载 64 B 元数据与 Ion FD 描述，TA 通过 `ifd_data` 映射 Ion FD 读取完整 `cmd_buf`。命令头是两段式 `{cmd_class @+0x04, id0 @+0x08}`，其中 `cmd_class ∈ {0x3e8=BIO/AUTH, 0x3e9=ALGO, 0x3ea=SENSOR, 0x3eb=PRODUCT_TEST, 0x3f4=DUMP}`、`id0 = .data 枚举值 - 1`。详见 `2026-12-28-b5-gf-auth-payload-template.md`。核心流程：

1. 从 `QSEECom_handle` 取 `sb_buf`（`x21 = [handle]`），清零 `sb_buf+0x00..0x1f`。
2. `IonMemory::allocate()` + `getCarveoutIonHandle(&ion_fd, &ion_size)` 获取图像/命令缓冲（carveout heap），构造 16 B `ifd_data = {ion_size, 0, ion_fd, 0x20}`。
3. `memcpy([x19], cmd_buf, len)`：完整命令负载进入 Ion 缓冲；`cmd_buf+0x04` 为 `cmd_class`、`+0x08` 为 `id0`。`sendCommand` 入口检查 `[cmd_buf+0x04] == 0x3e8` 且 `[cmd_buf+0x08] <= 0xe` 且 `(1u << id0) & 0x4006`（即 `id0 ∈ {1,2,14}`）决定是否按需启动第二 TA `keymaster64`。
4. 在 `sb_buf` 填写 64 字节请求元数据：

| 偏移 | 长度 | 值/语义 | 依据 |
|---|---|---|---|
| `+0x00` | 8 | 清零（`0x2c6d8`），不承载 `cmd_buf`；命令负载在 Ion 缓冲 | `0x2c6d4..0x2c6d8`、`0x2c724` |
| `+0x08` | 4 | `cmd_len`（原始 len） | `0x2c730` `stp w25, w8, [x21, #8]` |
| `+0x0c` | 4 | `seq`（`[CaEntry+8]` 自增序列号） | `0x2c6c8` / `0x2c730` |
| `+0x10` | 8 | `getLocaltimeInSeconds() * 1000`（ms 时间戳） | `0x2c734` / `0x2c744` / `0x2c75c` |
| `+0x18` | 4 | 0（保留/清错误） | `0x2c72c` |
| `+0x1c` | 4 | **TA 返回 gf_error**（读回判错） | `0x2c814` `ldr w21, [x21, #0x1c]` |
| `+0x28` | 4 | `getCarveoutIonHandle` 第二输出 | `0x2c750` |

5. `QSEECom_send_modified_cmd(handle, sb_buf, 0x40, sb_buf, 0x40, ifd_data)` (`0x2c764`)，其中 `ifd_data`（`x5 = sp+8`）为 16 字节 Ion FD 描述：`{uint32_t ion_size, uint32_t 0, uint32_t ion_fd, uint32_t 0x20}`（`0x2c6fc..0x2c71c`）。
6. 成功后从 Ion 映射虚拟地址 `[BUFFER_INFO]` `memcpy` 回调用方 `cmd_buf`；`invokeCommand` 读 `cmd_buf+0xc` 作为响应状态（`0x2ea10`），非零时转 `gf_strerror`。

另在 `startTap+0x15c` (`0x2c1c0`) 的 TA 启动握手直接用 `QSEECom_send_cmd(handle, buf8, 8, resp, 256)`，`buf8 = 0x00000002_00000205`（低 32 位 `0x205`、高 32 位 `0x02` = `GF_TARGET_ALGO`），对应 `keymaster64` HMAC key 握手路径；触发条件、路径与 `.mdt` 签名链详见 `2026-12-28-b5-gfonyx-keystore-signing.md`。

## 5. TA 内部依赖（`gfonyx.b01` 字符串取证）

- **SPI / GPIO**：`qsee_spi_open`、`qsee_spi_write`、`qsee_spi_full_duplex`、`qsee_spi_close`、`qsee_tlmm_gpio_id_out`、`qsee_tlmm_select_gpio_id_mode`（`[gf_spi]` 日志）；对应 `gf_sensor_customized` 打印 `cmd=%d, chip_id=0x%04x, right chip_id=0x%04x`。
- **安全存储**：`qsee_stor_add_partition` / `qsee_stor_open_partition` / `qsee_stor_read_sectors` / `qsee_stor_write_sectors`（`[GF_RPMB]`）；`qsee_cipher_*`、`qsee_rsa_*`、`qsee_get_random_bytes`（`[gf_security]`）。
- **算法与模组**：`/home/puyan/work/xiaomi_O10U/fingerprint2/ta/optics/lincoln/algo/entry/gf_sz_algo.c`、`GF_CHIP_SZ_G3T/G3U/G3X`、`gf_pay_biometric`、`gf_bio_set_auth_result`、`gf_product_test_cmd_entry`。

即：TA 并非只做"算法比对"，而是**直接在 QTEE 安全世界驱动传感器 SPI + GPIO + RPMB 模板存储**。

## 6. iOS 侧现状与阶段 2 缺口

`xnu/files/bsd/dev/annibale/annibale_qtee.c`（766 行）已具备：QTEE SMC64、ShmBridge 分配/注册（`qtee_shm_alloc`）、`qtee_invoke(obj, op, ...)`、`qtee_client_env_open(uid, &obj)`、RPMB/FS/TIME listener、内嵌 `qwes` CPFM TA、`annibale_ufs_part_read()` 读分区。当前 `annibale_fp_onyx.c` 仅用 K90 ABI 与 NVT AOI 触控钩子，TA 相关 ioctl 返回 `EOPNOTSUPP` + `TA_BRIDGE_PENDING`。

仍缺的 5 项（按实施顺序，缺一不可；`keymaster64` 握手与 `.mdt` 签名链见 `2026-12-28-b5-gfonyx-keystore-signing.md`）：
1. **TA 加载/认证**：从 `/vendor/firmware_mnt/image/gfonyx.{mdt,b00..b08}` 拼装 ELF/MBN 并经 QTEE 加载为安全 TA（`QSEECom_start_app` 等价），且必须通过小米三级 ECDSA P-256 证书链验签；当前 `IAppLoader_loadEmbedded`（UID 3）仅支持内嵌 `qwes`，不能替代 UID 122 compat apploader 路径，详见 `2026-12-28-b5-ios-uid122-apploader-chain.md`。
2. **QUP SE4/XPU/时钟门控（更正旧「QSEE SPI listener」说法）**：`tz.mbn` 已内含安全世界 `qsee_spi_*`/`qsee_tlmm_*` 驱动（TA→QTEE SVC，非 HLOS listener），缺的是 iOS 侧 QUP SE4/XPU 安全归属与 `FP_IOC_ENABLE_SPI_CLK` 等价时钟门控；详见 `2026-12-28-b5-qtee-apploader-spi-truth.md`。
3. **Ion/carveout FD 描述与共享缓冲**：`QSEECom_send_modified_cmd` 的 16 字节 `{size, 0, fd, 0x20}` 传递与 0x1000 sb_buf 映射；DTS 侧 QSECom 保留内存 20 MB / TA 200 MB（4 MB 对齐）已取得。
4. **模板与认证协议**：`GF_CMD_AUTH_*` / `GF_CMD_ALGO_*` 请求负载、`{cmd_class, id0}` 两段命令头、Ion 缓冲分工及模板容器/存储体系已由 `2026-12-28-b5-gf-auth-payload-template.md` 取得；仍缺安全世界生成的模板内部加密字节布局与 `keymaster64` HMAC key 获取路径。
5. **iOS 生物解锁集成**：`MiniAppleKeyStoreArmBioUnlock` / `MiniAppleCredentialManagerGrantBiometry` 等符号在本 onyx 内核树尚不存在，需单独移植，不能假设可用。

## 7. 结论与边界

- **已获得**：TA 名、路径候选、`GF_TARGET_*`/`GF_CMD_*` 精确编号、共享内存包头、`QSEECom_send_modified_cmd` 调用约定、TA 内部依赖清单、`keymaster64` 握手包与小米三级 ECDSA P-256 签名链（见续篇）。
- **仍未获得**：安全世界生成的模板内部加密字节布局、iOS 侧 UID 122 外部签名 TA 加载与 DMA heap/SMCInvoke 客户端（Android 侧调用约定已由 `...-ios-uid122-apploader-chain.md` 还原）、QUP SE4/XPU 归属与时钟门控（见 `...-qtee-apploader-spi-truth.md`）。
- 因此 **ENROLL / MATCH / LIST / DELETE / TOKEN_TEST 维持 `EOPNOTSUPP` + `TA_BRIDGE_PENDING`**，不把"命令号已知"等同于"认证可用"。
