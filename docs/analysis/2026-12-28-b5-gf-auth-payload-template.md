# B5 补采：GF_CMD_AUTH 请求负载与模板格式（2026-12-28）

> 离线反汇编 `libgf_hal.so`（真机 `/odm/lib64/libgf_hal.so`）与 `gfonyx.b01`（真机 `/vendor/firmware_mnt/image/gfonyx.b01`）+ 真机 `dumpsys fingerprint` 只读补采。**未上机、未实现 TA 桥**。本文同时纠正 `2026-12-28-b5-gfonyx-ta-protocol.md` §4 对 `sb_buf` 与命令头的关键误读。

## 1. 关键纠错：`cmd_buf` 走 Ion carveout，`sb_buf` 只有 64 B 元数据

`goodix::CaEntry::sendCommand(void*, unsigned int)` (`0x2c558` → 主段 `0x2c668`) 实测流程：

| 地址 | 指令/调用 | 实证语义 |
|---|---|---|
| `0x2c6d0` | `ldr x21, [x8]`，`x8=[QSEECom_handle]` | `x21 = sb_buf` |
| `0x2c6dc` | `ldr x0, [x24, #0x10]` | IonMemory 实例 |
| `0x2c6e0` | `IonMemory::allocate()` → `x19=BUFFER_INFO*` | 分配 carveout 图像/命令缓冲 |
| `0x2c6f8` | `getCarveoutIonHandle(&fd, &size)` | `[sp+0x4]=ion_fd`，`[sp]=ion_size` |
| `0x2c6fc..0x2c71c` | `stp w8, wzr, [sp,#8]` / `stp w9, #0x20, [sp,#0x10]` | `ifd_data = {ion_size, 0, ion_fd, 0x20}`（16 B） |
| `0x2c720..0x2c724` | `memcpy([x19], x20=cmd_buf, x22=len)` | **完整命令负载拷入 Ion 缓冲**（非 `sb_buf`） |
| `0x2c728..0x2c75c` | 写 `[x21]` | `sb_buf+0x08=len`、`+0x0c=seq`（`[CaEntry+8]` 自增）、`+0x10=time_s*1000`、`+0x18=0`、`+0x28=ion_size`、`+0x1c` 为 TA 返回 `gf_error` |
| `0x2c764` | `QSEECom_send_modified_cmd(handle, sb_buf, 0x40, sb_buf, 0x40, ifd_data)` | 请求/响应头 64 B + 16 B Ion FD 描述 |
| `0x2c810..0x2c820` | `ldr w21,[x21,#0x1c]`；`memcpy(cmd_buf, [x19], len)` | 读 TA 错误码并把 Ion 缓冲响应拷回调用方 |
| `0x2e9e4` / `0x2ea10` | `HalContext::invokeCommand` 读 `[cmd_buf+0xc]` | 响应状态 / `gf_strerror` |

因此 TA 实际通过 `ifd_data` 映射 Ion FD 读取**完整 `cmd_buf`**；`sb_buf` 仅为 64 B 请求元数据。旧文档「`sb_buf` 前 `len` 字节为 `cmd_buf`」「`+0x1c` 与 `+0x28` 同属命令负载」应以此为准更正。

## 2. 命令头两段式编码：`{cmd_class, id0}`（新证）

分析 `.text` 中全部 `stur xN, [buf, #0x4]` 构造点（50+ 处）与 `printTargetCmd@0x309c0`（`sub w8,w8,#0x3e8; cmp w8,#3; b.hs print`）后确认：

```c
/* 位于 Ion carveout 缓冲 cmd_buf 起始处 */
struct gf_cmd_header {
    uint8_t  result;      /* +0x00: HalContext::invokeCommand 入口清零 */
    uint8_t  pad[3];
    uint32_t cmd_class;   /* +0x04: 0x3e8=BIO/AUTH, 0x3e9=ALGO, 0x3ea=SENSOR,
                                    0x3eb=PRODUCT_TEST, 0x3f4=DUMP/HEARTBEAT */
    uint32_t id0;         /* +0x08: 0-based 子命令号 = .data 枚举值 - 1 */
    uint32_t status;      /* +0x0c: TA 响应 gf_error，由 invokeCommand 读回 */
    uint8_t  payload[];   /* +0x10 起 */
};
```

