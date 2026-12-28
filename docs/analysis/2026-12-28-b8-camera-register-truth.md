# B8 阶段 2 深挖：相机寄存器表与 QTI 二进制容器取证（2026-12-28）

> **离线反汇编/二进制结构取证，未实现 onyx 相机驱动、未上机**。本文给出已从真机 14 个驱动库
> 与 6 个 sensormodule 中**实证取得**的寄存器地址、写寄存器结构与容器格式，并明确列出
> **被证伪的伪寄存器常量**与仍缺的完整初始化表边界，防止把启发式扫描结果当寄存器表。

## 1. 证据来源

| 证据 | 位置 | 手段 |
|---|---|---|
| 6 个 `com.qti.sensor.onyx_*.so`、2 个 actuator `.so`、6 个 eeprom `.so` | `/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/live-20261228/b8-camera/sensor-drivers/`（真机 `/vendor/lib64/camera/` 只读补采，`driver-list.txt` 归档尺寸清单） | `file`、`objdump -h/-d/-s -j .rodata`、`nm -D`、MOV/MOVK 立即数重建 |
| 6 个 `com.qti.sensormodule.onyx_*.bin`、6 个 `com.qti.tuned.onyx_*.bin` | `.../b8-camera/sensormodules/` | Python 结构体解析、u16/u32 序列扫描 |
| DTS 与现场节点 | `evidence/Turbo4Pro/dtb/live-merged.dts`、`.../b8-camera/camera-sysfs.txt`、`camera-firmware.txt` | 行级真值核对（见 `2026-12-28-b8-camera-sensormodule-truth.md`） |

六个 `.so` 均为 stripped ELF64 AArch64，仅导出 `GetSensorLibraryAPIs`（IMX882 `0x87d0`、
OV08F `0x6000`、OV20B40 `0x6d50`）；`.data` ≤ 4 B、`.rodata` 0x4eb–0xf5e B（绝大多数是 UBSan 字符串），
**因此寄存器地址以 `.text` 立即数形式存在，而不是 `.rodata` 字面量表**。

## 2. QTI Chi-CDK 写寄存器项结构（从反汇编实证）

OV20B40 `FillExposureSettings` (`0x6380..0x6528`) 与 OV08F/IMX882 的曝光/模式切换函数共用
**0x28 = 40 字节/项**的写寄存器结构（基址来自 `[x0+0x8]`）：

```c
struct sensor_reg_setting {   /* sizeof = 0x28 */
    uint32_t reg_addr;        /* +0x00  16-bit 传感器寄存器地址 */
    uint32_t reg_type;        /* +0x04  实测 2 = 16-bit 写（与 +0x08 组成 0x00000001_00000002） */
    uint32_t count;           /* +0x08  实测 1 */
    uint32_t _pad0;           /* +0x0c */
    uint32_t delay_us;        /* +0x10  实测 0 */
    uint32_t _pad1;           /* +0x14 */
    uint32_t reg_value;       /* +0x18  由曝光/增益计算结果或常量填入 */
    uint8_t  _tail[0x0c];     /* +0x1c..0x27 */
};
```

反汇编锚点：`0x63b4 str w10,[x12]`（addr）、`0x63b8 stur x9,[x13,#4]`（`x9=0x00000001_00000002`）、
`0x63c0 str wzr,[x13,#0x10]`（delay=0）、`0x63c8 str w3,[x13,#0x40]`（value，对应下一项 +0x18）。
`0x6544..0x6598` 的拷贝循环以 `x14 = (idx & 0xffff) + ((idx << 2))` 即 `5*idx` 再 `<<3` = `0x28*idx`
佐证步长 40 B；IMX882 `0x7738..0x7814` 用 `mov x15, #0x280`（16 × 0x28）初始化同结构数组。

## 3. 已实证的传感器寄存器清单

### 3.1 IMX882（`com.qti.sensor.onyx_aac_imx882_wide_ii.so` 与 `onyx_ofilm_imx882_wide_i.so`）

两个文件同为 68,232 B，反汇编常量完全一致。`FillSensorModeSwitchSettings` (`0x79f0..0x7b3c`)
构造 **8 项模式切换寄存器**：

| `reg_addr` | `reg_type` | `count` | `delay_us` | 值来源 |
|---|---|---|---|---|
| `0x0b8e` | 2 | 1 | 0 | 由帧长行数浮点计算：`s3 = 0x43800000 (256.0)`，`fmul` → `fcvtzu` → `ubfx/and 0xff` |
| `0x0b8f` | 2 | 1 | 0 | 同上（+0x28 步长） |
| `0x0b90` | 2 | 1 | 0 | 同上 |
| `0x0b91` | 2 | 1 | 0 | 同上 |
| `0x0b92` | 2 | 1 | 0 | 同上 |
| `0x0b93` | 2 | 1 | 0 | 同上 |
| `0x0b94` | 2 | 1 | 0 | 同上 |
| `0x0b95` | 2 | 1 | 0 | 同上 |

