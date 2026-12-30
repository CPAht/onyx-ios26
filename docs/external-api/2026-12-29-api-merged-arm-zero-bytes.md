# 外部 API 分析：你在帮我分析一台手机（Redmi Turbo 4 Pro / onyx / SM8735 / Adreno 825）的 HackiOS(XNU) 移植问题。请只做只读分析，不要给泛泛建议，要落到具体代码行与具体最小补丁。

- 时间：2026-12-29 08:58:03
- 模型：`gpt-6.1-sol`（`https://api.hzapi.vip/v1/responses`，store=false，只读分析）
- 输入材料：
  - `/tmp/d37-mat/00-progress-merged-test.md`
  - `/tmp/d37-mat/01-audio-init.c`
  - `/tmp/d37-mat/02-bsd_init.c`
  - `/tmp/d37-mat/03-input-init.c`
  - `/tmp/d37-mat/04-fp_onyx.c`
  - `/tmp/d37-mat/05-sensors_i2c.inc`
  - `/tmp/d37-mat/06-sensors-init.c`
  - `/tmp/d37-mat/07-sensors_onyx.c`
  - `/tmp/d37-mat/08-modem-init.c`
  - `/tmp/d37-mat/09-aw8697-init.c`
- usage：`{"input_tokens": 27394, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0, "cache_write_tokens_details": {"ttl_30m_tokens": 0, "ttl_12h_tokens": 0}}, "output_tokens": 3911, "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 31305, "attribution": {"items": {"msg_0d3d2c92d859c2ee016b330553e75887d089087ceaa35fa797": {"input_tokens": 27166, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0, "content": [{"input_tokens": 27166, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0}]}, "msg_0d3d2c92d859c2ee016b33055470a087d0a1a81ff233145bb1": {"input_tokens": 2, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 3911, "content": [{"input_tokens": 2, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 3911}]}}, "request_fields": {"instructions": {"input_tokens": 226, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0}}}}`

---

## 结论

**已确认的故障边界**：三个可见 boot-arg 分别单独导致 USB 无设备；`diag36g` 在原 NUL 后追加 token 仍 PASS，而 NUL 前的单变量实验失败。证据支持“开关进入内核可见 boot-args 后触发问题”，不支持 cmdline 总长度或 repack 是原因。依据：`00-progress-merged-test.md` §6 的 diag36a/b/c/d/g 结果。

**尚未确认具体根因**：没有失败启动的串口、panic、看门狗或阶段日志，因而不能把任何一处 MMIO、bitbang 或线程路径说成已证实挂死点。代码只确认了 USB init 的相对顺序：`bsd_init.c` 先调用 `annibale_input_init()` 再调用 `annibale_audio_init()`（`02-bsd_init.c`）；FP init 在 input 内（`03-input-init.c`）；sensors 在 audio 内，modem 经 battery init（`01-audio-init.c`、`08-modem-init.c`）。这些路径均早于音频函数内的 `annibale_usb_debug_init()`。但该顺序**不能解释 modem 单开也失败**：按给出的顺序，modem init 在 USB init 之前，确实可能阻止 USB；若 modem 返回后才挂，USB 应已枚举，因此需用阶段日志判别。

以下行号以材料中的对应源码片段为准；未提供的函数体不推断其内部行为。

## 1. 按开关排序的风险位置

### 1) `sensors_onyx=1`：最高优先排查

**有代码依据的风险点**

