# 2026-12-28 真机 Android 侧只读补采与方案纠错

> 设备：`8b882c23` / `onyx` / `25053RT47C` / Android 17（`CP2A.260605.016`），`adbd` root（`uid=0, context=u:r:ksu:s0`）。
> 全程**只读**（未刷机、未写 GPIO、未启动 iOS）。原始输出全部归档在
> `/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/live-20261228/`。

## 0. 本次纠错总览（三条影响路线的硬结论）

| 批次 | 此前假设 | 真机实证 | 影响 |
|---|---|---|---|
| B6 Wi-Fi | `WCN7750` PCIe + ath12k 改 PCI ID | **`/sys/bus/pci/devices/` 为空**；`wlan0` 挂在 `platform/soc/17110040.qcom,wcn7750`，driver=`icnss2`，host=`qca_cld3_wcn7750`(12.5 MB qcacld-3.0) | 不是换 ID 的问题，总线与驱动家族全不同；结构性不兼容结论加强 |
| B7 基带 | 沿用 K90 `annibale_mhi.c` / MHI | **`/sys/class/mhi` 不存在**；onyx 走 `4080000.remoteproc-mss` + `soc:modem0-qmi`/`modem2-qmi` + SMP2P/GLink/IPA | MHI 路径不适用，基带适配须改走 QMI/IPA/SMP2P |
| B5 指纹 | Goodix TA 名称/UUID 未知 | TA 镜像为 `/vendor/firmware_mnt/image/gfonyx.{mdt,b00..b08}`（另有 `fpapp.*`）；`gfonyx.b01` 明文确认 `qsee_spi_*` + `qsee_tlmm_gpio_id_out` + `gf_sz_algo` | TA 名称定案；但依赖 QSEE SPI/TLMM，`annibale_qtee.c` 目前无该 TA 加载能力 |

## 1. B6 Wi-Fi / BT（`b6-wifi-bt/`）

### 1.1 Wi-Fi 栈（决定性）
- `pci.txt`：`lspci -nn` 无输出；`/sys/bus/pci/devices/` 目录空。
- `pci-net.txt`：`wlan0` / `p2p0` / `wifi-aware0` / `phy0` 全部指向
  `/sys/devices/platform/soc/17110040.qcom,wcn7750`；`driver -> ../../../../bus/platform/drivers/icnss2`；
  IOMMU `15000000.apps-smmu`；`of_node -> firmware/devicetree/base/soc/qcom,wcn7750`；
  sysfs 含 `wpss_boot`、`wlan_en_delay`、`qdss_*`、`wcn_name`。
- `driver-boot.txt` `/proc/modules`：`qca_cld3_wcn7750` 12533760、`icnss2` 229376、
  `wlan_firmware_service` 98304、`cnss_plat_ipc_qmi_svc` 36864、`cnss_utils` 28672、
  `cnss_prealloc` 20480、`cnss_nl` 24576、`cfg80211` 1351680。
- `dmesg-wifi-bt.txt`：日志前缀 `wcn7750: [0:E:QDF]` / `[22333:I:PMO]` / `[0:I:WMA]`，
  是高通专有 **qcacld-3.0（QDF/WMA/HTC/PMO）**，不是 Linux `ath12k`。
- `wcn7750-platform.txt` 固件清单（`/vendor/firmware_mnt/image/wcn7750/`，共 21.7 MB）：
  `wpss.mdt` + `wpss.b00..b12`、`bdwlan.elf` / `bdwlan.bin` / `bdwlan.b01..b25` / `bdwlan.e01..e25`、
  `bd_o10u.elf` 等板级 ELF、`Data.msc`、`phy_ucode.elf`、`aux_ucode.elf`、`regdb.bin`、`wpss.qdb`。
- 已拉取：`WCNSS_qcom_cfg.ini`（8132 B）、`wlan_mac.bin`（18 B）。
- **结论**：K90 的 `ath12k` PCI（`0x17cb:0x1107`）与 onyx 的 `icnss2`+`qca_cld3_wcn7750`
  属于不同总线、不同厂商私有驱动栈。B6 Wi-Fi 不能通过改 PCI ID 或改 ath12k 常量解决；
  除非把高通 12.5 MB 私有 host 驱动 + `icnss2` + CNSS QMI 整套移植进 XNU LinuxKPI，
  否则应判定为**结构性不可移植**（与 OLED HDR 闪烁同类止损）。