反汇编锚点：`0x7a70..0x7ad8` 的 8 组 `mov xN,#0xb8e..0xb95` + `movk xN,#0x2,lsl #32`
（即 64-bit 字面量 `0x00000002_00000b8e+i`，低 32 位 `reg_addr`、高半字 `reg_type=2`）；
`0x7ae0..0x7b38` 写入基址 `+0x00/+0x08/+0x10/+0x18`，步长 `0x28`；
`0x7a70` 之前的浮点链对应 `.rodata` 日志
`"FillSensorModeSwitchSettings"`、`"ModeSwitch: Image Short VC: addr 0x%x, val 0x%x"`、
`"ModeSwitch: PDAF VC: addr 0x%x, val 0x%x"`、`"recalculate frameLengthLines"`。
`0x7b44 mov x8,#0x40d0000000000000` = 双精度 `~1e8`，用于帧长反算；`0x7b70` 读取 `[x0]` 的 `+0x2d` 写入 `strh [x0,#0x10]`。

### 3.2 OV20B40（`com.qti.sensor.onyx_aac_ov20b40_front_i.so` 与 `onyx_sunny_ov20b40_front_ii.so`）

两个文件同为 51,672 B。`FillExposureSettings` (`0x6380..0x6528`) 与增益设置链
(`0x65a4..0x6790`) 实证出 **17 个 16-bit 寄存器地址**：

| 分组 | `reg_addr` | 值来源（反汇编锚点） |
|---|---|---|
| 曝光 | `0x3208` | 常量 `3`（`0x638c`）；结尾另写 `0x13`（`0x6404/0x6500`）与 `0xa3`（`0x64cc/0x6504`）作组提交/恢复 |
| 曝光 | `0x380e` / `0x380f` | `[x19+0x15]` / `[x19+0x14]`（`0x639c/0x63d4`） |
| 曝光 | `0x3500` / `0x3501` / `0x3502` | `[x19+0x12]` / `[x19+0x11]` / `[x19+0x10]`（`0x63a4/0x63f4/0x640c`） |
| 曝光 | `0x3508` / `0x3509` | `[x19+0x09]` / `[x19+0x08]`（`0x63e0/0x63ac`） |
| 曝光 | `0x350a` / `0x350b` / `0x350c` | `ubfx(w7,#10,#8)`（`0x6458`）/ `[x19+0x0d]`（`0x646c`）/ `[x19+0xc]`（`0x647c`） |
| 增益 | `0x3840` | `[x19+0x16]`（`0x65ac/0x65bc/0x65c0`） |
| 增益 | `0x3540` / `0x3541` / `0x3542` | `[x19+0x12]` / `[x19+0x11]` / `[x19+0x10]`（`0x66d0/0x66d4/0x66bc`） |
| 增益 | `0x3548` / `0x3549` | `[x19+0x08]` / `[x19+0x09]`（`0x676c/0x6770/0x6774/0x678c`） |

另在 `0x65dc/0x6634/0x6674` 从 `[x19+0x330]`、`[x19+0x338]` 动态取增益寄存器基址并 `+1/+2`，
说明部分寄存器组按模式基地寄存器寻址；`.rodata` 对应字符串
`"FillExposureSettings"`、`"CalculateExposure"`、`"NORMAL MODE, AGain %f"`、`"NORMAL MODE, DGain %f"`、
`"NORMAL MODE, ISPGain %f"`、`"Sensor mode %d, FLL %d, Linecount %d, A Gain %d, D Gain %d"`。

### 3.3 OV08F（`com.qti.sensor.onyx_aac_ov08f_ultra_i.so` 与 `onyx_sunny_ov08f_ultra_ii.so`）

两个文件同为 51,720 B，`.text` 仅 0x2030 B、`.rodata` 0x4eb B。重建全部 64-bit 常量只有
`0x00000001_00000040` 与 `0x04000000_xxxxxxxx` 类浮点位型，**没有任何 16-bit 寄存器地址立即数**；
`.rodata` 末尾仅 `"ro.arch.exynos9810"` 与 `"GetDeviceTemperature"` 等字符串。
即 OV08F 的曝光/增益/初始化寄存器表**不在 `.so` 代码立即数中**。

## 4. sensormodule `.bin` 容器格式（完整解码）

以 `com.qti.sensormodule.onyx_aac_imx882_wide_ii.bin`（395,129 B = `0x60779`）为例：

