# B5 阶段 2 续：keymaster64 握手、gfonyx.mdt 签名链与 QSECom 内存真值（2026-12-28）

> **离线反汇编 / ELF / DTB 取证，未实现 TA 桥、未上机**。本文补齐
> `docs/analysis/2026-12-28-b5-gfonyx-ta-protocol.md` 遗留的第二 TA 握手、TA 镜像签名校验
> 边界，并纠正前文对 `0x205` 请求包高半字的一处误读。

## 1. 证据来源

| 证据 | 位置 | 手段 |
|---|---|---|
| `libgf_hal.so` (370,832 B) | `evidence/Turbo4Pro/fingerprint/libgf_hal.so` | `objdump -d` 反汇编 `0x2c1c0`、`0x2c558`、`0x2e97c`、`0x30944`；ELF 节区虚拟地址映射读 `.rodata` |
| `gfonyx.mdt` (4,752 B)、`gfonyx.b00` (568 B) | `evidence/Turbo4Pro/live-20261228/b5-fp/gfonyx-ta/` | ELF64 program header 解析、0x238 起哈希/签名区逐字节解码、X.509 DER 识别 |
| `live-merged.dts` | `evidence/Turbo4Pro/dtb/live-merged.dts` | QSECom reserved-memory / dma-heap / `xiaomi_fingerprint` 行级核对 |
| `annibale_qtee.c` | `xnu/files/bsd/dev/annibale/annibale_qtee.c` (766 行) | 现有 QTEE SMCInvoke / apploader / listener 能力核对 |

## 2. 第二 TA `keymaster64` 的精确启动与握手

`goodix::CaEntry::startTap` (`0x2c064`) 分配 0x330 B 对象，`[CaEntry+0x20]` 为 `QseeParams`，
调用 `initCustomizedParams(QseeParams*)` (`0x30944..0x309b4`) 填入：

| `QseeParams` 偏移 | 真值 | 反汇编锚点 |
|---|---|---|
| `+0x00` | `"gfonyx\0"`（8 B，`w9=0x66676f6e` + `strh 0x7879`） | `0x30948..0x30968` |
| `+0x100` | `TA_PATH_LIST` 指针（5 项，见前文档 §2） | `0x3094c..0x30980` |
| `+0x108` | `5`（候选路径数） | `0x309a0` |
| `+0x10c` | `"keymaster64\0"`（来自 `.rodata@0x1ba7c`） | `0x3094c..0x30974` |
| `+0x20c` | `"/vendor/firmware_mnt/image\0"`（来自 `.rodata@0x1aeb4`） | `0x30978..0x309a8` |

`CaEntry::startTap+0x15c` (`0x2c1c0..0x2c2fc`) 用上述两者启动第二 TA：

```c
QSEECom_start_app(&handle, "/vendor/firmware_mnt/image", "keymaster64", 0x1000);
uint64_t req[1] = { 0x00000002_00000205ULL };   /* [sp+0] = 0x205, [sp+4] = 0x2 */
uint8_t  resp[0x100];
QSEECom_send_cmd(handle, req, 8, resp, sizeof(resp));
```

反汇编锚点：`0x2c1f8 mov w3,#0x1000`、`0x2c214 add x1,x23,#0x22c`（路径）、
`0x2c218 add x2,x23,#0x12c`（`keymaster64`）、`0x2c248 bl QSEECom_start_app`；
`0x2c280 mov x8,#0x205` + `0x2c28c movk x8,#0x2,lsl #32`、`0x2c29c str x8,[sp]`、
`0x2c294 w2=8`、`0x2c298 w4=0x100`、`0x2c2a0 bl QSEECom_send_cmd`，并检查
`w0 | [sp+0x2c] == 0` 判成功；失败返回 `gf_strerror(0x3f4=1012)`。

> **纠错**：前文档 §4 末段把该 8 B 包写成 `0x0000000a_00000205` 并把高半字当作
> `GF_TARGET_EXT_TOOLS(0x0a)`，属误读。`0x0000000a_000003e8` 出现在 `0x2c200..0x2c240`
> 写入 `[sp+0x14]` 的两个 u32 字段 `{1000, 10}`，与 `QSEECom_send_cmd` 的 8 B 请求无关；
> 实际请求高半字为 `0x00000002`（`GF_TARGET_ALGO`），低半字 `0x205` 为 keymaster64 握手命令。

`CaEntry::sendCommand` 入口 (`0x2c558..0x2c5e4`) 的按需触发条件：

