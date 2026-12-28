# B5 续篇二：QTEE 外部 TA 加载链与安全世界 SPI 真值（2026-12-28）

> 全部结论来自只读补采与反汇编，未修改内核、未上机 iOS。GPU 继续冻结。
> 本文件纠正前两份 B5 文档中「缺 QSEE SPI/TLMM listener」的概念性误述，并给出可复算的加载链常量。

## 1. 关键结论与纠错

1. **`qsee_spi_*` / `qsee_tlmm_*` 不是 HLOS listener**。
   `tz.mbn` 自身内含完整的 SPI/GPI DMA/QUP 时钟与 TLMM GPIO 安全世界驱动
   （`spi_open`/`spi_gpi_init`/`spi_freq: qup-%u, se-%u`/`qsee_spi_full_duplex`/`qsee_tlmm_gpio_id_out`），
   由 Goodix `gfonyx` TA 在安全世界经 SVC 调用。`qtee_listeners[3]`（RPMB 0x2000 / FS 0x0a / TIME 0x0b）
   是 HLOS→QTEE 的回调表，二者不是同一层。**此前「仍缺 QSEE SPI/TLMM listener」表述不准确**，
   真实缺口是：外部签名 TA 的加载路径、QUP SE4/UFS XPU 安全归属与 `FP_IOC_ENABLE_SPI_CLK` 时钟门控。
2. **Android 17 已无 `/dev/qseecom`**；QSEECom 走 `/dev/smcinvoke` + `/dev/dma_heap/qcom,qseecom{, -ta}`。
   `QSEECom_start_app` 与 `QSEECom_start_app_V2` 均通过 **compat apploader UID = 122 (0x7a)** 加载
   `.mdt + .b00..b08` 拆分 ELF，与 K90 内核 `annibale_qtee.c` 的 `QTEE_UID_APPLOADER=3`
   + `QTEE_APPLOADER_OP_EMBED=2`（仅内嵌 `qwes`）不是同一条路径。
3. **B5 状态不变**：`GF_CMD_AUTH_*` 负载与模板格式、iOS 侧外部 TA 加载与 DMA heap 客户端、
   keymaster64 HMAC key 获取路径、MiniAKS/MiniACM 钩子仍缺；ENROLL/MATCH 维持 `EOPNOTSUPP` + `TA_BRIDGE_PENDING`。

## 2. 本轮只读补采证据

均落在 `/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/live-20261228/b5-fp/`：

| 文件 | 来源 | 用途 |
|---|---|---|
| `qtee-firmware-image.txt` | `adb shell ls -la /vendor/firmware_mnt/image` | 全量 TA 列表与 5 个 UUID TA |
| `qtee-devnodes.txt` | `/dev/qseecom` / `/dev/dma_heap` / `/dev/xiaomi-fp` | 确认无 `/dev/qseecom`，有 `qcom,qseecom(-ta)` |
| `qtee-props.txt` | `getprop` | Goodix FOD/UID 与 QTEE 服务状态 |
| `qtee-dmesg-full.txt` | `adb shell dmesg` | `smcinvoke_kernel`、`FP_IOC_*_SPI_CLK`、`spi4.0` |
| `qtee-rc.txt` | `/vendor/etc/init/qseecomd.rc` 等 | `vendor.qseecomd` / `qseecom-service` |
| `qtee-libs/` | `adb pull` | `libQSEEComAPI.so`、`libminkdescriptor.so`、`libdmabufheap.so`、`libqcbor.so`、`qseecomd` 等 |
| 下载目录固件（原位只读） | `onyx_images_OS4.0.4.0.XOLCNXM_17.0/images/{tz,keymint,storsec}.mbn` | 安全世界 SPI/TLMM 与 keymaster64 真值 |

## 3. `tz.mbn` 安全世界能力取证

`tz.mbn` = 4,220,972 B ELF64（ET_EXEC / EM_AARCH64，`e_entry=0x14693000`，40 个 PT_LOAD，无节区表）。
字符串与虚拟地址（由文件偏移经 PT_LOAD 映射）：