### 1.2 BT（部分真值、固件仍缺）
- `pinmux-pins.txt` 行 44–47：GPIO40/41/42/43 由 `898000.qcom,qup_uart` 占用，
  function 分别 `qup2_se6_l0`/`l1`/`l2`/`gpio`——与已落地的 `annibale_bt_uart.c` 平台选择一致。
- `bt-platform.txt`：全 firmware 目录搜 `*bt*` / `*hmt*` 无 WCN7750 BT rampatch/NVM；
  `/sys/class/bluetooth/hci0` 不存在；`/sys/devices/platform/soc/898000.qcom,qup_uart/` 未暴露。
  Android 侧 `/proc/modules` 有 `btpower` / `btfmcodec` / `btfm_slim_codec` / `bt_fm_swr` / `lpass_bt_swr_dlkm`。
- **结论（已被同日后续补采纠错，见 `docs/progress/2026-12-28-b6-bt-firmware-correction.md`）**：
  当时只扫了 `/vendor/firmware_mnt` 等目录，漏掉独立挂载的 `/vendor/bt_firmware`（sde9）。
  该分区实际存在 `hmtbtfw20.tlv/.ver`（HAMILTON 2.0.1）、`hmtnv20.bin` + 板级 NVM，
  与 `annibale_bt_hci.c` 的 `hmtbtfw%02x.tlv` / `hmtnv%02x.b%02x` 命名模板**完全同构**；
  不再判定「固件名待定案」。GCC `QUP2_S6` 偏移仍待 iOS 侧实证。

## 2. B5 Goodix 短焦指纹（`b5-fp/`）

- `fp-dev-props.txt`：`/dev/xiaomi-fp` (485,0)、`/dev/mifp_id` (485,1)；
  `persist.vendor.sys.fp.vendor=goodix_fod`；
  `persist.vendor.sys.fp.fod.location.X_Y=[535,2413]`、`size.width_height=[210,210]`；
  `ro.hardware.fp.fod.lowlight.brightness.threshold=411`、`lux.threshold=3`。
  注意：Android prop 与 iOS AOI 标定中心 `(646.5,2513)` / 椭圆 `a=100,b=118` / 矩形 `[546,2395,747,2631]`
  数值不同，不可混用；驱动仍以已标定 AOI 为准。
- `ta-uuid-sha256.txt`：`/vendor/firmware_mnt/image/` 下共 35 个 QTEE TA（含 UUID 命名与功能命名），
  其中 `gfonyx.{mdt,b00..b08}` 与 `fpapp.{mdt,b00..b08}` 并存。`gfonyx.mdt` sha256
  `5b1f5933219cdadf93bb3b3aec6db87ae9712048d306b926468ef2411992e2bf`，不与任何 UUID 命名镜像同哈希。
- `gfonyx-b01-strings.txt`（28303 行，从 6,086,096 B 的 `gfonyx.b01` 提取）确证：
  `qsee_spi_open` / `qsee_spi_full_duplex` / `qsee_spi_write` / `qsee_tlmm_gpio_id_out` /
  `qsee_tlmm_select_gpio_id_mode` / `gf_sz_algo` / `gf_pay_biometric` /
  `gf_bio_set_auth_result` / `GF_ERROR_*` / `gf_product_test_cmd_entry`。
  即 Goodix TA 在 QTEE 侧直接经 QSEE SPI + TLMM GPIO 访问传感器。
- `gf-sysfs.txt`：`/odm/etc/vintf/manifest/fod-aidl.xml` 声明
  `vendor.qti.hardware.fingerprint.IQfpExtendedFingerprint`、`vendor.xiaomi.hardware.fingerprintextension.IXiaomiFingerprint`、
  `vendor.xiaomi.hardware.fx.tunnel.IMiFxTunnel`；HAL 为 `/odm/lib64/hw/fingerprint.goodix_fod.so` + `/odm/lib64/libgf_hal.so`。