```c
if (cmd_buf[4] == 0x3e8 && cmd_buf[8] <= 0xe &&
    ((1u << cmd_buf[8]) & 0x4006u) != 0 && !key_ta_started)
        start_keymaster64_ta();        /* 0x2c1c0 */
```

即 `target=0x3e8`（扩展 SZ 命令空间）且命令位命中 `{1, 2, 14}`（掩码 `0x4006`）时，
才确保 `keymaster64` 已加载握手；随后才进入 0x1000 sb_buf + Ion carveout 的
`QSEECom_send_modified_cmd` 主路径。`HalContext::invokeCommand` (`0x2e97c`) 在
sendCommand 返回后将 `cmd_buf+0xc` 作为 gf_error 经 `MsgBus::sendMessage(26, ...)` 上报。

## 3. `gfonyx.mdt` ELF 与签名证书链（结构性加载边界）

`gfonyx.mdt` 是 4,752 B 的 ELF64 `ET_DYN(3)` / `EM_AARCH64(183)`，9 个 program header
（0x40 起，每项 56 B）。关键元数据：

- `PH1` `PT_LOAD(1)` flags=0x5，va=0x0，filesz/memsz=`0x5cddd0`，对应 `gfonyx.b01`（6,086,096 B）
  中的首段；`PH4` `PT_LOAD(1)` flags=0x6，va=0x5d0000，filesz=`0x557cdc`；
  `PH6` va=0xb28000，filesz=`0x340ea`；`PH5` `PT_DYNAMIC` va=0xb28000，filesz=0x150。
- **0x238 起为 QSEE 哈希/签名头**：头部含 `7` 项计数与 `0x18`/`0x68`/`0xd20` 等段尺寸字段；
  0x268 出现 `0x3612b627`、0x274 出现 `0x1aa0` 等哈希/长度常量。
- **0x350 起为 256 B 签名块**（`56 56 15 00` 之后 0x100 B RSA/ECDSA 签名数据），
  随后是 **3 张 DER X.509 证书链**，全部使用 **ECDSA P-256**
  （OID `2a 86 48 ce 3d 02 01` / `2b 81 04 00 22`）：
  1. `0x570` `30 82 02 54`（596 B，至 `0x7c8`）：`Generated Xiaomi Attestation CA` / `Xiaomi third-level cert`，
     `SecToolsV21`，有效期 `241022022602Z`–`491016022602Z`，签发者 `Generated Xiaomi Root CA1`。
  2. `0x7c8` `30 82 02 ad`（685 B，至 `0xa79`）：`Generated Xiaomi Root CA`，`CDMA Technologies` / `SecToolsV21`，
     有效期 `210727070953Z`–`410722070953Z`，签发 `Generated Xiaomi Attestation CA1`。
  3. `0xa79` `30 82 02 d0`（720 B，至 `0xd4d`）：同 Root CA 自签证书（`CA:TRUE`）。
- 0xd4d 起至 0x1290 全为 `0xff` 填充；`gfonyx.mdt` SHA-256
  `5b1f5933219cdadf93bb3b3aec6db87ae9712048d306b926468ef2411992e2bf`，
  `gfonyx.b00` SHA-256 `49c04caaa4ac1ded17b84a4d4cfee6eb671449101c005adca5aaa6ea7ba1c575`
  （见 `ta-uuid-sha256.txt`）。

**结论**：`gfonyx` 是受小米三级 ECDSA P-256 证书链签名的厂商 QTEE TA。iOS 侧要跑真认证，
只能原样加载厂商签名的 `.mdt + .b00..b08` 并通过 QTEE 验签，不能自行重签/替换 TA。

## 4. DTS 中 QSECom 与指纹节点真值

| 节点 / 字段 | 真值 | 行号 |
|---|---|---|
| `qseecom_mem: qseecom_region` | `shared-dma-pool`，size `<0x00 0x1400000>` = **20 MB**，alignment `0x400000` | 428–434 |
| `qseecom_ta_mem: qseecom_ta_region` | `shared-dma-pool`，size `<0x00 0xc800000>` = **200 MB**，alignment `0x400000` | 437–443 |
| `qcom,qseecom` dma-heap | `"qcom,qseecom"`，`dma-heap-type=<2>`，`memory-region=<0x34>` | 1068–1072 |
| `qcom,qseecom_ta` dma-heap | `"qcom,qseecom-ta"`，`dma-heap-type=<2>`，`memory-region=<0x35>` | 1074–1078 |
| `qcom_tzlog: tz-log@14680720` | `compatible = "qcom,tz-log"` | 8742–8744 |
| `xiaomi_fingerprint` | `compatible="xiaomi,xiaomi-fp"`，`xiaomi,gpio_irq=<0x37 0x83 0x00>`（GPIO131），`fp_3v3_vreg-supply=<0x330>`，`netlink-event=<0x19>`，`xiaomi,vendor_names="O10U_n2_113_311"`，`pinctrl-names="reset_high","reset_low","irq_default"` | 34661–34673 |
| `fingerprint_reset_high/low` | `gpio130`，`drive-strength=<2>`，`bias-disable`，`output-high` / `output-low` | 6861–6891 |
| `fingerprint_irq_default` | `gpio131`，`drive-strength=<2>`，`bias-pull-down` | 6893–6903 |

