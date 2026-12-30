# 外部 API 分析：你是资深 XNU / ARM64 内核移植专家，正在协助 onyx（Redmi Turbo 4 Pro, SM8735 / Adreno 825）HackiOS XNU 移植。请看材料里的证据和源码，回答下面 4 个问题。要求给出严格推理，

- 时间：2026-12-29 09:59:13
- 模型：`gpt-6.1-sol`（`https://api.hzapi.vip/v1/responses`，store=false，只读分析）
- 输入材料：
  - `/tmp/d38-mat/00-evidence.md`
  - `/tmp/d38-mat/annibale_audio_init.c.txt`
  - `/tmp/d38-mat/annibale_battery_init.c.txt`
  - `/tmp/d38-mat/annibale_modem_init.c.txt`
  - `/tmp/d38-mat/annibale_sensors_i2c.inc`
  - `/tmp/d38-mat/annibale_sensors_onyx.c`
  - `/tmp/d38-mat/annibale_sensors_thread_and_init.c.txt`
  - `/tmp/d38-mat/diag37j-full-log.txt`
  - `/tmp/d38-mat/diag37j-log-tail.txt`
- usage：`{"input_tokens": 20579, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0, "cache_write_tokens_details": {"ttl_30m_tokens": 0, "ttl_12h_tokens": 0}}, "output_tokens": 4500, "output_tokens_details": {"reasoning_tokens": 309}, "total_tokens": 25079, "attribution": {"items": {"msg_08815e9d5178a8d8016b33139f13d487d0b3c13c29baa9e81e": {"input_tokens": 20351, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0, "content": [{"input_tokens": 20351, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0}]}, "msg_08815e9d5178a8d8016b3313a5293887d0b8eb82c82cf0f75f": {"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 4191, "content": [{"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 4191}]}, "rs_08815e9d5178a8d8016b33139f94b887d0b19862af49fa8b73": {"input_tokens": 2, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 309}}, "request_fields": {"instructions": {"input_tokens": 226, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0}}}}`

---

## 先说明引用范围

所给材料没有源码行号，因此我不会补造行号。下面用**文件名、函数名和可检索的代码语句/字段**定位证据；若要满足逐行 review，请提供带行号的源码或完整仓库版本。

## 1) diag37j 复位：根因排序与可区分实验

**已确认的事实**：日志在 `annibale-audio: sensors_onyx_init done` 结束；正常相邻路径中的下一条 `annibale-audio: battery_init enter` 不见了；`annibale_sensors_onyx_start()` 的首条 `onyx-sensors: start enter` 也不见了；设备后来回到 Android，检查的 darwin_nvram panic 区没有新记录。证据见 `00-evidence.md` 的 diag37j 段及 `diag37j-full-log.txt` 尾部。这里能确认“执行/输出链在此附近中断”，**不能仅凭现有记录确认发生了 panic、看门狗复位或某个具体硬件写入**。