- **结论**：TA 名称定案为 `gfonyx`，但 iOS 侧 `annibale_qtee.c` 目前只实现 ShmBridge/SMCInvoke/
  QSEE listener(RPMB/FS/TIME) + 内嵌 `qwes` CPFM TA，**没有 `gfonyx` 加载与 `GF_CMD_*` 命令栈**。
  B5 阶段 1 骨架的 `TA_BRIDGE_PENDING` 边界维持不变，不把能编译说成能解锁。

## 3. B4 传感器 SE 候选引脚交叉验证（`hardware/`）

- `pinmux-pins.txt`（192 个 pin）与 `tlmm-cfg-readonly.txt`（`devmem` 只读 35 个 TLMM CFG 寄存器）：
  五组 disabled SE 候选 **SE1(GPIO4/5)、SE2(GPIO8/9)、SE9(GPIO179/180)、SE12(GPIO32/33)、SE13(GPIO20/21)**
  全部 `(MUX UNCLAIMED) (GPIO UNCLAIMED)`，且 TLMM CFG 读回均 `0x00000000`（func=0 GPIO 模式）。
  SE5(GPIO12/13) 被 `a94000.i2c` 占用，正是 AW8697 触觉所在总线。
- 说明：Android 侧 QUP 上下游未启用，传感器经 ADSP/SSC 直连；因此 `bus_instance→SE`
  仍须在 iOS 下用 `annibale_sensors_onyx.c` 的 ACK / WHO_AM_I bitbang 扫描定案。
  本次补采**实证候选引脚无占用冲突**，扫描不会误伤其它外设。

## 4. B7 基带（`b7-modem/`）

- `modem-sysfs.txt`：`/sys/class/mhi` 不存在；现场节点为
  `4080000.remoteproc-mss`、`soc:qcom,smp2p-modem`、`406000.qcom,ipcc`、
  `soc:modem0-qmi`、`soc:modem2-qmi`、`soc:qcom,glinkpkt/glink_pkt_data_mpss`、
  `rmnet_data0..4`、`rmnet_wlan`/`rmnet_core` 模块。
- **结论**：onyx 基带不走 MHI（K90 `annibale_mhi.c` 不适用），走 PAS remoteproc +
  SMP2P/IPCC + QMI + IPA/rmnet。SMEM `0x81d00000`、IPCC `0x406000`、PAS `0x04080000`
  与 K90 底层窗口一致，差异集中在 MPSS 固件与 QMI 服务定义。

## 5. B8 相机（`b8-camera/`）

- `camera-sysfs.txt`：`/dev/media0..2`、`/dev/video0,1,32,33`；
  5 个 CSIPHY（`ada9000`、`adab000`、`adad000`、`adaf000`、`adb1000`），
  2 个 CCI（`ac7b000` cci0 挂 `cam-sensor2`+`eeprom2`；`ac7c000` cci1 挂 `cam-sensor0`+`eeprom0`+`actuator0`），
  `ab00000.qcom,cvp`、`soc:qcom,camera-flash1`、`adf134c.qcom,gdsc`。
- `camera-firmware.txt`：`/odm/firmware/CAMERA_ICP.{mbn,mdt,b00..b20}` 与
  `/odm/firmware/CAMERA_ICP_1.*`、`/vendor/firmware/CAMERA_ICP_970.mbn`、`CAMERA_ICP_1_970.mbn`。

## 6. 证据路径索引

所有补采文件位于 `/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/live-20261228/`：
`b6-wifi-bt/{pci,pci-net,firmware-dirs,driver-boot,wcn7750-platform,bt-platform,dmesg-wifi-bt,bt-props,clk-summary,WCNSS_qcom_cfg.ini,wlan_mac.bin}`、
`b5-fp/{fp-files,fp-dev-props,qtee-ta,firmware-mnt-image,fp-hal,gf-sysfs,ta-uuid-sha256,gfonyx-b01-strings,gfonyx-ta/*}`、
`b7-modem/{modem-sysfs,dmesg-modem,modem-firmware}`、
`b8-camera/{camera-sysfs,camera-firmware}`、
`hardware/{debugfs,pinmux-pins,tlmm-cfg-readonly}`。