- `qsee_ese_service_open` @ 文件 `0x3134b6` → VA `0xd84ad4b6`（PH24，RX）
- `qsee_spi_open` @ 文件 `0x312c64` → VA `0xd84acc64`（PH24，RX）
- `spi_open : invalid execution level, instance %d` @ 文件 `0x191e9c` → VA `0x1539ee9c`（PH8，RX）

同段内完整能力与错误串证实 SPI 驱动运行在安全世界、直接使用 QUP SE + GPI DMA：

```text
qsee_spi_open / qsee_spi_read / qsee_spi_write / qsee_spi_full_duplex / qsee_spi_close
qsee_tlmm_get_gpio_id / qsee_tlmm_gpio_id_out / qsee_tlmm_gpio_id_in
qsee_tlmm_config_gpio_id / qsee_tlmm_select_gpio_id_mode / qsee_tlmm_release_gpio_id
qsee_ese_service_*（含 oem_get_spi_id / oem_get_spi_bits_per_word / oem_get_chip_select_id）
spi_gpi_init / spi_gpi_queue_transfer / spi_gpi_issue_cmd / spi_clean_chan
spi_freq: qup-%u, se-%u, req-%u, freq-%u, dfs_idx-%u, div-%u
spi_open : clock enable failed / GPI init failed / interrupt registration failed
SPI VMIDMT ERR Client Sec / SPI XPU Sec / /storage/rpmb
```

`keymint.mbn`（440 KB，ELF64 ET_DYN / EM_AARCH64，9 phdrs）内同时出现 `keymaster64` 与字符串
`B=true;U=true;n=keymaster64;o=64;p=8:c47728cf3e4481,61,6e,82:6224,b4,10a:90240004c1,157:db104e,32b;s=96,47e`
及大量 `rpmb`/`fbe_seed`/`attestation_key` 逻辑，印证 `keymaster64` 为独立 QTEE TA，与 `gfonyx` 的 HMAC key 握手相关。

## 4. Android 17 QSEECom 外部 TA 加载链（反汇编真值）

### 4.1 `libminkdescriptor.so`（85,512 B）

导出 `TZCom_getRootEnvObject` / `TZCom_getClientEnvObject` / `TZCom_getClientEnvObjectWithCreds` /
`TZCom_getFdObject` / `TimedRetryForwarder_new` / `MinkCBContext::*`。关键字符串：
`/dev/smcinvoke`、`SmcInvoke_TZCom`、`SmcInvoke_MinkDescriptor`、`invoke_over_ioctl`、
`Error::ioctl call to INVOKE failed`、`IClientEnv_register ret=%d`。

- `TZCom_getRootEnvObject@0x894c`：`MinkDescriptor_getRootEnv(w0=4, w1=0x1000, &root_obj)`。
- `TZCom_getClientEnvObject@0x8968`：CBOR 编码 `getuid()` + `system_clock::now()` 凭据
  （`QCBOREncode_OpenMap_3` / `AddInt64_3`），再以 root env `op=2, arginfo=0x1100`
  与 `op=1, arginfo=0x1001` 注册 client env；`TZCom_getClientEnvObjectWithCreds@0x8d34` 同构。
- `/dev/smcinvoke` ioctl 替代旧 `/dev/qseecom` 字符设备。

### 4.2 `libQSEEComAPI.so`（85,152 B）

`DT_NEEDED`：`libdmabufheap.so`、`liblog.so`、`libutils.so`、`libqcbor.so`、`libminkdescriptor.so`、`libc++.so`、`libc.so`、`libm.so`、`libdl.so`。
日志字符串基址 `0x3000`；TAG `QSEECOMPAT` @ `0x36e1`；
`%s : Failed to get the object for compat apploader` @ `0x3935`；
`Error %d getting obj for UID = %d` @ `0x31a6`；
`qcom,qseecom` @ `0x3a53`、`qcom,qseecom-ta` @ `0x3a65`；
`DMA_BUF_IOCTL_SYNC_END` / `qseecom dma-heap alloc failed`。