交叉验证（每例均为 `mov xN, #class; movk xN, #id0, lsl #32; stur xN, [buf, #0x4]`）：

| HAL 函数 | 地址 | `cmd_class` | `id0` | 对应 `.data` 枚举 | 包长 |
|---|---|---|---|---|---|
| `FingerprintCore::authenticate` | `0x41078..0x41090` | `0x3e8` | `1` | `GF_CMD_AUTH_AUTHENTICATE=2` | `0x30` (48) |
| `FingerprintCore::preEnroll` | `0x40098..0x400b4` | `0x3e8` | `2` | `GF_CMD_AUTH_PRE_ENROLL=3` | `0x28` (40) |
| `FingerprintCore::enroll` | `0x4048c..0x404a4` | `0x3e8` | `3` | `GF_CMD_AUTH_ENROLL=4` | 含 64 B auth token |
| `FingerprintCore::onAfterAuthSuccess` | `0x417e8..0x417f8` | `0x3e8` | `0xb` | `GF_CMD_AUTH_SET_HMAC_KEY=0xc` | `0x30` (48) |
| `FingerprintCore::onAuthStop` | `0x41a20..0x41a34` | `0x3e8` | `0x11` | 扩展（表外） | `0x38` (56) |
| `FingerprintCore::resetLockout` | `0x411c0..0x411d8` | `0x3e8` | `0x12` | 扩展（表外） | `0x64` (100) |
| `FingerprintCore::revokeChallenge` | `0x4028c..0x402a8` | `0x3e8` | `0xf` | 扩展（表外） | `0x28` (40) |
| `Algo::enrollImage` / `SZAlgo::enrollImage` | `0x3f444` / `0x3b07c` | `0x3e9` | `1` | `GF_CMD_ALGO_ENROLL=2` | `0x2c` / `0x40` |
| `Algo::authImage` / `SZAlgo::authImage` | `0x3f4c0` / `0x3b180` | `0x3e9` | `2` | `GF_CMD_ALGO_AUTHENTICATE=3` | `0x8c` / `0x94` |
| `SensorDetector::detectSensor` | `0x3ad18` | `0x3ea` | `1` | `GF_CMD_SENSOR_DETECT_SENSOR=2` | `0x2c` |
| `SZProductTest::*` | `0x319b0` 等 | `0x3eb` | 多值 | `GF_CMD_PRODUCT_TEST_*` | 0x1c..0x4888 |
| `SZHeartbeat::*` | `0x3c614` 等 | `0x3f4` | `2` | 心跳/DUMP 类 | `0x1c` |

`CaEntry::sendCommand` 按需拉起 `keymaster64` 的条件（`0x2c58c..0x2c5e0`）随之精确化：`cmd_class==0x3e8` 且 `id0<=0xe` 且 `(1u << id0) & 0x4006` → `id0 ∈ {1, 2, 14}`，即 `GF_CMD_AUTH_AUTHENTICATE`、`GF_CMD_AUTH_PRE_ENROLL` 与扩展命令 15 才需要 HMAC key。这同时解释了 `0x4006` 掩码的来源。

## 3. `GF_CMD_AUTH_*` 请求负载字段（实测反汇编）

### 3.1 `GF_CMD_AUTH_AUTHENTICATE`（`class=0x3e8, id0=1`，48 B）

`FingerprintCore::authenticate(uint64_t cookie, uint32_t type)` `0x41000..0x41098`：

| 偏移 | 长度 | 值 | 依据 |
|---|---|---|---|
| `+0x00..0x0b` | 12 | 0（含 `result`/保留） | `0x4103c..0x41040` 清零 |
| `+0x04` | 4 | `0x000003e8` | `0x41078` `mov x8,#0x3e8` |
| `+0x08` | 4 | `0x00000001` | `0x41084` `movk x8,#1,lsl#32` |
| `+0x0c` | 4 | 0 → TA 响应状态 | `0x41040` / `0x2ea10` |
| `+0x10..0x1b` | 12 | 0 | 清零 |
| `+0x1c` | 4 | `w20` = `authenticate` 第 3 参（auth type / 标志） | `0x4108c` `str w20,[sp,#0x1c]` |
| `+0x20` | 8 | `x21` = `authenticate` 第 2 参（64-bit cookie/操作标识） | `0x41094` `str x21,[sp,#0x20]` |
| `+0x28..0x2f` | 8 | 0 | 清零 |