| 排名 | 假设 | 与现有证据相符/相悖 | 区分实验 |
|---|---|---|---|
| **1：c / e：`annibale_sensors_init()` 到 `kernel_thread_start()` 的同步初始化或线程启动路径影响了主线程** | `annibale_sensors_onyx_init()` 在 `annibale_audio_init()` 中同步调用；`annibale_sensors_init()` 会先设 `initialized`、锁传感器状态、创建 `/dev/annibale-sensors`，再调用 `kernel_thread_start(sensors_thread, ...)`。这些都发生在外层 `sensors_onyx_init done` 与 `battery_init enter` 之间（`annibale_sensors_thread_and_init.c.txt`，`annibale_sensors_init()`；`annibale_audio_init.c.txt`，相邻调用顺序）。所以主线程停在这一段或返回路径上，与缺少 `battery_init enter` 最直接吻合。**但证据不能将它再细分成 devfs、锁或 thread-start 哪一项。** | 在 `annibale_sensors_init()` 中对 `cdevsw_add`、`devfs_make_node`、`kernel_thread_start` 调用前后分别写**持久日志**；另做两个独立开关实验：只建节点不启动线程、只启动一个不访问 MMIO 的空线程。记录 `kernel_thread_start` 返回值及主线程是否到达 `battery_init enter`。 |
| **2：b：USB CDC 丢批，实际执行进度超过最后一行** | USB CDC 在 reset 前没有 flush 的证据；源码日志由 `printf`/`loader_log_line` 分路径输出（`annibale_sensors_onyx.c.txt`，`onyx_say()`）。因此“最后一条 USB 记录不等于最后执行的语句”是合理可能。但它单独不能解释复位原因，只会改变日志对执行位置的约束。 | 在关键边界同时使用 `loader_log_line`/持久标记，并以外部时间戳或 GPIO/可读持久计数记录；逐步比较 CDC 缺行与持久记录。不要仅靠在每条 `printf` 后短延时推断 flush 成功。 |
| **3：a：传感器线程在 `annibale_sensors_onyx_start()` 首条 `printf` 之前/之中出问题** | 线程是在 `annibale_sensors_init()` 中创建；线程分支首先调用 `annibale_sensors_onyx_start()`，其第一条语句是 `printf("onyx-sensors: start enter\n")`（两个相应源码片段）。线程可能在首次可见 breadcrumb 前异常，也可能与主线程并发。若只是线程阻塞而非全局复位/破坏，通常不能说明为何主线程的下一条 `battery_init enter` 也缺失；但输出丢失或全局 panic/reset 能解释。 | 在线程第一条语句前放一个极简持久标记，并在 `kernel_thread_start` 返回后由主线程立即写另一个标记；再把线程主体替换为空循环/退出版本。若空线程也复位，优先查创建/调度路径；若仅加入硬件工作后复位，定位到后续步骤。 |
| **4：d：TLMM stride/eGPIO 位布局错误** | `sns_tlmm_config_pin()` 的 `pin * 0x1000`、`cur` 位 11/写 bit 12 逻辑确实值得验证（`annibale_sensors_i2c.inc`，该函数）。但**它不可能解释“首条 start breadcrumb 之前已经走到 TLMM 写入”**：该函数在 `annibale_sensors_onyx_start()` 之后才可能由 probe 调用，而 start 的第一条语句是 printf。若首条 printf 只是 CDC 丢失，则此假设仍可能；现有日志没有 TLMM 写入证据。 | 先运行只映射 TLMM、只读候选配置、完全不写 pin 的模式；持久记录每个 pin 的物理地址和读值。确认写入前，再用已知安全、非关键 pin 做单点、可回滚验证；不要拿 GPIO 表或 SM8750 经验代替 SM8735 的实测布局。 |
| **5：其他，包括启动期线程/SMP/日志或未记录的 reset 路径** | 设备回 Android、没有新 panic 区记录，只能说明没有观察到该 panic 记录；材料明确指出 reset 可能未走 `loader_panic_log()` 或 UFS 写入未发生（`00-evidence.md`）。这使“非 panic reset/日志未持久化”仍开放，但没有足够证据指定看门狗、PMIC 或软件原因。 | 增加 reset-cause 读数/持久记录（如果该平台已有经过验证的接口），并记录线程 CPU/调度状态；同时在不启用传感器硬件的情况下重复启动，以区分启动期线程路径与 pin 操作。 |

**结论**：目前最稳妥的首要排查点是 **`annibale_sensors_init()` 的同步尾段与线程启动边界**，而不是直接断言 TLMM 布局导致 PMIC/SoC 复位。缺少 `start enter` 使“线程已进入并执行了 TLMM”尚未成立；缺少 `battery_init enter` 又使“仅传感器线程局部挂死、主线程继续正常”不够吻合。CDC 丢批是必须保留的解释。

## 2) 早期线程与 GPIO/I²C/SPI 风险审查

### 代码可直接确认的问题/风险

1. **`ONYX_GPIO_INVALID` 的 SPI 防护是有效的，但依赖调用顺序。**  
   `onyx_se_pins_free(c, true)` 把四个 SPI pin 放入 `pins[4]`，并在 `pin == ONYX_GPIO_INVALID || pin >= 220` 时返回 false（`annibale_sensors_onyx.c.txt`，`onyx_se_pins_free()`）。因此 SE9 的 `spi_clk_gpio/spi_cs_gpio=INVALID` 会在 SPI probe 中被跳过；SPI 读写函数本身没有 INVALID 检查。建议低风险地在 `onyx_spi_read_reg/write_reg/read_burst` 入口再加防御性检查，或把它们设为只接受已验证 candidate 的私有调用路径；更重要的是不要去掉 probe 前的 `onyx_se_pins_free(c, true)`。  
   `od_i2c_ack_probe()` 只传 `sda_gpio/scl_gpio`，而 I²C ownership 检查用 `want_spi=false`、只检查前两个 pin；这与 SE9 的 I²C 两 pin 不为 INVALID 相符。

