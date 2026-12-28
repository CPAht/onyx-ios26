# 2026-12-28 B4 传感器：onyx 真机 / vendor 文件补采结果（硬件真值）

> 采集方式：只读。设备为 onyx（Redmi Turbo 4 Pro，HyperOS 4.0.4.0，Android 17，adb root）。
> 原则：下列每一项都来自设备文件或固件字符串；**没有来源的项一律标注「待上机 ACK 探测」，不猜值**。

## 1. 证据清单（已归档）

| 内容 | 设备路径 | 本地证据 |
|---|---|---|
| 运行时 registry（QSH/SNS 解析后的最终值） | `/mnt/vendor/persist/sensors/registry/registry/` | `evidence/Turbo4Pro/sensors/registry/`（191 个 `sm8735_*` 文件） |
| 输入配置（`json.lst` 等原始 JSON） | `/odm/etc/sensors/config/` | `evidence/Turbo4Pro/sensors/odm-config/`（65 个文件） |
| HAL 列表 / registry 生成配置 | `/vendor/etc/sensors/{hals.conf,sns_reg_config,sns_odp_config}` | `evidence/Turbo4Pro/sensors/vendor-etc/hals-reg-odp.txt` |
| 当前实际挂载的传感器 | `dumpsys sensorservice` | `evidence/Turbo4Pro/sensors/dumpsys-sensorservice-2026-12-28.txt` |
| QSH/ADSP 固件里的总线枚举字符串 | `/vendor/firmware_mnt/image/adsp.b24` `.b50` | `evidence/Turbo4Pro/sensors/adsp-firmware-bus-strings.txt` |
| AP 设备树（禁用 SE 引脚组） | `evidence/Turbo4Pro/dtb/live-merged.dts` | 下表 §4 |

## 2. 实际在用的物理传感器（从 `dumpsys sensorservice` 核实）

只有 4 颗物理芯片（`0x...` 为 sensorservice 句柄）：

| 芯片 | 角色 | 报告出来的传感器 |
|---|---|---|
| **lsm6dsv**（ST） | IMU（accel + gyro） | accelerometer(0x0b)、gyroscope(0x29)、gyro-uncal(0xa1)、accel-uncal(0x15f)、temp |
| **qmc630x**（QST） | 磁力计 | magnetic_field(0x15)、magnetic_field_uncalibrated(0x8d) |
| **tsl2522_fb**（ams OSRAM） | 前置 ALS + 接近 | light(0x33/0x34 wake/non-wake)、ambientlight.factory(0x42f)、raw(0x83f) |
| **sip1328**（Shenzhen SI） | 后置光感 + 频闪 | xiaomi.sensor.back_lux(0x60f/0x610)、flicker(0x619/0x61a)、back_lux_strm(0x73b) |

注意：`/odm/etc/sensors/config` 里还有 **ak7323**（SAR，bus 12）、**aw963xx**（SAR，bus 4 @0x12）、**icm4x6xx**、**mmc56x3xx** 四份配置，但 `dumpsys sensorservice` 的 80 条传感器条目里**没有** sar/ak7/aw9 条目 → 这些是**其他 SKU / 备用料的配置**，本机不暴露；其中 icm4x6xx 与 lsm6dsv 同 `bus_instance=3`+同 `irq=136`、mmc56x3x 与 qmc630x 同 `bus_instance=2`，说明它们是**同一封装焊盘的替换料**（旁证：bus 3 = IMU 总线，bus 2 = 磁力计总线）。

## 3. 每颗芯片的真值（来自 registry `*.platform.config` 与 `/odm` 输入 JSON）

### 3.1 bus_type 语义（先把枚举钉死）

ADSP 固件字符串（`evidence/.../adsp-firmware-bus-strings.txt`，来自 `adsp.b24`）：

```
sns_icm4x6xx_sensor_instance.c: bus type %d(0:I2C/1:SPI/3:I3C), MAX bus speed: %d KHz
sns_lsm6dsv_sensor.c: [%d] I3C in use? %d
sns_com_port_i2c.c: Defaulting QUP type to SSC and instance %d, Provided q(typ/ins)(%d/%d)
qup_internal_open error instance %d q_status 0x%x
```

即 **bus_type：0 = I2C，1 = SPI，3 = I3C**；registry 里没写 `qup_type`/`qup_instance` 时，`bus_instance` 直接作为 **SSC QUP 实例号**（"QUP type SSC"）。

### 3.2 主表

