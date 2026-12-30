# onyx 指纹栈只读取证：Goodix 光学 FOD + QTEE KeyMint（2026-12-30）

适用：`onyx`（Redmi Turbo 4 Pro / POCO F7，SM8735），2026-12-30 在 Android A 槽只读取证。未修改 Android、未写入任何分区。原始取证包（DTS/DTBO、固件、libgf_hal、logcat、sysfs 快照）仅保存在本地 `ios-onyx-build/fp-forensics/`，未上传仓库。

## 1. 结论

onyx 是 **Goodix 光学屏下指纹（FOD）**，不是 K90 的 QFS4008 超声方案。K90 的超声驱动、`fingerpr_ann` 节点和 `bkdm1` 采集流程不能直接照搬；能复用的是 K90 的 **QTEE / KeyMint / Gatekeeper / 持久化架构**。

## 2. 硬件与设备树真值

数据来源：Android 运行态 `/sys/firmware/devicetree/base` 反编译 `live.dts` 与 `dtbo_a` 的 `entry0.dts`。

| 项目 | onyx 实测值 |
|---|---|
| 指纹节点 | `soc/xiaomi_fingerprint`，`compatible="xiaomi,xiaomi-fp"` |
| 复位 GPIO | GPIO130（`fingerprint_reset_high/low`） |
| 中断 GPIO | GPIO131，`xiaomi,gpio_irq=<&tlmm 0x83 0>` |
| 供电 | `fp_3v3_vreg-supply=<&L16B>`，`qcom,init-voltage=0x325aa0`（3.3 V） |
| netlink 事件 | `netlink-event=<0x19>`（25） |
| TLMM | `pinctrl@f000000`（GPIO130→0x0F082000，GPIO131→0x0F083000；需按 onyx 寄存器模板复核） |
| 触摸 | Novatek `novatek@0`，SPI，GPIO78（`0x4e`）；`st_fts@49` 为 disabled，不可用 |
| FOD 属性 | `persist.vendor.sys.fp.vendor=goodix_fod`、`ro.hardware.fp.fod=true`、`ro.hardware.fp.fod.location=low` |
| FOD 位置/尺寸 | `535,2413`，`210×210`（1220×2712 逻辑分辨率）；低光阈值 `411`、lux `3` |

## 3. 软件栈

### 3.1 HAL 与节点

- 服务：`/odm/bin/hw/mfp-daemon`（AIDL：`android.hardware.biometrics.fingerprint.IFingerprint/default`、`vendor.qti.hardware.fingerprint.IQfpExtendedFingerprint/default`）。
- 当前 HAL：`/odm/lib64/hw/fingerprint.goodix_fod.so` + `/odm/lib64/libgf_hal.so`；备用 `fingerprint.jiiov.so` 未选中。
- 依赖：`libQSEEComAPI.so`、`libminkdescriptor.so`、`vendor.xiaomi.hardware.fx.tunnel-V1-ndk.so`、`vendor.xiaomi.hw.touchfeature-V1-ndk.so`。
- 节点：`/dev/xiaomi-fp`（483,0，0666）、`/dev/mifp_id`（483,1）、`/dev/input/event2`。`libgf_hal.so` 内含 `/dev/xiaomi-fp` 与 `GF_IOC_INIT / ENABLE_POWER / ENABLE_IRQ / DISABLE_IRQ / DISABLE_POWER / REMOVE / EXIT` ioctl 字符串。
- `mfp-daemon` 读写：`/sys/class/touch/touch_dev/fod_press_status`、`fod_low_attn`、`resolution_factor`、`/sys/bus/platform/devices/soc:xiaomi_fingerprint/fingerdown`、`/sys/class/xiaomi_fp/xiaomi-fp/device/intr2`、`/dev/mi_display/disp_feature`。

### 3.2 TA 与固件

- `/vendor/firmware_mnt/image` 中实测存在：`fpapp.mdt/.b00..b08`（约 65 KB）、`gfonyx.*`（约 11 MB）、`mfido.*`（约 650 KB）、`jvony.*`、`otrpapp.*`。
- 指纹 TA 为 `fpapp` + `gfonyx` 固件，经 QTEE/QSEECom 访问；`libgf_hal.so` 含 `QSEECom_start_app / send_cmd / send_modified_cmd / shutdown_app`。
- 本机**没有** `/dev/qseecom`，QTEE 走 `qtee-15` / `anon_inode:qtee-15|25` 与 `/dev/dma_heap/qcom,qseecom`。