### 3.2 其余 AUTH 命令负载

| 命令 | 包长 | 实证负载字段 |
|---|---|---|
| `SET_HMAC_KEY` (`id0=0xb`) | `0x30` | `+0x1c=[ctx+0x1c]`、`+0x20=d0=[ctx+0x28]`（8 B）、`+0x28=[ctx+0x30]`（`onAfterAuthSuccess@0x417d8..0x417f4`） |
| `POST_AUTHENTICATE` (`id0=0x11`) | `0x38` | `+0x1c=w10`、`+0x20=[ctx+0x30]`、`+0x24=w8`，其余 0（`onAuthStop@0x41a20..0x41a48`）；TA 返回 `0x493`/`0x494` 与取消判定相关 |
| `PRE_ENROLL` (`id0=2`) | `0x28` | 全零（`preEnroll@0x40094..0x400b0`） |
| `ENROLL` (`id0=3`) | ≥`0x60` | 与 `resetLockout` 同构拷贝 64 B auth token：`[src+0x00..0x3f]` → `[sp+0x1c..0x5b]`（`enroll@0x404ac..0x404bc`）；TA 校验 challenge/时间戳/HMAC |
| `RESET_LOCKOUT` (`id0=0x12`) | `0x64` | `+0x1c..0x5b` = 64 B lockout token 原样拷贝（`resetLockout@0x411e0..0x41200`） |
| `REVOKE_CHALLENGE` (`id0=0xf`) | `0x28` | `+0x20 = challenge`（`revokeChallenge@0x402a0`） |

### 3.3 算法图像命令结构（认证/注册的 TA 输入）

`Algo::createAuthCmd@0x3f568` 分配并清零 **140 B (`0x8c`)**；`SZAlgo::createAuthCmd@0x3b2b8` 分配 **148 B (`0x94`)**。二者均以 `class=0x3e9, id0=2` 经 `HalBase::invokeCommand` 发送，`HalContext::invokeCommand` 返回后把响应拷回调用方结构：

- `SZAlgo::getSpmtPassOrNot@0x3b28c` 读 `+0x10`；`SZAlgo::getFeatureTime@0x3b2a8` 读 `+0x14`。
- `SZAlgo::authImage@0x3b138..0x3b220` 拷贝 `0x90` B 请求/响应（`[0x00..0x1f]`, `[0x20..0x3f]`, `[0x40..0x5f]`, `[0x60..0x7f]`, `[0x80..0x8f]`），在 `+0x8e` 写 1 B 失败标志（`cmp w0,#0; cset w9, ne`），`+0x90` 写 4 B 状态；`Algo` 变体无 +0x90 尾字段。
- `Algo::createEnrollCmd@0x3f528` 为 **44 B (`0x2c`)**，`SZAlgo::createEnrollCmd@0x3b318` 为 **64 B (`0x40`)**，均发 `class=0x3e9, id0=1`。

> 注：上述为 HAL→TA 的**图像命令负载**；TA 内部对图像做特征提取/模板生成后写安全存储，HAL 不直接构造模板二进制。

## 4. 模板格式与存储体系（`gfonyx.b01` 明文取证）

`gfonyx.b01` 是 6,086,096 B 明文 AArch64 QTEE TA 镜像（前 `0x4c0` 为 76 项 16 B SVC 跳转表，`0x496770` 起为函数名/日志字符串区）。可实证的模板存储结构：