| 字段 | lsm6dsv | qmc630x | tsl2522_fb | sip1328 |
|---|---|---|---|---|
| `owner` | lsm6dsv | qmc630x | sns_tsl2522_fb | sns_sip1328 |
| `bus_type` | **1 (SPI)** | **0 (I2C)** | **0 (I2C)** | **0 (I2C)** |
| `bus_instance` | **3** | **2** | **4** | **8** |
| `slave_config` | **0（CS0）** | **44 = 0x2C** | **57 = 0x39** | **91 = 0x5B** |
| `i3c_address` | 10（存在但 bus_type=1，未启用） | — | — | — |
| 总线时钟 | min 0 / max **9600 kHz** | 400 kHz | 400 kHz | 400 kHz |
| `reg_addr_type` | 0（8-bit） | 0（8-bit） | 0（8-bit） | 0（8-bit） |
| `dri_irq_num`（TLMM GPIO） | **136** | **119** | **154** | **35** |
| `irq_pull_type` / `irq_is_chip_pin` / `irq_trigger_type` | 0 / 1 / 3 | 3 / 1 / 1 | 0 / 1 / 1 | 2 / 1 / 4 |
| `rail_on_state` / `vddio_rail` | 1 / `/pmic/client/sensor_vddio` | 1 / 同 | 2 / 同 | 2 / 同 |
| `min_odr` / `max_odr` | 20 / 500 Hz | — | — | — |
| `is_dri` | 1（accel/gyro/md），temp=0 | 未写 | 0 | 0 |
| `res_idx` | accel=3、gyro=4、temp=1、md=0 | — | 1 | 0 |
| `orient` | x=**+y**, y=**-x**, z=+z | x=+x, y=+y, z=+z | — | — |

旁证：`icm4x6xx_0`（同 IMU 总线）`bus_type=1, bus_instance=3, slave=0, speed 9600, irq=136`；`mmc56x3x_0`（同磁力计总线）`bus_type=0, bus_instance=2, slave=48(0x30)`。

### 3.3 出厂标定 / 算法参数（registry 里已解析的最终值）

**lsm6dsv**

- accel `fac_cal.bias` = **(x -0.107677, y -0.192622, z -0.0245517)**，`bias_original`=0，`corr_mat`=单位阵
- gyro `fac_cal.bias` = **(x 0.0022602, y -0.00262672, z -0.0054367)**，`corr_mat`=单位阵
- temp `fac_cal.scale.x=1, bias.x=0`
- 事件算法阈值：`md.thresh=1.22`；`act.thresh=1.2264, inact_timeout=5 s`；`ff.thresh=2.15, win=0.00204`；`hs.thresh=17.3`；`qvar.impedance=3`
- `placement` 0..2 = 0.1，其余 0

**qmc630x**

- `fac_cal.corr_mat` =
  `[[0.997858, 0.033932, -0.05368], [0.031764, 0.963268, -0.006398], [0.045232, -0.006694, 1.01264]]`
- `fac_cal.bias` = (0,0,0)

**tsl2522_fb**

- ALS `fac_cal.scale = 0.991277`；`cal_target = {lux 300, tolerance 20}`
- ALS `custom_cal`：`coef_0_a=1.23119, coef_1_a=0, dgf_a=67.409, coef_0_b=1.162, coef_1_b=-0.291, dgf_b=58.103, ir_thr=0.702`
- ALS `def_config`：`sample_time_msec=359, als_nr_samples=39, wait_time_msec=0, trigger_mode=0, agc_mode=3, agc_num_samples=19, als_pers=0, max_gain=11, photopic_gain=5, ir_gain=9, a_thrs_halfwidth=10, a_auto_gain=0, fd_nr_samples=511, fd_bin_count=512, fifo_data_format=1, fifo_threshold=32`
- 另：`/odm/etc/sensors/config/lightSensorConfig.json` 里有 `panel_Info_cali_ori`（tsl2522 的 lux 标定表，0.. 多段）与 `cwbInfo`（Radius/Center/PowPara），属于小米传感器策略层，B4 用户态阶段再用。

**sip1328**

- ALS `fac_cal.scale = 1.03627`
- `coefficient` = `[52.697, 41.313, 38.386, 38.386, 18.672, 2.815, 2.815, 0…]`

## 4. bus_instance → 物理引脚：目前**只能缩小范围，不能定案**

### 4.1 为什么不能直接套「bus_instance = SE + 1」

高通公开资料里 bus_instance 从 1 开始、SE 从 0 开始（即 bus_instance = SE+1）。但用 onyx 的 AP 设备树核对会冲突：

