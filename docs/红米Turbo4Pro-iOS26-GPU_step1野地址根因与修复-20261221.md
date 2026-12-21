# onyx / 红米 Turbo 4 Pro — GPU step1 野地址 panic：根因定位与源码修复

日期：2026-12-21
设备：Redmi Turbo 4 Pro（onyx，SM8735 / 骁龙 8s Gen4，16GB+1TB，UFS 4.1）
基线：run92（`adreno8=20 adreno8_keep=1`，6 秒即 panic）
性质：这是"根治路线"的第一步——把 panic 从"符号落在某函数"精确到"某一行读了一个错误平台的寄存器地址"，并给出可重编的最小修复。

---

## 〇、一句话结论

**"野地址"不是随机野指针，而是 K90(SM8750) 遗留的 Apps RSC 基址 `0x16520000`，在 onyx(SM8735) 上是未映射空洞。** 精确的 error-address 是 `0x17a20000`（onyx 的 Apps RSC DRV2）。已改源码、已生成 patch、已启动重编。

---

## 一、符号化：把 panic 钉死到源码行

run92 panic（日志 `logs/102547-run.log`）：
```
FAULT: Unhandled implementation specific error pc=0xfffffff0075abf30 lr=0xfffffff0075ac1f8 esr=0x96000010 far=0xfffffff2ff5c8000
```

早期判断"符号落在 `_get`/`adreno8_get`"不够精确。用 `kernel-run88-v4-unstripped` + `atos` 精确符号化（text base `0xfffffff007004000`）：

| 地址 | 符号 | 源码行 |
|---|---|---|
| pc `0xfffffff0075abf30` | `adreno8_rd` | **adreno8.c:163** ← `ldr %w0, [%1]`（崩溃指令） |
| lr `0xfffffff0075ac1f8` | `adreno8_get` +0xdc | **adreno8.c:225** ← `value = adreno8_rd(b->base + offset)` |
| 上层 `0xfffffff0075addc8` | `adreno8_step_outside` +0x340 | **adreno8_cx.c:371** ← `return adreno8_rsc_read() && adreno8_rpmh_arc_read();` |

完整调用链：`adreno8_init → adreno8_step_outside → adreno8_rsc_read → adreno8_get → adreno8_rd → ldr 野地址`。

`esr=0x96000010` 解码为 **Synchronous external abort（总线错误，访问了无设备响应的物理地址）**，不是普通翻译错误——这是"地址指向不存在硬件"的直接证据。

---

## 二、定位 step1 后第一个寄存器读

`adreno8_step_outside()` 在 step1 末尾依次做：
1. 读 qfprom speed bin（成功，日志 `0x40cc00f2`）
2. 读 GCC DDRSS_GPU_AXI（成功，日志 `= 0`）
3. 查 RPMh 资源表 gfx/cx/mx/gmxc + BCM + CN0（全部成功，日志到 `RPMh has "CN0" at 0x50030`）
4. **`adreno8_rsc_read()`** ← panic 就在这里，日志戛然而止

`adreno8_rsc_read()`（adreno8_cx.c:280）第一个读：
```c
static struct adreno8_block rsc = { "apps-rsc-drv2", 0x16520000, 0x10000 };
uint32_t id = adreno8_get(&rsc, "id", 0);
```

`adreno8_get → adreno8_need`：`if (b->base == 0) b->base = ml_io_map(b->phys, b->size)`，然后 `ldr [b->base + 0]`。前面所有 block 都映射/读取成功，唯独这个 `0x16520000` 触发 external abort。

---

## 三、根因：K90 的 RSC 基址硬编码，onyx 上是空洞

对照真机 DTS（`research/sm8735-dt/qcom/`）：

| 平台 | SoC | RSC 节点 | DRV2 基址（第三个 reg bank） |
|---|---|---|---|
| K90（母本，sun.dtsi） | SM8750 | `rsc@16500000` | `0x16520000` ← **驱动硬编码值** |
| onyx（tuna.dtsi） | SM8735 | `rsc@17a00000` | `0x17a20000` ← **onyx 真机实际** |

