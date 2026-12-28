# B8 相机：onyx 6 组 sensormodule 固件真值归档（2026-12-28）

> 离线只读补采与真值归档，**未实现 onyx 相机驱动**。K90 `annibale_camera.c` 面向 OV50E/前置 OV20B，
> 与 onyx 的 IMX882/OV08F/OV20B40 六模组拓扑不同，不能直接套用。

## 1. 归档位置

`/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/live-20261228/b8-camera/sensormodules/`
- 6 个 `com.qti.sensormodule.onyx_*.bin`（253–386 KB）
- 6 个 `com.qti.tuned.onyx_*.bin`（9.1–28 MB）
- `sensormodule-list.txt`（真机文件大小与权限清单）

## 2. 模组与 CCI 从机地址（sensormodule 字符串取证）

| 模组 | 主摄/超广/前摄 | 关键配套驱动 | 字符串中的地址线索 |
|---|---|---|---|
| `onyx_aac_imx882_wide_ii` | 广角 II (AAC) | `gt9764ber` 对焦、`ak7323` OIS、`gt24p128f` EEPROM、`imx882_pdaf` | `0x25` |
| `onyx_ofilm_imx882_wide_i` | 广角 I (OFILM) | 同上 | `0x18` |
| `onyx_aac_ov08f_ultra_i` | 超广 I (AAC) | `onyx_aac_ov08f_ultra_i_eeprom` | `0x70` |
| `onyx_sunny_ov08f_ultra_ii` | 超广 II (Sunny) | `onyx_sunny_ov08f_ultra_ii_eeprom` | `0x71` |
| `onyx_aac_ov20b40_front_i` | 前置 I (AAC) | `gt24p64f` EEPROM | `0x18` |
| `onyx_sunny_ov20b40_front_ii` | 前置 II (Sunny) | `gt24p64f` EEPROM | `0x19` |

> 上表 `0x25/0x18/0x70/0x71/0x19` 来自二进制字符串邻近上下文，**仅为寄存器/地址线索，
> 尚未经 CCI 枚举实证为 7-bit I2C 从机地址**；供电、复位、MCLK 与 CSIPHY 通道须另按 DTS 核证。

## 3. 现场平台节点（此前已采）

`live-20261228/b8-camera/camera-sysfs.txt`：`/dev/media0..2`、`/dev/video0,1,32,33`；
5 个 CSIPHY（`ada9000/adab000/adad000/adaf000/adb1000`）、2 个 CCI（`ac7b000` cci0 挂
`cam-sensor2`+`eeprom2`；`ac7c000` cci1 挂 `cam-sensor0`+`eeprom0`+`actuator0`）、
`ab00000.qcom,cvp`、`adf134c.qcom,gdsc`、`soc:qcom,camera-flash0/1`；
`camera-firmware.txt`：`CAMERA_ICP.{mbn,mdt,b00..b20}` 等 ISP 固件。

## 4. 边界

K90 `annibale_camera.c` 平台门控为 `annibale_platform_is_annibale()`（第 1050 行），
传感器 ID、CCI/QUP 引脚、`CSID-lite0/VFE-lite0` 寄存器组均属 K90 专属。
按纪律不猜改硬件值，B8 维持「真值已归档、驱动未移植」状态，待取得 IMX882/OV08F/OV20B40
寄存器初始化表与 onyx camcc/CSIPHY 时钟真值后再动手。