| bus_instance | 按 SE+1 推 | 该 SE 在 AP DT 的状态 | 结论 |
|---|---|---|---|
| 2（qmc630x） | SE1（gpio4/5） | disabled | ✅ 可用 |
| 3（lsm6dsv，SPI） | SE2（gpio8/9/10/11） | disabled | ✅ 可用 |
| 4（tsl2522 0x39） | SE3（gpio60/61） | **ok（AP 在用：fsa4480@0x42 + wcd939x@0x0e）** | ❌ 冲突 |
| 8（sip1328 0x5B） | SE7（gpio?） | **ok（qcom,geni-debug-uart@a9c000）** | ❌ 冲突 |

因此 onyx（SM8735）上 **bus_instance 是 SSC/QSH 的 QUP 实例编号**（ADSP 字符串明确 "QUP type SSC and instance %d"），不能套用 AP DT 的 SE 号公式。

### 4.2 AP 设备树里「给传感器岛留的总线池」（可作上机探测候选）

AP DT 中 **i2c 与 spi 同时 disabled** 的 QUP SE 共 5 组（其余 SE 均被 AP 驱动占用：SE0 sn-nci、SE3 usbss/fsa4480、SE4 NVT 触摸 SPI、SE5 aw8697/aw9610、SE6 aw21024 LED、SE7 debug UART、SE8 相机 I2C（cam-i2c-sensor@0x10 + eeprom@0x51）、SE10 ir-spi、SE11 bq27z561+sc8581+hl7603、SE14 hs UART、SE15 aw882xx×2+sia91xx×2、SE9/12/13 仅在 DT 残留 pinctrl）：

| 候选 | QUP 功能名 | I2C SDA/SCL | SPI MISO/MOSI/CLK/CS |
|---|---|---|---|
| **SE1** | `qup1_se1_l0..l3` | GPIO **4 / 5** | 4 / 5 / 6 / 7 |
| **SE2** | `qup1_se2_l0..l3` | GPIO **8 / 9** | 8 / 9 / 10 / 11 |
| **SE9** | `qup2_se1_l0..l1` | GPIO **179 / 180** | DT 无 SPI 引脚组 |
| **SE12** | `qup2_se4_l0..l3` | GPIO **32 / 33** | 32 / 33 / 34 / 35 |
| **SE13** | `qup2_se5_l0..l3` | GPIO **20 / 21** | 20 / 21 / 22 / 23 |

约束（来自真值，不是猜测）：
- lsm6dsv 是 **SPI**，只能落在有 SPI 引脚组的候选上：**SE1 / SE2 / SE13**；SE12 不能是它——SE12 SPI 的 CS 是 **GPIO35**，而 GPIO35 是 sip1328 的 `dri_irq_num`（中断脚），同一脚不能既做 CS 又做 INT。
- sip1328 中断 = GPIO35 → 它占 GPIO35，进一步排除「sip1328 的 SPI」这种组合（本来它是 I2C）。
- 4 颗芯片对应 4 条总线（bus 2/3/4/8），候选池有 5 条（SE1/2/9/12/13）→ 剩 1 条闲置，与「5 条 disabled 总线里用 4 条」吻合。

### 4.3 上机探测方案（B4 驱动第一步，零猜值）

等 B4 内核驱动（`annibale_sensors_onyx.c`，bitbang I2C/SPI）上机时，在 iOS 下（Android/SSC 不在跑，总线无竞争）对 5 条候选总线做只读 ACK/WHO_AM_I 扫描，把结果记入本文档：

1. I2C 候选（SE1/SE2/SE9/SE12/SE13 的 SDA/SCL 对）逐一发地址 `0x2C`（qmc630x）、`0x39`（tsl2522）、`0x12`（aw963xx，若存在）、`0x5B`（sip1328）的 0 字节读（ACK）；命中即锁定该 bus_instance。
2. SPI 候选（SE1/SE2/SE13）用 CS 拉低后读 LSM6DSV `WHO_AM_I`（寄存器 `0x0F`，期望 `0x70`；ST 数据手册）；命中即锁定 bus_instance 3。
3. 探测前先读 GCC wrapper 的 QUP 时钟状态确认总线没被别人持有（沿用 K90 `annibale_sensors.c` 的检查手法），失败随时回退 GPIO 输入态。

> 2026-12-28 实现补记：`annibale_sensors_onyx.c` 已按上述方案落盘并离线编译通过。
> 因 SM8735 的 GCC halt 寄存器偏移未核实，实际用 TLMM CFG 的 func 位判断引脚占用，
> 并留 `sensors_onyx_force_probe=1` 覆盖开关；探测结果以 `onyx-sensors: bus map ...` 打印，
> 上机后回填 §4.3 即完成定案（见 `docs/progress/2026-12-28-b4-sensors-onyx-driver.md`）。

## 5. 对 B4 驱动设计的直接结论