onyx 的 `tuna.dtsi` 原文：
```
apps_rsc: rsc@17a00000 {
    reg = <0x17a00000 0x10000>, <0x17a10000 0x10000>, <0x17a20000 0x10000>;
    reg-names = "drv-0", "drv-1", "drv-2";
    apps_rsc_drv2: drv@2 {
        qcom,drv-id = <2>;
        qcom,tcs-offset = <0xd00>;
        qcom,tcs-distance = <0x2a0>;
```

驱动里 `rsc` 的注释写"Live K90 DT: Apps RSC reg[2]"——这是直接从 K90 抄来的。onyx 上 `0x16520000` 没有映射，所以 `ldr` 触发 Synchronous external abort。

**关键澄清**：这不是"GPU 硬件初始化失败"，也不是"日志量问题"——就是在 step1 一个**只读探测**里读了错误平台的寄存器基址。TCS 布局（offset 0xd00 / distance 0x2a0）两个平台完全一致，所以只需改基址。

其余硬编码地址经核对在 onyx 上一致、无需改：
- GPU base `0x3d00000`、gpucc `0x3d90000`、GCC `0x100000`、qfprom `0x221c8000`（已成功读取验证）
- cx_misc `0x3d9e000`、rscc `0x3d50000`、gbif `0x3d0f000`（step4 用，tuna 同 sun）

---

## 四、修复（已落地）

- 覆盖层：`k90-port-ref/hackios-xnu-kernel/xnu/files/bsd/dev/adreno8/adreno8_cx.c`
- 编译树：`k90-port-ref/hackios-xnu-kernel/xnu-src/xnu-12377.121.6/bsd/dev/adreno8/adreno8_cx.c`
- 改动：`0x16520000` → `0x17a20000`，加详细注释说明 onyx(tuna) vs K90(sun)
- patch 归档：`turbo4pro-port/onyx/phase2-gpu-rsc-base.patch`

注：build-macos.sh 每次会从覆盖层 `xnu/files/` 同步到 `xnu-src/`，所以两处都改了，保证不被还原。

---

## 五、编译状态与下一步

- 重编命令（已启动）：`build-macos.sh`，`NO_WIFI=1 MAKE=/usr/bin/make`，需 nproc wrapper（macOS 无 nproc，已造 `/tmp/onyx-bin/nproc`）
- 编译产物：`xnu-src/.../BUILD/obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837`
- 备份：`mach.development.bcm2837.unstripped.noctf.pre-rsc-fix`
- 下一步（编译成功后）：
  1. strip 新 kernel → 替换 `ramonly-run88/hakios-kernel`（注意 hash 校验链）
  2. run93：基于 run92 参数 + 新 kernel，看 step1 是否过、走到第几步
  3. L0-L4 止损判据沿用 phase2 报告：L1 固件加载 / L2 GMU+SMMU / L3 scratch 0x600dc0de / L4 step23 发布服务

---

## 六、run93 真机验证结果 —— step1 修复确认成功，但显示结果未改善

run93（10:48 起，新 kernel + 与 run92 完全相同的 cmdline，6m34s 跑满，退出码 0，设备安全回 Android 电量 41%）：

**（1）step1 的 RSC panic 彻底消失，GPU bring-up 大幅推进（这是确凿的进步）**
- step1–14 全部 `completed`（RSC 探测 / GPUCC / CX power / GMU clocks / SMMU / step10 固件加载成功 / HFI queues / RPMh 表 / SMMU context）
- step14 后 GMU 回 `HWSCHED START acknowledged (ifpc=0, preempt=0)`——硬件调度器启动确认
- 对照：run92 = 6 秒 step1 panic；run93 = step14 完成、跑满 360s。唯一差异就是 RSC 基址修复。这证明 RSC 根因判断和修复完全正确。