1. `annibale_sensors_init()` 最终调用 `annibale_sensors_onyx_start()` 的调用点未出现在材料中，因此不能据此断言 start 的确切调用时机或同步方式。可确认的是 `annibale_sensors_onyx_start()` 内先 `ml_io_map()`，检查返回值是否为 0，然后同步执行 `onyx_probe_buses()` 和三类 bring-up（`07-sensors_onyx.c`，`annibale_sensors_onyx_start()`）。若映射返回非零但映射不适用于这些物理地址，后续寄存器访问仍可能出问题；这是**假设**，需 MMIO abort/panic 信息证实。
2. `onyx_probe_buses()` 会顺序扫描 5 个候选，每个候选最多探测 4 个 I²C 地址，之后还会探 SPI WHO_AM_I；bitbang 在本线程中同步运行（`07-sensors_onyx.c`，`onyx_probe_buses()`）。I²C SCL 高电平等待有最多 200 次迭代（`05-sensors_i2c.inc`，`od_i2c_scl_high()`），故这里有有限等待而非无限轮询；但扫描总时长、GPIO 状态与延迟成本仍未知。
3. bitbang 直接读写 TLMM 映射寄存器：`sns_reg_rd/wr()` 对 `base + offset` 进行 volatile 访问（`05-sensors_i2c.inc`）。引脚上限检查是 220，但**没有材料证据**显示对应 TLMM 资源映射长度、总线所有权或电气状态在该时刻已验证。探测还会改 GPIO 配置（`sns_tlmm_config_pin()`，同文件）。
4. 扫描结束后会写传感器寄存器：LSM6DSV SPI bring-up，以及 QMC/TSL I²C bring-up（`07-sensors_onyx.c`，`onyx_lsm_bring_up()`、`onyx_qmc_bring_up()`、`onyx_tsl_bring_up()`）。这是可能触发外设/MMIO 相关问题的具体阶段，但目前没有失败日志支持优先归因于这些写操作。

**没有代码证据支持的说法**

- “I²C/SPI 等待无超时”：I²C `od_i2c_scl_high()` 有有限循环；SPI 传输是固定长度位循环（`05-sensors_i2c.inc`、`07-sensors_onyx.c`）。
- “锁导致早期死锁”：材料中 `annibale_sensors_init()` 的基础状态锁有成对 lock/unlock；start 的具体调用上下文及其他锁状态不足以判定死锁（`06-sensors-init.c`）。
- “`PE_parse_boot_argn` 类型错误”：`sensors_onyx` 以 `uint32_t` 和 `sizeof(onyx_requested)` 解析（`06-sensors-init.c`），开关判断为 `== 1u`；材料没有反例或返回值异常日志。

**可证伪测量**：在 USB 前阶段 breadcrumbs 中记录 `sensors_init`、TLMM map 成功、probe start/end、每个候选 I²C/SPI probe 前后及 bring-up 前后。若最后一个 breadcrumb 是 probe 期间，再分别记录 candidate/pin/address；若 `sensors_start` 已完成而 USB 仍未初始化，则排除同步 probe 本身未返回这一假设。

### 2) `mesa_onyx=1 fp_onyx_log=1`：其次

**具体候选点**

- `annibale_fp_onyx_init()` 先分配锁组和 mutex，再 `ml_io_map(FP_TLMM_PHYS, FP_TLMM_SIZE)`；映射返回 0 会打印并返回，但锁组和 mutex 的返回值没有检查（`04-fp_onyx.c`，`annibale_fp_onyx_init()`）。这是材料里最直接的未检查分配结果风险：若分配失败，后续路径可能使用无效锁对象。它是否会发生未知，不能认定为根因。
- 映射成功后立即配置 GPIO130/131；`fp_gpio_cfg()` 和 `fp_gpio_irq_level()` 都做 volatile MMIO 访问（`04-fp_onyx.c`）。如果映射区域无效或访问触发同步外设异常，可能影响启动；没有日志或异常现场佐证。
- `fp_say()` 在中断未启用或输出被禁用时使用 `loader_log_line()`，否则 `printf()`（`04-fp_onyx.c`）。不能把“打印实现导致死锁”当作事实；只需用阶段日志观察是否停在打印附近。
- 该 init 没有显示的等待循环；`fp_wait_finger()` 的 sleep 仅在用户态 ioctl 路径执行，不是 init 阶段（`04-fp_onyx.c`）。

**可证伪测量**：在 `fp_onyx_init()` 入口、锁组分配后、mutex 分配后、TLMM map 前后、GPIO130 配置前后、GPIO131 配置前后、设备节点创建前后加 breadcrumb。最后一条若停在锁分配阶段，先看返回指针；若停在 TLMM/GPIO 阶段，需有 panic/MMIO fault 证据才继续归因硬件访问。

### 3) `modem=1`：其内部风险证据最少，但不是低优先级实验

材料给出的 modem init 在解析 boot-args、创建字符设备和同步 sysctl 后，若 `modem_boot_arg != 0` 就启动 `modem_worker_thread`，随后打印 initialized（`08-modem-init.c`，`annibale_modem_init()`）。**未提供** `modem_worker_thread()`、`modem_select_truth()`、相关内存/锁初始化及 remoteproc 访问代码；无法按要求逐项确认它们是否有无超时等待、未映射 MMIO 或锁问题。`modem=1` 的单变量失败由测试表支持，但具体故障位置仍未知。