- 4 颗芯片分两类：`lsm6dsv` 走 **SPI**（不能按 I2C 写驱动！）；`qmc630x` / `tsl2522_fb` / `sip1328` 走 **I2C**。
- 中断脚确定为 TLMM GPIO：136（IMU）、119（磁力计）、154（ALS/Prox）、35（sip1328）——可作为驱动 `dri` 中断引脚，和 K90 `annibale_sensors.c` 的 `irq_is_chip_pin=1 + TLMM 号`用法一致。
- 供电都是 PMIC 的 `/pmic/client/sensor_vddio` 单 rail；`rail_on_state` 1=常开、2=按需。
- 方向/标定都有真值，可直接写进驱动默认值（不依赖用户态校准文件）；`lsm6dsv orient(+y,-x,+z)`、qmc630x 9 元校正矩阵、tsl2522/sip1328 的 scale 与系数。
- 目前**唯一未定案的硬件真值**：`bus_instance` 4 个值到 5 条 disabled SE（引脚）的一一对应。已给出候选与 ACK 探测方案，上机即定，不需要再向用户要数据。

## 6. 本次提交的补采产物

- `evidence/Turbo4Pro/sensors/registry/`：191 个 registry 文件（`sm8735_lsm6dsv_0*`、`sm8735_qmc6308_0*`、`sm8735_tsl2522_fb_0*`、`sm8735_sip1328*`、`sm8735_icm4x6xx_0*`、`sm8735_mmc56x3x_0*`、`sm8735_ak7323*`、`sm8735_aw963xx_0*`、`sm8735_default_sensors*` 等）
- `evidence/Turbo4Pro/sensors/odm-config/`：65 个 `/odm/etc/sensors/config` 文件（含 `json.lst`、`lightSensorConfig.json`、四颗芯片的输入 JSON）
- `evidence/Turbo4Pro/sensors/vendor-etc/hals-reg-odp.txt`
- `evidence/Turbo4Pro/sensors/dumpsys-sensorservice-2026-12-28.txt`
- `evidence/Turbo4Pro/sensors/adsp-firmware-bus-strings.txt`

### 6.1 官方数据手册补采（2026-12-28，归档于 `evidence/Turbo4Pro/sensors/datasheets/`）

| 文件 | 来源 | 解决的争议 |
|---|---|---|
| `LSM6DSV-datasheet.pdf` | ST DS13476 Rev 5 | 钉死 `WHO_AM_I 0x0F=0x70`、CTRL1/2 ODR 编码、CTRL3 BDU/IF_INC、CTRL6/8 量程与灵敏度、STATUS_REG 位、SPI mode 3 帧格式 |
| `QMC6308-datasheet-revF.pdf` | QST 13-52-15 Rev F | **裁决寄存器冲突**：QMC6308 `Chip ID @0x00=0x80`、数据 `0x01..0x06`、STATUS `0x09`、CTRL1 `0x0A`、CTRL2 `0x0B`；「`@0x0B=0x30`」属其他料号，不适用。主线上游 `iio: magnetometer: add support for QST QMC6308` 交叉印证 |
| `TSL2522-datasheet.pdf` | ams OSRAM DS001058 v6-00 | 确认 0x39 地址与完整寄存器表：`ID 0x92=0x5C`、`ENABLE 0x80`、`ALS_STATUS 0x94`→`ALS_DATA0/1 0x95..0x98`、`STATUS2 0x9D` |

SIP1328 仍无公开寄存器表，驱动仅 ACK 探测，不猜寄存器。

## 2026-12-28 真机 Android 侧只读交叉验证

证据：`evidence/Turbo4Pro/live-20261228/hardware/{pinmux-pins,tlmm-cfg-readonly}.txt`。

`/sys/kernel/debug/pinctrl/f000000.pinctrl/pinmux-pins` 全量 192 pin + `devmem` 只读 35 个 TLMM CFG 寄存器证实：
五组 disabled SE 候选 **SE1(GPIO4/5)、SE2(GPIO8/9)、SE9(GPIO179/180)、SE12(GPIO32/33)、SE13(GPIO20/21)**
均为 `(MUX UNCLAIMED) (GPIO UNCLAIMED)` 且 CFG=`0x00000000`（func=0 GPIO 模式），无外设占用冲突；
SE5(GPIO12/13) 由 `a94000.i2c` 占用（AW8697 触觉）。
Android 侧传感器由 ADSP/SSC 直连 QUP，`bus_instance→SE` 最终定案仍须在 iOS 下由
`annibale_sensors_onyx.c` 的 ACK / WHO_AM_I bitbang 扫描给出，但候选池无冲突已实证。