### 3.3 Android 真实认证链路（只读 logcat）

1. 触摸驱动上报 `SYS_NODE_EVENT_FINGER_DOWN`，mfp-daemon 收到 Finger Event；
2. `setLocalHBM 2`；HAL `MIUI cmd=1,param=1`；
3. 触摸坐标经 `MIUI cmd=2,param=x`、`cmd=3,param=y` 下发；
4. 等 `MIUI cmd=10,param=1` 后打印 `HBM and Green spot ready`；
5. 采集/识别成功例：`valid_area=100`、`key_point_num=260`、`match_score=96`、按下到成功约 110 ms；
6. 抬手：`cmd=1,param=0`、`cmd=10,param=0`、`HBM or Green spot vanished`、`setLocalHBM 0`。

## 4. KeyMint / Gatekeeper 与 K90 的差异

- 运行服务：`/vendor/bin/hw/android.hardware.security.keymint-service-qti`，依赖 `libqtikeymint.so`、`libQSEEComAPI.so`、`libspukeymint.so` 等。
- TA 本体在 `keymaster_a` 分区（524,288 B，ELF64 ARM64）；`tz_a` 中未见同名 KeyMint 字符串。TA 字符串包含：
  - `GET_AUTH_TOKEN_KEY`、`GET_HMAC_SHARING_PARAMS`、`COMPUTE_SHARING_HMAC`、`computeHmacHandlerCommon`
  - `gatekeeper`、`gk_get_user_data_uid`、`gk_delete_storage_data_uid`、`gk_storage_init`
  - `keymaster64`、`KM4` 兼容路径、`/persist/data/ecc_attest_key`、`/persist/data/rsa_attest_key`
- onyx 是 **QTI KeyMint 3（`android_keymaster` TA）+ Keymaster 4 兼容**，并非 K90 的 legacy `keymaster64` 独立分区服务；但 K90 `annibale_fp_km.inc` 用到的鉴权命令族在 onyx TA 中仍存在，需要按 KeyMint 3 的请求封装与 CBOR 结构逐项核对。

## 5. K90 对照

| 模块 | K90（SM8750，QFS4008 超声） | onyx（SM8735，Goodix 光学） | 适配结论 |
|---|---|---|---|
| 硬件节点 | `fingerpr_ann`；GPIO164/85；QUPv3 SPI | `xiaomi_fingerprint` + `/dev/xiaomi-fp` ioctl；GPIO130/131；L16B 3.3 V | 不能直接用 K90 超声代码，需写 Xiaomi Goodix FOD 平台驱动 |
| TA | `fpapp` | `fpapp` + `gfonyx` + `mfido` | 同用 QTEE 兼容加载器，命令协议不同 |
| KeyMint/Gatekeeper | legacy `keymaster64` + Keymaster 4 | KeyMint 3 `android_keymaster` + KM4 兼容 | 传输/门控架构可复用，命令号与 CBOR 需重核 |
| 指纹 HAL | `bkdm1` / `fptool` / SpringBoard FOD | `mfp-daemon` + `libgf_hal.so` + `fingerprint.goodix_fod.so` | 只复用 iOS 侧 HUD/持久化思路，协议层重写 |
| FOD 高亮 | 超声无需局部 HBM | 必须 local HBM + Green spot + 触摸坐标（cmd 1/2/3/10） | 需在 iOS 侧经 `disp_feature`/显示驱动发局部 HBM 并与触摸联动 |

## 6. 取证产物（本地，未上传）

`fp-forensics/live.dts`、`dtbo_dtbs/entry0.dts`、`firmware/{fpapp,gfonyx,mfido,jvony,otrpapp}.*`、`keymaster_a.img`、`tz_a.img`、`libgf_hal.so`、`fingerprint.goodix_fod.so`、`mfp-daemon`、`libqtikeymint.so`、`libspukeymint.so`、`logcat-fp.txt`、`sysfs/`、`filelist.txt`。