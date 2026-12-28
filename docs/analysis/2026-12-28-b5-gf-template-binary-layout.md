# B5 补采：GF_CMD_AUTH 模板二进制结构（2026-12-28）

> 离线反汇编真机明文 TA 镜像 `/vendor/firmware_mnt/image/gfonyx.b01`（6,086,096 B，已归档 `evidence/Turbo4Pro/live-20261228/b5-fp/gfonyx-ta/`）+ 真机只读 `dumpsys fingerprint`。
> 本文地址均为 **`gfonyx.b01` 原始镜像的文件内偏移（基址 0）**；分析用只读 ELF 包装仅用于反汇编，不改动镜像。所有分片 `gfonyx.{mdt,b00..b08}` 现已全量只读补齐并计算 sha256。
> **边界先行**：本文解出的是安全世界持久化容器的**外层结构与校验算法**，不是 `gf_sz_algo` 生成的模板加密字节布局；未实现 TA 桥，ENROLL/MATCH 仍 `EOPNOTSUPP` + `TA_BRIDGE_PENDING`。

## 1. `gf_finger_list` 28 B 头部（精确实证）

源码路径字符串（`0x4b5dbc`）证实来自 `algo/entry/gf_finger_list.c`。核心函数 `gf_create_finger_list@0x330a4` 与 `gf_fingerlist_parse_finger_id@0x3353c` / `check_finger_buf_crc@0x336d8` 交叉验证：

```c
struct gf_finger_list_header {   /* 固定 0x1c = 28 字节 */
    uint32_t crc32;      /* +0x00: IEEE CRC32 的大端字节序写入（见 §2） */
    uint32_t header_len; /* +0x04: 典型 0x1c；若 <0x1c 则按 0x1c 处理 */
    uint32_t data_len;   /* +0x08: data[] 长度；total_len == header_len + data_len */
    uint32_t group_id;   /* +0x0c: 与调用请求的 group_id 严格比对 */
    uint32_t field_10;   /* +0x10: 读入 finger_list 对象 +0x00，并经 vtable+0xb8 作为第 4 参 */
    uint8_t  field_14[8];/* +0x14..0x1b: 8 字节，读入 finger_list 对象 +0x08 */
    uint8_t  data[];     /* +0x1c: 共 data_len 字节，CRC32 覆盖范围 */
};
```

关键反汇编依据：

| 地址 | 指令 | 语义 |
|---|---|---|
| `0x33110..0x3314c` | `tst w5,#0xff; b.ne 0x33150`（跳过校验）→ `0x47ccfc` 初值、`0x47cd10` 更新、`0x47cd54` 收尾；`ldr w4,[x29,#0x1c]; ldr w3,[x23]; cmp` | 计算 CRC32（覆盖 `buf+0x1c` 起 `buf_len-0x1c` 字节）与 `header.crc32` 比对，不等跳 `0x332d8` 报错（对应 `0x4b667e` `crc32 check failed, saved crc32=0x%08x, calc crc32=0x%08x`） |
| `0x33150..0x33178` | `ldr w8,[x23,#0x4]; mov w9,#0x1c; cmp w8,#0x1c; csel w2,w8,w9,lo; bl 0xc740`；`ldp w4,w5,[sp,#0x4]; add w8,w5,w4; cmp w8,w24` | 拷贝头（至少 28 B）；`header_len + data_len` 必须等于 `buf_len`，否则 `0x33264` 报错（`0x4b627e` `total_len:%u != header_len:%u + data_len:%u`） |
| `0x3317c..0x33184` | `ldr w3,[sp,#0xc]; cmp w3,w20` | `header.group_id == 请求 group_id`，否则 `0x332a0` 报错（`0x4b630a` `invalid group_id, saved=%u, required=%u`） |
| `0x331c8..0x331f4` | `ldp w9,w8,[sp,#0xc]`；`str w8,[x19]`、`str w9,[x21]`、`str w8,[x20]`、`str w10(#1),[x20,#0x18]`；`ldur x9,[sp,#0x14]; str w8(data_len),[x20,#0x28]; str x9,[x20,#0x8]` | 构造 finger_list 内存对象 |
| `0x33410..0x33428` | `ldr w1,[x20,#0x28]`(data_len)、`ldr w2,[x21]`(group_id)、`ldr w3,[x20]`(field_10)、`blr [vtable+0xb8]` | data[] 的指纹条目解析回调在 `gf_sz_algo` 内部完成 |
| `0x33520..0x33530` | `ldr w8,[x1,#0x28]; add w0,w8,#0x1c` | 序列化总长恒为 `data_len + 0x1c` |