**特别注意顺序**：`annibale_battery_init()` 内调用 modem（材料给出 `annibale_battery.c:1235`），而 `annibale_usb_debug_init()` 随后才运行（`01-audio-init.c`）。所以 modem init 期间的同步 panic/阻塞可以解释 USB 不枚举；worker 启动后异步挂死则不能仅凭“未看到 USB”认定，因为启动线程后主线程可能继续运行。阶段 breadcrumbs 能区分两种情况。

**可证伪测量**：分别记录 modem init 入口、boot-arg 解析完成、设备创建完成、`kernel_thread_start` 返回、initialized 打印、紧接着的 USB init 前后。若 USB 初始化完成 breadcrumb 出现，modem init 的同步路径未阻断 USB；接着应查 USB 控制器初始化和异步 worker 的 panic/CPU 卡死证据。

## 2. 最小、低风险的取证补丁

目标不是声称 USB 一定能工作，而是把 USB init 尽量移到可能失败的驱动之前，并让不能经 USB 输出的阶段仍留下 breadcrumb。**不要移动 auto-reboot 到最前面**：它由 delayed thread call 执行，改为更早 arm 仍只是时间计时，不保证 USB pump 已起来；若设置时间很短，还会减少采证窗口。当前调用在 `annibale_usb_debug_init()`、AW8697 init 之后（`01-audio-init.c`）。

### A. 先把 USB init 提到 `annibale_input_init()` 之前

`annibale_usb_debug_init_early()` 已在 `annibale_audio.c` 定义并导出；新树 `bsd_init.c` 没调用它，而旧树曾调用（`00-progress-merged-test.md` §6）。最小补丁是在 `bsd_init.c` 的 `annibale_input_init()` 前调用，并从 audio init 移除后续重复初始化。需在 `bsd_init.c` 增加与现有声明风格一致的函数声明（材料未给该文件现有 extern 区，放置位置须按源码实际结构确定）。

```diff
--- a/bsd/dev/bsd_init.c
+++ b/bsd/dev/bsd_init.c
@@
-       annibale_input_init();           /* /dev/annibale-touch */
+       annibale_usb_debug_init_early(); /* qcom-usb-debug=1; before optional drivers */
+       annibale_input_init();           /* /dev/annibale-touch */
```

```diff
--- a/bsd/dev/annibale_audio.c
+++ b/bsd/dev/annibale_audio.c
@@
-       annibale_usb_debug_init();        /* boot-arg qcom-usb-debug=1: USB CDC console */
```

这保持单次 init，且尽可能早于 FP、sensors、modem。**BootUI/Metal 风险：**USB 控制器更早取得控制权，可能与尚未完成的启动阶段或其他 USB 初始化发生时序交互；应只做 RAM-only 单变量测试，先确认无开关的 diag35 仍 PASS，再测三个开关。现有材料没有足够依据宣称此顺序对 BootUI/Metal 无影响。

### B. 加有界 breadcrumbs，不依赖 USB 已工作

直接在 `bsd_init.c` 的上述顺序点、`annibale_fp_onyx_init()`、`annibale_sensors_onyx_init()`/`annibale_sensors_onyx_start()`、`annibale_modem_init()` 的边界前后打印唯一短标记，例如：

```c
printf("diag37: fp enter\n");
/* 原有调用 */
printf("diag37: fp exit\n");
```

建议位置：

- `03-input-init.c`：`annibale_fp_onyx_init()` 调用前后。
- `04-fp_onyx.c`：TLMM map 前后、两次 GPIO 配置前后、设备节点创建前后。
- `01-audio-init.c`：sensors、battery/modem、USB init 各自调用前后。
- `07-sensors_onyx.c`：`onyx_probe_buses()` 前后；I²C/SPI bring-up 前后。
- `08-modem-init.c`：`kernel_thread_start()` 前后及其返回码；若已有 return path，也加退出 breadcrumb。