`QSEECom_start_app@0xf350` → `0x9ce0`；`QSEECom_start_app_V2@0xf360` → `0xb904`。两者共用 `0xace8`：

```text
0x9df4 / 0xb9f8 : mov w0, #0x7a        // compat apploader UID = 122
0xace8          : TZCom_getClientEnvObject(&client_env, UID)
0xad54..0xad64  : TimedRetryForwarder_new(w0=0x000668a0, w1=5, client_env, ...)
0x9ea0..0x9ea8  : op=2, arginfo=0x1011, blr x25   // IAppLoader_load_app（拆分 ELF）
0xadf0..0xadf4  : op=0, arginfo=0x1001             // IClientEnv_register（4 B UID 凭据）
```

`0x9dac (w0=3)` / `0x9dc0 (w4=0x205)` 是 `__android_log_print` 的 priority 与源码行号 517，
不是 QTEE UID/命令号；与上一轮对 `keymaster64` 握手 `{0x205, 0x2}` 的纠错结论一致。

`read_splitbin_tobuf` 读 `/vendor/firmware_mnt/image/<app>.{mdt,b00..b08}`，按 phdr table 拼装；
`sb_size=0x1000` 由 `libgf_hal.so` 的 `CaEntry::startTap@0x2c064` 给出。`QSEECom_send_modified_cmd`
使用 `/dev/dma_heap/qcom,qseecom` 缓冲及 `TZCom_getFdObject` 传递 ifd_data `{ion_size,0,fd,0x20}`。

### 4.3 与 `annibale_qtee.c` 的能力对照

| 项 | Android 17 onyx 真值 | 本内核树 `annibale_qtee.c`（K90 继承） |
|---|---|---|
| 传输 | `/dev/smcinvoke` ioctl + `SMCInvoke` | 直接 `QTEE_SMC_INVOKE 0x72000602` / `0x72000600` |
| 共享内存 | `/dev/dma_heap/qcom,qseecom`、`qcom,qseecom-ta` | `QTEE_SMC_SHM_ENABLE 0x42000c1c` / `CREATE 0x42000c1e` |
| AppLoader | UID **122** compat apploader，op=2 / arginfo=0x1011 外部签名 TA | UID 3，op 2 仅 `IAppLoader_loadEmbedded` 内嵌 `qwes` |
| HLOS listener | RPMB/FS/TIME 等 | `qtee_listeners[3]` = RPMB 0x2000 / FS 0x0a / TIME 0x0b |
| 安全 SPI | TA→QTEE SVC（`tz.mbn` 内驱动） | 无对应需求；缺的是 QUP SE4/XPU/时钟门控 |

## 5. 真机运行时与 DTS 真值

Sysprops（`/vendor` 只读 `getprop`）：

```text
persist.vendor.sys.fp.vendor      = goodix_fod
persist.vendor.sys.fp.module      = ofilm
persist.vendor.sys.fp.uid         = 55515334-32352E0-89985188-F5000
persist.vendor.sys.fp.info        = 0x000200330c010001
persist.vendor.sys.fp.expolevel   = 0x88
persist.vendor.sys.fp.fod.location.X_Y      = 535,2413
persist.vendor.sys.fp.fod.size.width_height = 210,210
persist.vendor.sys.fp.fod.touch.ctl.version  = 2.0
ro.boot.secureboot = 1 / ro.secure = 1 / ro.boot.keymaster = 1
init.svc.qseecom-service=running / vendor.qseecomd=running / mfp-daemon=running
```

`dmesg` 关键行：

```text
smcinvoke_kernel: do_invoke: root object invocation with 2 arguments (1100) and op 5.
smcinvoke_kernel: do_invoke: qtee-47 object invocation with 2 arguments (1001) and op 0.
smcinvoke_kernel: do_invoke: qtee-48 object invocation with 1 arguments (0001) and op 0.
xiaomi-fp fp_ioctl: FP_IOC_ENABLE_SPI_CLK ====== / FP_IOC_DISABLE_SPI_CLK ======
PowerDet:active wake lock: spi4.0
```