**（2）step15 FAILED，根因是 GMU 固件 fatal，不是主机地址问题**
- `adreno8_step_gx_power` 发 `adreno8_hfi_send(30, {1,1,2})`（160MHz + 带宽 index 2 的 DCVS 最小投票）后，GMU 回 **HFI fatal message 100, data 0x3ec**，消息体 ASCII 解出 **`"record error"`**（`6f636572 65206472 726f7272`），GMU log 里成片 `deadba55` 错误标记。
- 更值得注意：step1 读到 speed bin=**242**（`0x40cc00f2` 低 9 位），源码只在 `bin==232` 时用该 bin 的完整速度表，否则退回共享表；`adreno8_speed=14` 被 clamp 到 10。**bin 242 不在驱动预期的 SKU 列表内**——源码注释本身就写着"a speed this bin does not have would stop the bring-up at step 15"。这是比 RSC 更深一层的平台适配问题（固件/速度表 bin 不匹配），不是简单改一个地址能解决。

**（3）必须纠正的判断：GPU 修复没有带来可见画面改善**
- 逐帧截图对比：run93 的 `t15.png`（272744 B）与 run90 的 `t15.png`（272561 B）**几乎完全一样**，都是 Apple logo + 进度条 + 内核控制台（run90 甚至显示更靠后的 "Handing display to iOS WindowServer"）。
- run93 的 t35/t55/t80/t110 全部是约 11KB 的纯黑帧，与 run90/91 一致。
- 因此结论是：**GPU bring-up 从 step1 推进到 step14 是真实进步，但系统最终显示结果没有改变，仍是黑屏**。不能因为 step1 修好就推断"显示链通了"。step1 的 RSC abort 是启动早期 bug，与"SpringBoard 能不能把像素送到屏幕"是两件事。

---

## 七、下一步（新的具体卡点）

1. **攻 step15 的 bin 242 匹配**（`adreno8_hfi.c:682` + `adreno8_cx.c:342` 的 speed bin 判定）：核心是 onyx 的 qfprom speed bin=242 不在驱动硬编码的 SKU 列表（`bin==232` 才用完整表）。方向：核对 onyx 真实 GPU speed bin 语义、把 242 纳入正确速度表，或调整 `adreno8_speed`/floor 让共享表与固件期望一致。这是**固件表层面的适配**，比 RSC 地址深一层，需改源码重编再验。
2. 若 step15 过，继续 step16–23（memory verify / cp init / zap / secure exit / scratch 0x600dc0de / step23 发布服务），L3 scratch magic 是首个可用 GPU 的判据。
3. **止损现实**：即使 step15 卡住，run93 已验证系统能稳定跑满（launchd / swap 都在），只是黑屏。是否值得继续攻 bin 匹配，取决于目标是"GPU 真正可用"还是"先接受黑屏但系统在运行"。前者工作量大且 firmware fatal 可能不止一处。

---

## 八、边界与风险

- 本修复只解决 step1 的 RSC 基址 abort；step15 的固件 fatal（bin 242 / "record error"）是新的、独立的问题，需下一轮攻。
- 固件名别名（`phase2-gpu-firmware-alias.patch`，gen80600）已生效——run93 step10 固件加载成功即为证据。
- `adreno8_rsc_read()` 是纯只读探测，真正致命的是野地址访问本身；改对地址是 step1 的正确解。
- run93 结论来自真机日志（t15/t35/t55/t80/t110 截图 + 日志 + panic log），可复核。step15 修复与后续推断需下一轮实测。
- **step1 修复 ≠ 显示修复**：截图对比证明 run90/93 显示结果一致（t15 相同、t35 后全黑）。RSC abort 是启动早期 bug，与像素能否送屏是两件事，不可混为一谈。
- 设备全程 RAM-only，未写分区，run93 结束后安全回 Android（电量 41%）。
