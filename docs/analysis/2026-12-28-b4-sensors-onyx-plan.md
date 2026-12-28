# 2026-12-28 B4 传感器：K90 架构 vs onyx 硬件与移植计划

## K90 传感器栈（内核）结构

`xnu/files/bsd/dev/annibale/annibale_sensors.c` + `_i2c.inc`/`_probe.inc`/`_scan.inc`/`_ssc.inc`：
- K90 硬件：前光感+接近 `gls6151`（SE12 I2C 0x31, IRQ GPIO163）、后光感 `stk6a2x_back`（SE10 0x47, IRQ GPIO35）；
- 总线访问：**Open-drain GPIO bitbang I2C**（不用 GENI，因 Android DT 里 AP QUPv3 控制器禁用、总线归 sensor island）；
- 用户态/系统契约：`/dev/annibale-sensors` 字符设备 + `sysctl kern.annibale.als_lux / prox_near` + `annibale_spu_post_event()/annibale_spu_set_virtual_id()`（经 AppleSPU HID 虚拟设备上报 iOS）。

## onyx 硬件（`evidence/Turbo4Pro/sensors/*`）

| 芯片 | 物理传感器 | 状态 |
|---|---|---|
| lsm6dsv | 加速度、陀螺仪（+ uncalibrated） | 需新驱动 |
| qmc630x | 磁力计（+ uncalibrated） | 需新驱动 |
| tsl2522_fb | 环境光（wake/non-wake）、原始光感、接近 | 需新驱动（对应 K90 的 ALS/prox SPU 通道） |
| sip1328 | 后置环境光 back_lux、频闪 flicker | 需新驱动 |
| Goodix FOD | 指纹（B5） | 另列 |

**真值缺口**：现有证据只有 chip 名/传感器类型（`sensorservice.txt`、`iio-full.txt`、`sensor-hal-files.txt`），**缺各芯片的 I2C 总线号 / 从地址 / IRQ GPIO / 上电时序 / 出厂标定**。这些在 Android 的 `/vendor/etc/sensors/*registry` JSON 与 `persist/sensors/registry` 里（sensor-hal-files.txt 已列出 `vendor/etc/init/vendor.sensors.sscrpcd.rc`、`sensors.dynamic_sensor_hal.so` 等），需下一轮从真机或 vendor 文件里补采后落表，不能猜。

## 移植步骤（B4 批次）

1. **补采真值**（只读）：`/vendor/etc/sensors/`、`/persist/sensors/registry/registry/*`（Android 侧 `ls`/`cat`）→ 得到每颗芯片 bus/addr/irq/reg_addr 宽度/DAF 频率；同步核对 DTS `pinctrl` 与 `interrupts`。
2. **I2C 框架**：复用 `annibale_battery.c` 的 bitbang 手法（或 `annibale_sensors_i2c.inc` 模板）为每颗新建 onyx 驱动文件（建议 `annibale_sensors_onyx.c` 单文件多芯片，boot-arg `sensors_onyx=1` 门控）。
3. **内核→iOS 通道**：先只做 `tsl2522_fb` ALS/prox，走 K90 已有 `annibale_spu_post_event` + `kern.annibale.als_lux/prox_near` 契约（`sys/annibale_sensors.h` 兼容）；验证后再接 lsm6dsv/qmc630x/sip1328。
4. **用户态**：复用 K90 注入库中对 `/dev/annibale-sensors` 与 sysctl 的读取（无需新写），核对 onyx rootfs 是否已带同一份库。
5. **验收**：`iio` 对照 Android 读数、`sensorservice` 在 iOS 侧能看到设备、ALS/Prox 触发值变化；方向/量纲按 Android HAL 标定。

## 状态

- [x] 架构与硬件对照（本文档）
- [ ] 真值补采（bus/addr/irq）
- [ ] tsl2522_fb 驱动 + SPU 通道
- [ ] lsm6dsv / qmc630x / sip1328