`finger_list` 内存对象字段（供后续 TA 桥定位）：`+0x00=field_10`、`+0x08=field_14[8]`、`+0x18=1`、`+0x20=data 缓冲指针`、`+0x28=data_len`。当 `data_len==0` 报 `0x4b5ef6` "finger info buffer len can not be 0"；上限检查对应 `0x4b61fa` "up to the limit max_fingers_per_user=%u"。

## 2. CRC32 算法（标准 IEEE，按大端写回头部）

三函数链完整实证（表位于 `0x578538`，256 × 64-bit）：

- `0x47ccfc`：`*ctx = 0xffffffff`。
- `0x47cd10`：`crc = table[(crc ^ byte) & 0xff] ^ (crc >> 8)`；表首 4 项 `0x0, 0x77073096, 0xee0e612c, 0x990951ba`，即标准反射多项式 `0xEDB88320` 表。
- `0x47cd54`：`c = ~(*ctx)`，随后按 **MSB 优先** 写 4 字节：
  - `[x1+0] = c >> 24`、`[x1+1] = (c >> 16) & 0xff`、`[x1+2] = (c >> 8) & 0xff`、`[x1+3] = c & 0xff`。

即 `header.crc32` 字段按小端 u32 读回时等于 `bswap32(crc32_ieee(data[0..data_len)))`。覆盖范围严格为 `+0x1c` 起的 `data_len` 字节，**不含 28 B 头本身**。全镜像仅 `0x33120`（`gf_create_finger_list`）与 `0x336e0`（`check_finger_buf_crc`）两处调用此链，二者一致。

## 3. `auth_token` 二进制 PDU（9 B）

`gf_so_get_auth_token_pdu@0x33b0` 与 `gf_so_load_auth_token@0x3480` 精确对称：

```c
struct gf_auth_token_pdu {
    uint8_t tag;        /* 恒为 0xf5 */
    uint8_t token[8];   /* 8 字节安全 ID / auth token */
};                      /* 总长 9 B；len < 9 直接返回 0x3ec/0x3ee 错误 */
```

- 构造 `0x33c0..0x33d8`：`cmp w1,#9; b.lo err` → `strb #0xf5,[x0],#1` → `memcpy(x0, src, 8)`。
- 解析 `0x34a0..0x34c4`：`cmp w2,#9; b.lo err` → `ldrb w20,[x1]; cmp w20,#0xf5; b.ne 0x34fc` → `memcpy(dst, x1+1, 8)`；tag 不符报 `0x49aad7` `gf_so_load_auth_token` 失败（错误缓冲 `0x400` B）。
- 与 HAL 侧 64 B auth token（`GF_CMD_AUTH_ENROLL` / `RESET_LOCKOUT` 中 `[sp+0x1c..0x5b]`）的关系：HAL 传 64 B challenge/时间戳/HMAC 包给 TA；TA 经 `gf_validate_auth_token` 校验后，持久化的是此 **9 B PDU** 形态的 secure id（`auth_token_%d.so` / `auth_token.so`），并非 64 B 原样落盘。

## 4. 持久化对象与 RPMB 后端

