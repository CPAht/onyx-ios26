# 2026-12-28 B4 传感器：`annibale_sensors_onyx.c` 离线移植完成

> 状态：**离线代码移植与内核编译通过；按用户要求暂不上机测试**。
> 内核树：`k90-port-ref/hackios-xnu-kernel`（`onyx-port`），编译产物
> `mach.development.bcm2837` sha256 `29ce309c793d86b0aac806475deb3dded40c32f0d4e87994903023df0d6c2991`。

## 1. 落盘文件

| 仓库路径 | 改动 |
|---|---|
| `xnu/files/bsd/dev/annibale/annibale_sensors_onyx.c` | 新增 onyx 传感器岛驱动（约 820 行）：4 芯片真值表、SE 候选池探测、位操作 I2C/SPI、官方数据手册寄存器 sequenced 读写、出厂标定换算 |
| `xnu/files/bsd/dev/annibale/annibale_sensors.c` | 增加 `onyx_sensors_mode`（boot-arg `sensors_onyx=1`）：复用同一 `/dev/annibale-sensors`、sysctl、ioctl ABI；onyx 线程走 `annibale_sensors_onyx_start/poll`，不触碰 K90 的 GPIO16/17/8/9 与 SSC 路径；运动 ioctl/xyz 查询委托 onyx 缓存 |
| `xnu/files/bsd/dev/annibale/annibale_audio.c` | `annibale_audio_init()` 中调用 `annibale_sensors_onyx_init()`（只在 `sensors_onyx=1 && annibale_platform_is_onyx()` 时生效，K90 路径完全不变） |
| `xnu/files/bsd/sys/annibale_audio.h` | 声明 `annibale_sensors_onyx_init()` |
| `xnu26/patches/04-bsd%conf%files.patch` | 登记 `bsd/dev/annibale/annibale_sensors_onyx.c standard` |

ABI 仍由 `annibale_sensors.c` 提供，因此不存在重复的 sysctl OID、`annibale_sensors_report` 或 `/dev/annibale-sensors` 节点；`input26-service` 无需修改。
`nm` 核对：`_annibale_sensors_report` 与 `_sysctl__kern_annibale_als_lux/prox_near` 各仅一份，
7 个 `_annibale_sensors_onyx_*` 符号均正确链接。

## 2. 真值与依据（三份官方数据手册新补采）

除 `docs/analysis/2026-12-28-b4-sensors-onyx-truth.md` 的 registry/ODM/DTB/ADSP 真值外，
本轮下载并归档了三份官方数据手册到
`/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/sensors/datasheets/`，
解决了此前「寄存器表冲突/未证实」的问题：

| 芯片 | 官方依据 | 已定案的关键寄存器 |
|---|---|---|
| **lsm6dsv**（SPI, bus 3, CS0, IRQ136） | ST `LSM6DSV-datasheet.pdf` DS13476 Rev 5 | `WHO_AM_I 0x0F=0x70`（16BX 变体 0x71 另行记录）、`CTRL1 0x10`（OP_MODE_XL[6:4]=0 高性能，ODR_XL=0x06→120Hz）、`CTRL2 0x11`（ODR_G=0x06→120Hz）、`CTRL3 0x12`（BDU 0x40 \| IF_INC 0x04）、`CTRL6 0x15`（FS_G=0x03→±1000dps, 35 mdps/LSB）、`CTRL8 0x17`（FS_XL=0x01→±4g, 0.122 mg/LSB）、`STATUS 0x1E`（GDA bit1 / XLDA bit0）、`OUTX_L_G 0x22`、`OUTX_L_A 0x28`、SPI mode 3 |
| **qmc630x**（I2C, bus 2, 0x2C, IRQ119） | QST `QMC6308-datasheet-revF.pdf` Rev F；主线上游 `iio: magnetometer: add support for QST QMC6308` 交叉印证 | **冲突定案**：`Chip ID 0x00=0x80`（旧的第二套 0x0B=0x30 不适用于 QMC6308）、数据 `0x01..0x06`、`STATUS 0x09`（DRDY bit0，读取清零）、`CTRL1 0x0A`、`CTRL2 0x0B`；Normal 模式按手册 §7.1：`CTRL2=0x00`、`CTRL1=0xCD`（OSR2=8/OSR1=8/200Hz/Normal）；±30G → 0.0915527 µT/LSB |
| **tsl2522_fb**（I2C, bus 4, 0x39, IRQ154） | ams OSRAM `TSL2522-datasheet.pdf` DS001058 v6-00 | `ID 0x92=0x5C`、`ENABLE 0x80`（PON bit0, AEN bit1）、`STATUS2 0x9D`（ALS_DATA_VALID bit6）、`ALS_STATUS 0x94`（必须先读）、`ALS_DATA0/1 0x95..0x98`（低字节先读）、`CONTROL 0xB1`（SOFT_RESET bit3） |
| **sip1328**（I2C, bus 8, 0x5B, IRQ35） | 无公开寄存器表 | 只做 ACK 存在性探测，**不发送任何寄存器读写**；出厂 scale/coefficients 已记录待用户态 DAF 阶段使用 |

