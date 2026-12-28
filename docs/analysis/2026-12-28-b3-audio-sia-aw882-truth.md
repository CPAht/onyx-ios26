# B3 音频：onyx 功放拓扑真值与 K90 差异裁决（2026-12-28）

> 结论：**K90 `annibale_audio_amp.c` 不适配 onyx**；维持 `annibale_speaker=0` 关闭，
> 不把 TFA986X 的初始化序列硬套到 AW882XX / SIA91xx。当前 `/dev/annibale-audio` 仍无真机 sink。

## 1. onyx 真值（DTS + 真机补采）

`live-merged.dts` 中 `qupv3_se15_i2c: i2c@89c000` 下挂（行 21303–21352）：

| 节点 | 地址 | compatible | 状态/说明 |
|---|---|---|---|
| `sipa_i2c_L@6C` | `0x6c` | `si,sia91xx-i2c` | `sound-name-prefix="SpkrLeft"`，`si,sipa-dev=<0x704>` |
| `sipa_i2c_R@6D` | `0x6d` | `si,sia91xx-i2c` | `sound-name-prefix="SpkrRight"`，`si,sipa-dev=<0x705>` |
| `aw882xx_smartpa@34` | `0x34` | `awinic,aw882xx_smartpa` | `status="okay"`，`sound-channel=0`，`spksw-gpio=<0x37 0xb7 0>`，IRQ GPIO127，RESET GPIO124 |
| `aw882xx_smartpa@35` | `0x35` | `awinic,aw882xx_smartpa` | `status="okay"`，`sound-channel=1`，PLL check disable |

主音频链路：LPASS + `wcd9378` / `wcd939x` + SoundWire `swr0..swr4`（行 32–35、33136–33259），
ADSP 音频进程（真机 `dmesg` 中 `adsp_sleepmon: Audio: num_sessions=1,num_lpi_sessions=1`）。

真机固件（已归档至 `evidence/Turbo4Pro/live-20261228/b3-audio/`）：
`/odm/firmware/aw882xx_acf.bin`（366832 B）、`/odm/firmware/sipa.bin`（4740 B）、
`audio-props.txt`、`audio-files.txt`（含 `/vendor/etc/audio/sku_tuna/*` 配置清单）。

## 2. 与 K90 `annibale_audio_amp.c` 的对照

K90 驱动头部与常量：`Dual NXP/Goodix TFA9865/TFA9866` @ `0x36` / `0x34`（`qupv3_hub_i2c0 0x980000`，
SDA GPIO64/SCL GPIO65，RESET GPIO107/108，IRQ GPIO66/84，speaker switch GPIO67，TDM slot 0/1）；
备选 SIA9197x @ `0x6c` / `0x6e`；固件容器 `tfa98xx.cnt`，出厂 Rdc 5885/5827 mOhm。

| 项 | K90 | onyx | 可复用性 |
|---|---|---|---|
| 主功放 | TFA9865/9866 @ 0x36/0x34 | AW882XX @ 0x34/0x35 | ❌ 芯片与寄存器族不同（0x34 地址巧合，协议无关） |
| I2C 总线 | `0x980000` / GPIO64-65 | `0x89c000` (SE15) | ❌ 不同 |
| 备选功放 | SIA9197x @ 0x6c/0x6e | SIA91xx @ 0x6c/0x6d | ⚠️ 同 SI 家族但地址/固件不同，未证实寄存器兼容 |
| 音频路径 | TFA CoolPWM + `tfa98xx.cnt` | SoundWire WCD9378/WCD939X + AW882XX ACF + SIA 固件 | ❌ 拓扑不同 |

## 3. 裁决与边界

- 不修改 `annibale_audio_amp.c` 以硬套 onyx；不伪造 `/dev/annibale-audio` 声音输出。
- 若后续要启用 B3 音频，需先取得厂商 AW882XX（aw882xx_dlkm）与 SIA91xx 的寄存器初始化序列 /
  固件容器格式，并核对其与 LPASS/SoundWire 的时钟与 DAI 路由；目前仅有 ACF / sipa.bin 二进制，
  不足以离线写出可信驱动。
- 震动 B3 阶段 1/2（AW8697 `/dev/annibale-haptic`）不受此裁决影响，仍按原计划待上机验收。