GPIO130 RESET / GPIO131 IRQ 与此前 `annibale_fp_onyx.c` 实现一致；`qseecom_region` /
`qseecom_ta_region` 与 `qcom,qseecom` dma-heap 说明 TA 加载与共享缓冲依赖 4 MB 对齐的
连续保留内存。

## 5. 内核 QTEE 现有能力对照（为何仍不能加载 `gfonyx`）

`annibale_qtee.c` 已实证具备：
- `QTEE_SMC_SHM_ENABLE=0x42000c1c`、`QTEE_SMC_SHM_CREATE=0x42000c1e`、`QTEE_SMC_INVOKE=0x72000602`、
  `QTEE_SMC_CB_RSP=0x72000601`、`QTEE_SMC_QSEOS_DEREG_LID=0x72000202`；
- `qtee_client_env_open(uid)`，当前使用 UID `3` (`APPLOADER`)、`87` (`REG_LISTENER`)、`119` (`CPFM`)；
- `QTEE_APPLOADER_OP_EMBED=2` 仅调用 `IAppLoader_loadEmbedded("qwes")`（内嵌 CPFM TA）；
- 已注册 QSEE listener 仅 `0x2000` RPMB、`0x0a` FS、`0x0b` TIME。

对照结论：
1. `IAppLoader_loadEmbedded` 是**内嵌 TA 加载**（UID 3），不是 `QSEECom_start_app` 所需的外部签名
   `.mdt+.b0x` 加载；Android 17 真机链已由 `2026-12-28-b5-qtee-apploader-spi-truth.md` 还原为
   `/dev/smcinvoke` + compat apploader UID 122 + op 2 / arginfo 0x1011 + `/dev/dma_heap/qcom,qseecom(-ta)`，
   iOS 内核尚无一整套等效实现。
2. `qsee_spi_*` / `qsee_tlmm_gpio_id_out` 由 `tz.mbn` 在安全世界内实现（TA→QTEE SVC），
   **不是 HLOS listener**；此前「缺 QSEE SPI/TLMM listener ID」属层级误判，
   真实缺口是 QUP SE4/XPU 安全归属与 `FP_IOC_ENABLE_SPI_CLK` 时钟门控。
3. `keymaster64` 握手命令 `0x205` 属于厂商 TA 内部协议；即使拿到 HMAC key，若上述 1–2 缺失，
   仍无法驱动 `gfonyx` 采集与模板 RPMB 存储。

## 6. 边界与后续

- **新增已获得**：`keymaster64` 名称/路径/握手包与触发条件、`gfonyx.mdt` ELF 段与小米三级
  ECDSA P-256 签名链、DTS QSECom 保留内存与指纹 pinctrl/netlink 真值。
- **仍未获得**：iOS 侧 `/dev/smcinvoke` + compat apploader UID 122 外部签名 TA 加载与验签实现、
  QUP SE4/XPU 归属与时钟门控、`GF_CMD_AUTH_*` 请求负载与模板二进制格式、iOS MiniAKS/MiniACM 生物解锁钩子
  （Android 17 侧加载链与安全世界 SPI 真值见 `2026-12-28-b5-qtee-apploader-spi-truth.md`）。
  另核验同目录 `gf_dynamic_persist.so`（1,249,554 B，`de 10 13 00`）与 `gf_extra_feature.so`
  （2,134,075 B，`07 90 20 00`）：`file` 均为 `data`、非 ELF，无动态符号、无明文
  `GF_CMD_AUTH_*`/`template`/`QSEECom` 字符串（可打印字节仅约 38%，呈加密/打包载荷特征），
  因此不能直接用于还原认证负载或模板结构。
- **状态不变**：B5 ENROLL / MATCH / LIST / DELETE / TOKEN_TEST 继续返回
  `EOPNOTSUPP` + `TA_BRIDGE_PENDING`，绝不把「命令号与握手包已知」当作认证可用。