其中 `1100` / `1001` 与上节 `arginfo=0x1100` / `0x1001` 完全吻合，构成 Android 侧与内核日志的交叉印证。
`qtee-47/48` 是运行时动态对象 ID，不可硬编码为 QTEE UID。

DTS（`live-merged.dts`）：

- `qupv3_se4_spi: spi@a90000`（行 20513）：`qcom,spi-geni`、`reg=<0xa90000 0x4000>`、
  IRQ `0x165` level4、`spi-max-frequency=<0x2faf080>`（50 MHz）、`qcom,rt`、
  `dmas` tx/rx、`pinctrl-0=<0x5e0 0x5e1 0x5e2>`；其下 `novatek@0` 为 NVT 触摸（19.2 MHz）。
- `xiaomi_fingerprint`（行 34661）：`compatible="xiaomi,xiaomi-fp"`、
  `xiaomi,gpio_irq=<0x37 0x83 0x00>`（GPIO131）、`xiaomi,vendor_names="O10U_n2_113_311"`、
  `fp_3v3_vreg-supply=<0x330>`、`netlink-event=<0x19>`、3 组 pinctrl（reset_high/reset_low/irq_default），
  **无 SPI phandle**：指纹 SPI 由安全世界 TA 直接驱动，`FP_IOC_*_SPI_CLK` 负责门控。

## 6. 缺口重定义（替代旧「QSEE SPI listener」说法）

仍缺且按实施顺序：

1. **QTEE 外部签名 TA 加载**：iOS 侧实现 UID 122 compat apploader 等价路径，加载厂商原签
   `gfonyx.{mdt,b00..b08}` 与 `keymaster64`，不得自签/替换 TA。
2. **DMA heap / SMCInvoke 客户端**：`/dev/dma_heap/qcom,qseecom(-ta)` 与 ifd_data `{size,0,fd,0x20}` 等价机制。
3. **QUP SE4/XPU/时钟门控**：安全世界访问 `spi@a90000` 所需的 VMIDMT/XPU 归属与 `FP_IOC_ENABLE_SPI_CLK` 等价时序；
   GPIO130 RESET / GPIO131 IRQ 已在 `annibale_fp_onyx.c` 落地。
4. **模板内部加密布局与 HMAC key 路径**：`GF_CMD_AUTH_*` 请求负载、`{cmd_class,id0}` 命令头、Ion 缓冲分工与 `gf_finger_list` 容器/RPMB 存储体系已由 `2026-12-28-b5-gf-auth-payload-template.md` 取得；`gf_dynamic_persist.so`/`gf_extra_feature.so` 为加密资源，安全世界生成的模板内部字节布局与 `keymaster64` HMAC key 获取仍未闭环。UID 122 完整调用约定见 `2026-12-28-b5-ios-uid122-apploader-chain.md`。
5. **iOS 生物解锁集成**：MiniAKS/MiniACM 钩子在本内核树不存在，不能假设可用。

因此 **ENROLL/MATCH/LIST/DELETE/TOKEN_TEST 继续 `EOPNOTSUPP` + `TA_BRIDGE_PENDING`**。

## 7. 复算验收

- `tz.mbn`：实测 4,220,972 B；`e_entry=0x14693000`，40 phdrs；字符串 VA 映射复算无误。
- `libQSEEComAPI.so`：UID `0x7a` 出现在 `0x9df4`、`0xb9f8`（均经 `0xace8`）与 `0xd170`；
  `arginfo` `0x1100`、`0x1001`、`0x1011` 与 dmesg `1100`/`1001` 一致。
- `libminkdescriptor.so`：`0x894c`/`0x8968`/`0x8d34` 与 `libQSEEComAPI.so` 的 PLT 调用目标一致。
- 真机 `getprop` FOD 坐标 `[535,2413]` / `[210,210]` 与已标定 AOI 中心 `(646.5,2513)` 处于同一屏域，
  属于不同标定来源（Android 属性为矩形窗口，iOS 侧 AOI 为椭圆命中），未互相覆盖。