## 3. 零猜值的 bus_instance → SE 探测

`annibale_sensors_onyx_start()` 在 TLMM `0x0f100000` 映射后，扫描 AP DT 中 I2C/SPI 均 disabled 的
5 组 SE 候选：**SE1(4/5, SPI 4/5/6/7)、SE2(8/9, SPI 8/9/10/11)、SE9(179/180)、SE12(32/33)、SE13(20/21, SPI 20/21/22/23)**。

1. 先用 TLMM CFG 寄存器的 func 位判断引脚是否被其他功能块持有；如 boot 后残留非 GPIO func 被误跳过，可用 `sensors_onyx_force_probe=1` 覆盖（`sensors_onyx=1 sensors_onyx_force_probe=1`）。不猜未核实的 GCC halt 寄存器偏移。
2. I2C 候选逐一 ACK 探测 `0x2C / 0x39 / 0x5B / 0x12`；命中 `0x2C` 后读 `Chip ID @0x00`，命中 `0x39` 后读 `ID @0x92`，双确认后绑定 `bus2/bus4`；`0x5B` 仅 ACK 绑定 `bus8`。
3. SPI 候选（SE1/SE2/SE13；SE12 因 CS=GPIO35 与 sip1328 IRQ35 冲突排除）读 `WHO_AM_I @0x0F`，`0x70` 命中绑定 `bus3`。
4. 控制台打印 `onyx-sensors: bus map bus3(...)=... bus2(...)=... bus4(...)=... bus8(...)=...`，上机一次即可把结果回填真值文档 §4.3，定案前驱动不会假设任何引脚。

## 4. 标定与量纲

- **lsm6dsv**：按 registry `orient(x=+y, y=-x, z=+z)` 旋转，再减去 `fac_cal.bias`（accel `-108/-193/-25 mm/s²`，gyro `2/-3/-5 mrad/s`），整数定点换算 `±4g → 11964113/10000000 mm/s²/LSB`、`±1000dps → 610865/1000000 mrad/s/LSB`；`corr_mat` 为单位阵。
- **qmc630x**：`±30G → 915527/10000 nT/LSB`（即 µT×1000，与 K90 `ANNIBALE_SENSORS_GET_MAG_V*` ABI 一致），乘 registry 3×3 `corr_mat`（1e6 定点），bias 为 0。
- **tsl2522_fb / sip1328**：记录 `fac_cal.scale`（991 / 1036 milli）、`custom_cal` 系数与 `coefficient` 表；**不把未经上机标定的 raw→lux 换算冒充硬件 lux**，因此 `HW_I2C` 发布标志在 ALS 上暂不置位，`als_lux` 仍可由 `als_lux=` boot-arg / sysctl / `/dev/annibale-sensors` 注入供 `input26-service` 联调。TSL 原始双通道读数按 datasheet 的 `ALS_STATUS` 缩放规则存于驱动内部并打印日志，供下一步与 `panel_Info_cali_ori` 标定表做真机关联。

## 5. 离线验收结果

- XNU `xnu-12377.121.6` 增量编译 + 链接：`rc=0`，本批 5 个文件 0 error / 0 warning。
- 符号唯一性：`nm` 确认 `/dev/annibale-sensors`、sysctl、report 仅一套；`annibale_sensors_onyx_*` 7 个符号全部在最终 Mach-O 中。
- 平台隔离：`annibale_platform_is_onyx()` 门控；未传 `sensors_onyx=1` 或不在 onyx 上时 `annibale_sensors_onyx_init()` 立即返回，K90 传感器路径不变。
- **未执行**：真机 `fastboot boot` 与 ACK/WHO_AM_I 探测、Android/iOS 读数对照、SPU HID 事件与自动亮度闭环——按用户要求统一留到所有驱动移植完成后的上机阶段。

## 6. 下一步（B4 剩余 / 后续批次）

1. 上机首轮只开 `sensors_onyx=1`，读取 `onyx-sensors: bus map ...`，回填 `2026-12-28-b4-sensors-onyx-truth.md` §4.3。
2. 用 `panel_Info_cali_ori` 标定表 + `channel_coef` 完成 tsl2522 raw→lux 的 DAF 关联，验证后再把 ALS 切到 `HW_I2C` 发布；补 tsl2522 接近检测（官册 TSL2522 无 prox 通道，需确认 onyx 的接近由哪颗器件/ALS 策略层提供）。
3. sip1328 获取寄存器资料后补后摄 ALS/频闪读数。
4. 继续 B5 Goodix 短焦指纹、B6 WCN7750、B7 基带、B8 相机、B9 持久双系统（同为离线移植优先）。