1. **指纹列表容器 `gf_finger_list`**（`0x4b5da6..0x4b66e2` 日志）：
   - `total_len:%u != header_len:%u + data_len:%u` → 头部 + 数据两段式，含总长、头长、数据长校验。
   - 含 `group_id`（`invalid group_id, saved=%u, required=%u`）、指纹数量（`the finger count (%u) of input buffer is not enough, need (%u)`）、上限 `max_fingers_per_user=%u`。
   - 尾部/头部校验为 CRC32：`crc32 check failed, saved crc32=0x%08x, calc crc32=0x%08x`。
   - 列表增删：`gf_create_finger_list`、`gf_sync_finger_list`、`gf_bio_set_fingerprint_list`、`gf_pay_sync_finger_list`、`add unpack template failed`。
2. **模板尺寸参数**：`[gf_sz_integrated_store] g_file_len_info bmp_width=%d bmp_height=%d enroll_max_finger_num=%d`（`0x4b4298`）；`gf_fpcore_save_template` 打印 `Template size =  %d`（`0x49c360`），以 `finger(%u)` 的 `so(%s)` 对象保存，并写 `so_bak` 备份（`sync data to backup object(%s)`）。
3. **按指持久化对象**：`auth_token_%d.so`（`0x49ce4b`）/ `auth_token.so`（`0x49ceec`）；对象 API `gf_so_load_persistent_object`、`gf_so_get_persistent_object_len`、`gf_so_save_persistent_object`、`gf_so_delete_persistent_object`、`gf_so_get_auth_token_pdu`、`gf_so_load_auth_token`。
4. **HMAC / 认证令牌**：`gf_get_hmac_key`、`gf_set_hmac_key`、`gf_generate_hmac_enroll`、`gf_generate_hmac_authenticate`、`gf_generate_hmac`；校验 `auth_token_key_offset is incorrect`、`hmac key invalid!`、`enroll authToken is timeout`、`invalid challenge detected`、`invalid time stamp`。
5. **RPMB 后端**：`gf_rpmb_open_partition`、`gf_rpmb_add_partition`、`gf_rpmb_read_sectors`、`gf_rpmb_write_sectors`、`gf_rpmb_close_partition`；底层 `qsee_stor_device_init/get_info`、`qsee_stor_add/open/read_sectors/write_sectors`、`partition_id 0x%x`、`start sector %d, num sectorts %d`、`client handle = %llu`。

**真机运行时旁证**（`fp-dumpsys.txt`）：`sensorId: 5, provider: FingerprintProvider`，`prints=[{"id":0,"count":3,"accept":3,"reject":0,"acquire":46,...},{"id":999,...}]`；`persist.vendor.sys.fp.uid=55515334-32352E0-89985188-F5000`、`info=0x000200330c010001`、`vendor=goodix_fod`、`module=ofilm`，说明当前已录入 3 枚模板且走安全世界存储。

**本节后续补采**：`gf_finger_list` 外层 28 B 头字段布局、IEEE CRC32 大端写回算法与 `auth_token` 9 B PDU 已从 `gfonyx.b01` 反汇编精确解出，详见 `docs/analysis/2026-12-28-b5-gf-template-binary-layout.md`；`gfonyx.{mdt,b00..b08}` 全部 10 个分片亦已只读补齐并计算 sha256。

## 5. 边界（不伪造）

- **已获得**：Ion 缓冲 vs 64 B `sb_buf` 分工、`{cmd_class, id0}` 两段命令头、AUTH 各命令 40–100 B 请求负载字段、`gf_algo_auth_image_t` 140/148 B 与 `gf_algo_enroll_image_t` 44/64 B 输入结构、`gf_finger_list` 28 B 头（crc32/header_len/data_len/group_id/field_10/field_14）与 CRC32 校验、`auth_token` 9 B PDU（tag `0xf5` + 8 B）、`auth_token_%d.so` + HMAC + RPMB 存储体系。
- **仍未获得**：安全世界 `gf_sz_algo` 生成的**模板内部加密字节布局**（`data[]` 内单条指纹记录的字段偏移、HMAC 覆盖范围），以及 `gf_dynamic_persist.so`/`gf_extra_feature.so`（非 ELF 高熵加密资源）内的算法参数。因此仍不能合成/伪造模板或绕过 `gfonyx` TA 完成 ENROLL/MATCH；`annibale_fp_onyx.c` 对应 ioctl 继续 `EOPNOTSUPP` + `TA_BRIDGE_PENDING`。