```text
0x000..0x260  头部：
  0x00  "QTI Chromatix Header\0"                       (20 B)
  0x20  "Parameter Parser V5.5.1 (2411131018)\0"       (64 B)
  0x50  module name char[64] = "com.qti.sensormodule.onyx_aac_imx882_wide_ii"
  0x98  uint32 chunk_count = 5
  0x9c  5 × {uint32 type, uint32 offset, uint32 size}：
        (0,0xa8,4) (0,0xd8,0x1a4) (3,0x27c,0x38570) (2,0x387ec,0x38) (1,0x38824,0x27f51)
  0xd8  7 × {uint32 idx, char name[32], uint32 f[6]}（每项 60 B，至 0x27c 结束）：
        f[3]=offset, f[4]=size, f[5]=block_id
        1 cameraModuleData  (off 0x000, size 0x14)   2 sensorDriverData  (0x014, 0x2f0)
        3 PDConfigData      (0x304, 0x2c)            4 actuatorDriver    (0x330, 0xbe)
        5 EEPROMDriverData  (0x3ee, 0x28a)           6 OISDriver         (0x678, 0x21c)
        7 flashDriverData   (0x894, 0x3a)
0x27c..0x387ec  14423 × {uint32 param_id, uint32 data_offset, uint32 data_size, uint32 type}
                （16 B/项，0x38570 B，id 1..14423；data_offset 以 0x38824 为基）
0x387ec..0x38824  "Default\0" + 0x30 填充（56 B）
0x38824..0x60779  data blob（0x27f51 B）；0x38824 + 0x9c4 = "ALL"/"aac"/模组与配套驱动名字符串
```

`tuned.onyx_*.bin`（9.5–29 MB）同为 `QTI Chromatix Header` / `Parameter Parser V5.5.1 (2411131018)`，
但字符串为 `anr142_ipe_v2`、`gtm133_ipe_v2`、`ltm203_ipe_v2`、`aicontrol11_sw_v2` 等
**ISP/IPE/SW 调校参数**，不含传感器寄存器初始化表。

## 5. 已证伪的「伪寄存器」常量（三遍验收关键）

1. **IMX882 `.so` 中的 `0x10c / 0x110 / 0x111 / 0x13e / 0x15c / 0x163 / 0x18c / 0x1b1 / 0x1d9 /
   0x1e5 / 0x202 / 0x232 / 0x2b9 / 0x2c9 / 0x2cc / 0x379 / 0x385 / 0x393 / 0x3c00`**：
   这些 `mov w5, #imm` 全部是传给 `ChiLog::LogSystem` 的 **C++ 源码行号**
   （如 `0x770c mov w5,#0x232` 紧接 `bl LogSystem`，`0x232 = 562` 行），**不是寄存器地址**。
2. **sensormodule `.bin` 中的 `0x0102 / 0x0112 / 0x0202 / 0x0204 / 0x0301 / 0x0305 / 0x3808 / 0x3a00`**：
   这些 u32 值出现在 `0x27c` 起的 14423 项参数映射表中，是 **param_id**（第 4 字段单调递增），
   恰好与常见 Sony/OV 寄存器数值同形，**不能按寄存器表解读**。
3. **data blob 中大量 `0x00000100` u16/u32**：是序列化参数计数字段，不是 `0x0100` 流控寄存器。
4. 早期按 16-bit 地址/值对做的启发式扫描产生大量误报，已整体废弃，仅保留 §2–§3 反汇编实证值。

## 6. DTS 与平台侧真值锚点（与此前归档一致）

- `qupv3_se8_i2c: i2c@880000`：`qcom,eeprom1 reg=<0x51>`、`qcom,cam-sensor1 reg=<0x10>`、`csiphy-sd-index=<0x04>`。
- `cam_cci0: qcom,cci0@ac7b000`：`qcom,eeprom2 reg=<0x50>`、`qcom,cam-sensor2 reg=<0x36>`、`cci-master=<0x01>`、`csiphy-sd-index=<0x02>`。
- `cam_cci1: qcom,cci1@ac7c000`：`qcom,actuator0 reg=<0x0c>`、`qcom,eeprom0 reg=<0x51>`、`cci-master=<0x00>`、`csiphy-sd-index=<0x03>`、`actuator-src=<0x640>`、`eeprom-src=<0x63f>`、`led-flash-src=<0x641>`。
- 5 个 CSIPHY：`ada9000 / adab000 / adad000 / adaf000 / adb1000`；`/dev/media0..2`、`/dev/video0,1,32,33`；
  `/odm/firmware/CAMERA_ICP.{mbn,mdt,b00..b20}`。

## 7. 结论与边界

- **已获得**：QTI Chi-CDK 写寄存器结构（0x28 B）、IMX882 8 个模式切换寄存器 `0x0b8e..0x0b95`、
  OV20B40 17 个曝光/增益寄存器、6 组模组配套关系、sensormodule/tuned 容器结构与参数映射表。
- **仍未获得**：IMX882 / OV08F / OV20B40 的完整上电与初始化寄存器序列（含具体初值）、
  CCI 从机地址的枚举实证（`0x25/0x18/0x70/0x71/0x19` 仍只是字符串邻近线索）、
  onyx camcc/CSIPHY 时钟与 regulator 时序、ISP/CSID/VFE 寄存器组。
- 这些寄存器表中的参数需由 Android ChromaTix 运行时在 `SensorInit()` 阶段解析私有序列化格式后下发，
  现有离线证据无法还原完整初始化序列；**B8 维持「部分寄存器真值已证、驱动未移植、成像未实现」**。