2. **候选 I²C 扫描会实际驱动 GPIO，不是纯只读 probe。**  
   对每个通过 `onyx_se_pins_free(c, false)` 的 candidate，`onyx_probe_buses()` 会对四个地址逐个执行 `od_i2c_ack_probe()`；该函数走 `od_i2c_start`、`od_i2c_tx_byte`、`od_i2c_stop`，而这些调用会通过 `sns_tlmm_config_pin()` 改配置和输出（两份 sensors 源码）。因此“AP DT disabled”并不能从给定材料推出这些 pad/线路在当前启动时刻一定空闲。一个未连接的候选一般会被 NACK/时钟失败路径处理，但它仍然会经历 GPIO 配置写入。最安全的首轮实验是**每个候选只读 pin func 并记录，不做 ACK probe**，再按单候选放开。

3. **probe 对 5 个 candidate 逐一执行，不只访问目标传感器总线。**  
   `ONYX_SE_COUNT` 为 5；I²C probe 每个候选尝试 `QMC/TSL/SIP/SAR` 四个地址，之后 SPI probe 再扫描候选（`onyx_probe_buses()`）。代码没有显式启动或 clock QUP SE；它用的是 TLMM GPIO bitbang。这能支持“未 clock 的 SE 控制器未被直接访问”的判断，**但不能据此保证这些 pin 复用/电气状态不会被干扰**。验证办法是单 candidate、只读、再单 candidate ACK 的分阶段实验，并记录进入/退出前后的 TLMM 配置值。

4. **TLMM 物理映射与寄存器布局是实测缺口，不是已确认 bug。**  
   代码映射 `0x0f100000`、`0x00100000`，随后按 `pin * 0x1000` 读配置/IO；`sns_tlmm_config_pin()` 将 `cur & bit11` 映射成写 bit12。材料没有给出 SM8735 TLMM 物理映射、stride 或 eGPIO 位的寄存器实测/权威来源，所以不能断言这套布局正确或错误。`pin >= 220` 只挡住范围外编号，不能验证映射长度、地址归属或寄存器语义。应先通过只读实验验证 `ml_io_map` 成功、多个已知 pin 的偏移/读值及安全写回行为；在此之前不建议更改 stride 或位域。

5. **`onyx_pin_cfg()`/`onyx_pin_func()` 只读 func 字段，但有重复读取与强制绕过风险。**  
   `onyx_pin_cfg()` 在 base 为 0 或 pin>=220 时返回 0，否则读 `pin * 0x1000`；`onyx_pin_func()` 取 bits `[5:2]`。`onyx_se_pins_free()` 对同一 pin 在诊断语句里会再次调用 `onyx_pin_func()`。这本身不是确定性内存错误，但读值可能变化，日志值未必等于触发分支的那次读值。低风险改动是每 pin 只读一次、缓存 `func`，用于判定和日志；保持 `sensors_onyx_force_probe=1` 只作显式实验开关，并在启用时清晰记录。还要注意该 func 检查本身并不能证明 GPIO 没有被其他用途占用。

6. **`delay_for_interval()` 是早期线程中的忙等/延时风险点，但证据不足以判定 SMP 不安全。**  
   I²C bitbang 每位都有微秒级 delay；SCL 拉高最多循环 200 次（`annibale_sensors_i2c.inc`，`od_i2c_scl_high()`）。SPI 每个边沿约 2 微秒（`onyx_spi_clk()`、`onyx_spi_cs()`）。材料没有给出该 XNU 版本中 `delay_for_interval()` 的早期线程语义、是否依赖定时器/CPU 状态，故只能标为启动期可用性假设。可先用一个不碰 MMIO、仅分阶段 delay 的线程测量其是否能返回；再测量 probe 总耗时和目标 CPU 调度，不要将延时“加大”当作已验证的修复。

### 低风险、确定可做的防御改动

- `onyx_probe_buses()`：每个 candidate 开始/结束记录 candidate 名称、SDA/SCL、两个 pin 的缓存 func 值、是否获准 probe；**先加只读模式 boot-arg**，可完全跳过 `od_i2c_ack_probe()` 和 SPI 读写。
- `onyx_spi_*`：入口检查 `c != NULL`，并拒绝任一 SPI pin 为 `ONYX_GPIO_INVALID` 或 `>=220`；这属于防御，不改变正常候选行为。
- `onyx_se_pins_free()`：缓存 pin func，避免判定与日志二次读值不一致。
- 不建议现在修改 `0x1000` stride、eGPIO bit、或新增 GCC clock 写入：现有材料没有足以支撑这些硬件写入的证据。

## 3) diag38 最小侵入观测方案