- 安全对象 API：`gf_so_load_persistent_object@0x2b80`（调用 `0xefd0`，对象名如 `auth_token_%d.so`、`gf_so_*`）、`gf_so_save_persistent_object`（字符串 `0x49a900`，引用 `0x3144/0x31a0`）、`gf_so_get_persistent_object_len`、`gf_so_delete_persistent_object`、`gf_so_get_auth_token_pdu`、`gf_so_load_auth_token`。
- 对象备份：`[gf_fpcore_common][%s] save so(%s)from so_bak fail`（`0x49d290`）；`fpcore_save_auth_token@0x49d57e`、`fpcore_sync_finger_list@0x49d613`、`fpcore_check_finger_list@0x49d62b`。
- 模板保存：`gf_fpcore_save_template` 打印 `Template size = %d`（`0x49c360`，引用 `0x7b5c`），模板指针/长度来自对象 `[x5+0x88]` 与 `w19`；`g_file_len_info bmp_width=%d bmp_height=%d enroll_max_finger_num=%d`（`0x49c360` 邻近 `0x4b4298`）。
- RPMB：`gf_rpmb_open_partition` 从全局配置 `0x5d1624` 读 `partition_id`（`0xeacc`）后调用 `qsee_stor_open_partition`（SVC `0xa0`）；不存在则 `qsee_stor_add_partition`（SVC `0xb0`）；`gf_rpmb_read_sectors`/`write_sectors` 打印 `start sector %d, num sectorts %d`（`0x4a06a4`/`0x4a075f`）。`partition_id` 与扇区号均为运行时配置，TA 内无硬编码常量，不猜写。
- `gf_sync_finger_list@0x4a7bfd`、`gf_pay_sync_finger_list@0x496c7e`、`gf_bio_set_fingerprint_list` 负责 finger_list 增删同步；`gf_create_finger_list` 仅做容器校验与内存对象构建。

## 5. 真机运行时旁证

`fp-dumpsys.txt`：已录 3 枚模板（`prints=[{"id":0,"count":3,"accept":3,...}]`）、`sensorId=5`、`persist.vendor.sys.fp.vendor=goodix_fod`、`module=ofilm`；`/data/vendor/biometrics` 与普通 shell 不可读，模板实际位于安全世界 RPMB 分区，符合 §4 后端结论。

## 6. 边界（仍未获得，不伪造）

1. **模板内部加密字节布局**：`data[]` 内每条指纹记录的字段偏移、`gf_sz_algo` 的特征/加密格式、HMAC 覆盖范围，均由安全世界 `gf_sz_algo` 生成，HAL 与 TA 外层容器均不暴露明文布局；`gf_dynamic_persist.so`/`gf_extra_feature.so` 为非 ELF 高熵加密资源，离线不可还原。
2. **360 B `finger_info` 对象**：`0x333c8` 以 `0x168=360` 构造的堆对象属 TA 内部算法结构，不等同于持久化模板字节。
3. **HMAC key / RPMB 分区参数**：`keymaster64` HMAC key 需 UID 122 外部 TA 加载链打通后由 `GF_CMD_AUTH_SET_HMAC_KEY` 获取；`partition_id` 与扇区布局需真机 QTEE 侧运行态读取。

因此可**校验/解析** finger_list 外层容器与 auth_token PDU，但**不能合成或伪造模板**；`annibale_fp_onyx.c` 的 ENROLL/MATCH/LIST/DELETE/TOKEN_TEST 继续 `EOPNOTSUPP` + `TA_BRIDGE_PENDING`。

## 7. 与本轮其他文档的关系

- `docs/plan/2026-12-28-b5-ios-uid122-implementation-plan.md`：iOS 侧 UID 122 五项缺项实施方案（P1–P5 分期与上机判据）。
- `docs/analysis/2026-12-28-b5-gf-auth-payload-template.md` §4–5：HAL→TA 请求负载与模板存储体系概览（本文为其外层二进制结构的进一步实证）。
- `docs/analysis/2026-12-28-b5-ios-uid122-apploader-chain.md`：Android 17 UID 122 加载链真值。
