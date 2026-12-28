# B2 手电：onyx PMXR2230 flash LED 真值适配与编译验收（2026-12-28）

> 离线适配与编译验收，**未在 iOS 上机点亮测试**。K90 路径保持原值不变。

## 1. 为何可复用同一寄存器族

onyx 现场 DTS `/Users/ht/Desktop/适配ios26/evidence/Turbo4Pro/dtb/live-merged.dts` 与 K90 对照：

| 项 | K90 (annibale) | onyx (SM8735) | 结论 |
|---|---|---|---|
| flash 节点 | `qcom,pm8550@1/qcom,flash_led@ee00` | `qcom,pmxr2230@1/qcom,flash_led@ee00`（行 9366） | 同 SPMI slave 1 / function 0xee，PPID `0x1ee` 不变 |
| compatible | `qcom,qti-pm8350c-flash-led` | `qcom,qti-pm8350c-flash-led`（行 9367） | 同模块族，TYPE 0x18 / SUBTYPE 0x07、寄存器偏移同 |
| 通道结构 | 4 flash + 4 torch + 3 switch | 4 flash + 4 torch + 3 switch（行 9375–9487，别名行 36071–36082） | 一致 |
| SPMI arbiter | cnfg `c42d000/4000`、core `c400000/3000`、chnls `c500000/400000`、obsrvr `c440000/80000`，v7 | 行 8808–8810 **逐字节一致** | 映射与读写通道算法不变 |

## 2. 必须按 onyx 改的真值：通道 0 电流规格

onyx camera-flash 节点 `qcom,camera-flash0` / `qcom,camera-flash1`（行 34703–34719）均指定：
- `torch-source = <0x3d8>` → `pmxr2230_torch0`
- `flash-source = <0x3d4>` → `pmxr2230_flash0`

`pmxr2230_torch0`（行 9421–9431）：`qcom,max-current-ma = <0x12c>` = **300 mA**；
`qcom,ires-ua = <0x1388>` = 5000 µA = **5 mA/ITARGET 步**；`xiaomi,currents-with-time = <0x12c 0x96>`。

对照 K90 `annibale_torch.c` 原值：`TORCH_MAX_MA 500`（0x1f4）、`IRES_MA 12500`（0x30d4，12.5 mA/步）、
`IRESOLUTION bit0 = 0`（12.5 mA）。onyx 需 `300 mA`、`5 mA/步`、`IRESOLUTION bit0 = 1`（5 mA）。

## 3. 本次代码改动

文件：`xnu/files/bsd/dev/annibale/annibale_torch.c`（内核树 `onyx-port`）

- 新增 `torch_select_truth()`，按 `annibale_platform_is_onyx()` 在运行时选择
  `ires_ma`（12500 / 5000）、`torch_max_ma`（500 / 300）、`ires_5ma_bit`（0 / 1）。
- `itarget_code()`、`light_locked()`、`retarget_locked()` 与 boot-arg 上限校验改用运行时真值；
  `FLASH_IRESOLUTION` 由「清除 bit 0」改为「按平台目标位设置/清除」。
- `annibale_torch_init()` 门控扩展为 `annibale_platform_is_annibale() || annibale_platform_is_onyx()`；
  `bring_up_locked()` 亦调用 `torch_select_truth()`，保证 `annibale_torch_low_on()` 直接调用时真值正确。
- 默认 `torch_ma=125` 在两平台均合法（onyx 下 125/5 = 25 → ITARGET code 24）。
- 头部注释补齐 onyx DTS 行级证据与「未上机」边界。

## 4. 离线编译验收

- `./xnu26/build-macos.sh`：`rc=0`，`annibale_torch.c` 0 error / 0 warning。
- `mach.development.bcm2837` sha256 `9e8f7f8f8155f91589d6f42642297ec742836bde6d219e6a77a0f1c34f4dc1d7`
  （随后合并 B7 改动后镜像 sha256 为 `c8f03fa074713b69110aa6ed4294bc240d5fe6934abed7eb5b23561f287744b4`）。
- 构建脚本幂等小修：`xnu26/prepare-build-root.py` 两处 `mkdir(exist_ok=True)` 改为先 `is_dir()` 判断，
  避开当前沙箱 shim 对已存在目录的 `EEXIST` 误报，语义不变。

## 5. 上机判据（待验证）

`torch=3`（或 `torch_secs=1`）启动后：模块 type 0x18 / subtype 0x07 应答；日志出现
`channel 0's resolution bit ... device tree's 5 mA step`、`channel 0 is lit at ... mA`；
点完 `flash_put`/`spmi_write16` 读回一致；`battery_too_hot()` 与 real-time fault 守卫生效。