**限流要求**：每处只打印一次，禁止把 breadcrumb 放在 bitbang 每一位或紧密轮询内。对候选扫描最多逐 candidate 打印一次，并包含 `SE` 编号；材料中 `onyx_say()` 会在早期路径转发到 `loader_log_line()`（`07-sensors_onyx.c`），可复用现有输出机制。该证据可能在 USB 建立前无法经 USB 取得；还需确认 loader/kprintf 日志的实际捕获通道，不能保证日志一定保存。

### C. 暂不加看门狗或“自动重启兜底”

当前材料没有受支持的 watchdog API、硬件语义或可安全复用的调用路径。新增看门狗/重启可能改变启动行为并覆盖现场，属于高风险且未经证据支持。已存在 `annibale_auto_reboot_arm()` 的 boot-arg timer（`01-audio-init.c`），但它只在音频 init 后运行；若把 USB 提前后还没到 audio init，timer 仍不能覆盖此前的阻塞。建议本轮保留其位置，只在 USB 已确认正常后设置适当的 `annibale_auto_reboot=N` 作为结束采集的手段，不把它当故障保护机制。

## 3. 补采顺序与判读

需要继续**逐个单开关**补采，不要先合并：

1. 无新增开关：先验证 USB 前移补丁本身仍可枚举，且 BootUI/Metal 判据不退化。
2. `sensors_onyx=1`：同时记录 probe 分阶段 breadcrumbs。
3. `mesa_onyx=1 fp_onyx_log=1`：记录锁、map、GPIO、节点创建阶段。
4. `modem=1`：记录 init 到 worker-start 返回及 USB init 前后。
5. 最后才做三者合并；此时有单项阶段证据可定位交互问题。

如果提前 USB 后仍 0 字节，不能直接推断“kernel 根本没起来”：当前 USB CDC 可能没有被成功初始化、枚举也可能在其他早期故障前就未发生。按同一镜像/同一 cmdline 对照：

- 检查串口或 loader/boot log 是否出现最早的 `bsd_init` / breadcrumb；现有 `fp_say()`、`onyx_say()` 在特定条件下调用 `loader_log_line()`（`04-fp_onyx.c`、`07-sensors_onyx.c`），但材料没有证明 loader 一定保留或暴露这些日志。
- 检查 USB 主机侧是否出现任何枚举阶段（而不只看 CDC 设备节点）；这能区分“USB 控制器未启动/未枚举”与“CDC console 不工作”。
- 若没有任何内核入口证据，再查 loader 是否装载了预期 kernel、boot-args 实际字节/可见 NUL、镜像条目/校验及转移执行记录。现有 diag36g 对照已削弱“打包流程”解释，但不能替代失败镜像的加载/执行日志（`00-progress-merged-test.md` §6）。

## 4. 证据强度与风险排序

| 排序 | 结论/措施 | 证据强度 | 主要风险 |
|---|---|---|---|
| 1 | 将单次 USB init 前移到 input init 前；补每个 init 的前后 breadcrumb | USB 与三个 init 的代码顺序有证据；能否恢复枚举是待测 | USB ownership 时序改变，需先无开关 A/B；可能影响 BootUI/Metal 启动时序 |
| 2 | sensors 首查 TLMM map、同步 bus probe 与 bitbang 候选阶段 | 这些调用确实存在，`od_i2c_scl_high()` 有有限循环 | 不再额外写硬件，只增加日志；仍需确认早期日志可回收 |
| 3 | FP 首查 lock allocation、map 和 GPIO 配置阶段 | init 代码路径直接显示这些步骤；分配返回值未检查 | 加返回值检查会改变失败路径，建议第一轮只记录并在下一轮证实后再修 |
| 4 | modem 首查 worker start 边界与 USB 前后阶段 | init 顺序有证据，worker 内部材料缺失 | 不能据此给 modem worker 提具体修复 |
| 5 | 不加推测性 MMIO 改写、无界等待/锁修补或 watchdog | 证据不足 | 过早更改硬件访问可能破坏现有 BootUI/Metal 基线 |

**当前能确认的根因只有“各自可见 boot-arg 与启动失败相关”，不能确认某个具体 MMIO、锁、解析类型或 modem worker 是根因。**下一轮应先用 USB 前移加阶段 breadcrumbs 找到最后一个已完成阶段，再针对该阶段提出最小行为改动；在拿到该证据之前，不建议添加传感器超时改写、GPIO/TLMM 值修改、锁策略调整或 modem remoteproc 写入。