目标是把“主线程初始化、线程调度、MMIO 映射、pin probe、芯片初始化、poll”分开；记录应尽量**在动作前后成对**，而不是只在整个阶段后打印。

### A. `annibale_sensors_init()`：先定位外层同步边界

在 `annibale_sensors_thread_and_init.c.txt` 的 `annibale_sensors_init()` 增加阶段标记：

1. 入口，打印 `onyx_sensors_mode`、`initialized` 的旧值/新值。
2. `cdevsw_add` 前后，记录返回的 `major`。
3. `devfs_make_node` 前后，记录成功/失败。
4. `kernel_thread_start` 前后，记录调用前、返回的 `kern_return_t`；成功才 `thread_deallocate`，并另打一条完成标记。
5. `sensors_thread()` 第一条语句打 `thread entry`；在调用 `annibale_sensors_onyx_start()` 前后打标记。

若日志的最后边界仍是 USB CDC，关键阶段另写入 loader 可保留的日志路径；不要假设普通 `printf` 在 reset 前已经发送完。

### B. `annibale_sensors_onyx_start()`：每个危险操作前后

在 `annibale_sensors_onyx.c.txt`：

1. `start enter`（保留现有首条 printf）。
2. `ml_io_map` 前后，记录物理地址、长度、返回 base；map 后**只读一个已选安全 pin**的配置，别立刻写。
3. `PE_parse_boot_argn` 前后，记录 `sensors_onyx_force_probe`。
4. `onyx_probe_buses()` 前后。
5. `onyx_lsm_bring_up()`、`onyx_qmc_bring_up()`、`onyx_tsl_bring_up()`各自前后记录。每个函数内部若需细分，至少在首个寄存器访问之前和最后一次写之后记录；避免每个 bitbang 边沿都打印。
6. 线程进入第一次 poll：在首次 `annibale_sensors_onyx_poll()` 前后打印一次；之后只每隔若干 poll 输出一个计数/耗时，防止日志本身拖慢 bitbang。

### C. `onyx_probe_buses()`：候选级、结果级

每个 candidate 记录：

- `candidate begin`、`onyx_se_pins_free(..., false)` 结果；
- I²C 四个地址的 ACK/NACK 结果（不要仅记录 ACK）；
- 目标 ID 读取成功/失败与 ID 值；
- I²C pin release 后完成；
- SPI ownership 判定结果；若通过，再记录 WHO_AM_I；
- 每个 candidate 的总耗时和最终绑定状态。

第一轮诊断建议加 `sensors_onyx_probe_readonly=1`：记录候选/func，但跳过所有会改 pin 或发总线波形的 probe。然后才逐个 candidate 打开 bitbang。这样能检验“遍历未 clock 的候选 SE 导致异常”而不靠猜测。

### D. `printf` 后是否 delay

**不建议在每条 `printf` 后都加 delay**，也不建议把它当作 USB flush 证明。若线程调度本身是疑点，可做一个受 boot-arg 控制的实验性 `delay_for_interval(1000, NSEC_PER_MSEC)`：放在**线程入口、任何 MMIO/引脚写入之前**，并打印 delay 前后标记。它能给主线程/USB CDC 一段观察窗口，也能测试这段 delay 是否返回；但不能证明 CDC 已经 flush。每条步骤日志后的 delay 会改变并发时序、增加复位窗口，且可能掩盖竞态，建议仅作为单独 A/B 模式，不作为默认修复。

### E. 延迟到 launchd 后启动

值得提供**独立诊断模式**，但不能据此声称早期线程竞态已证实。推荐两个 boot-arg 模式：

- `sensors_onyx_start=early`：现有行为，保留兼容基线。
- `sensors_onyx_start=deferred`：早期只创建 device/sysctl，不映射 TLMM、不启动传感器 worker；由 launchd 启动的 helper 通过新增的、受权限限制的 ioctl 明确触发一次 start。

需要在 driver 侧实现“一次性状态机”（未启动/启动中/已启动/失败），并防止重复触发和并发 probe；原来的 `sensors_onyx=1` 仍负责启用驱动。这样可区分“早期运行时序”与“GPIO/总线硬件访问”。**风险**：用户态服务未启动时无真实传感器数据；若 ioctl 能被普通进程触发则可能重复访问硬件，需限制权限和状态转换。它会改变传感器首次可用时间，可能影响 BootUI/早期输入消费者；建议默认不改、诊断时单独启用，并让现有注入路径继续可用。

## 4) onyx modem 初始化评估

### 已确认与未知

- **
