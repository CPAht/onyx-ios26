# 外部 API 分析：请只读分析，给出可证伪的判断和具体下一步实验/补丁，不要泛泛建议。完整背景见材料 00-new-facts.md。

- 时间：2026-12-29 09:16:16
- 模型：`gpt-6.1-sol`（`https://api.hzapi.vip/v1/responses`，store=false，只读分析）
- 输入材料：
  - `/tmp/d37b-mat/00-new-facts.md`
  - `/tmp/d37b-mat/01-bsd_init.c`
  - `/tmp/d37b-mat/02-audio.c`
  - `/tmp/d37b-mat/03-input.c`
  - `/tmp/d37b-mat/04-qcom_usb_init.c`
  - `/tmp/d37b-mat/05-net_init.c`
  - `/tmp/d37b-mat/06-lx_wifi_mac.c`
- usage：`{"input_tokens": 7756, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0, "cache_write_tokens_details": {"ttl_30m_tokens": 0, "ttl_12h_tokens": 0}}, "output_tokens": 3717, "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 11473, "attribution": {"items": {"msg_0a97101845ff2cdf016b33099d2d2087d0b93a600be51d0a64": {"input_tokens": 7528, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0, "content": [{"input_tokens": 7528, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0}]}, "msg_0a97101845ff2cdf016b33099e815087d0b86b97f446cbe45e": {"input_tokens": 2, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 3717, "content": [{"input_tokens": 2, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 3717}]}}, "request_fields": {"instructions": {"input_tokens": 226, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0}}}}`

---

以下判断只基于所给材料。材料没有提供 `PE_parse_boot_argn` 的实现、`annibale_usb_debug_init_early()` 实际上机后的 `console=` 数值、DWC3 pump 实现/调用链，或失败启动的 kernel log；因此不能把“内核挂死”“参数解析错误”或“USB 枚举停滞”确认为根因。

## A. 假设排序

| 排名 | 假设 | 证据判断 | 可证伪测量 |
|---|---|---|---|
| 1 | **(b) 无 NUL／可见 cmdline 尾部导致解析或启动路径异常** | 目前最强的差异线索：所有列出的 PASS 都在第 638 字节有 NUL；所有 0 字节失败样本都把 `wifi_mac` 移到 NUL 前且无 NUL。diag37 与 diag37a 又是在同一内核上对照，仍同时改变了 NUL 和 `wifi_mac` 可见性（`00-new-facts.md`“结果”“关键新发现”）。但尚不能区分是 NUL 本身、较长的可见参数串、`wifi_mac`，还是这些样本里同时变化的开关。`mkpayload.py` 的长度分支不是当前解释：材料称 665–714 B 均低于 849 B 门槛（`00-new-facts.md`“关键新发现”）。 | 用 diag37e 和下面的最小对照拆开 NUL 与 `wifi_mac` 可见性；并读取 loader 交给内核的 cmdline 原始字节、长度，确认没有额外截断或改写。 |
| 2 | **(c) 开关启用后的路径阻塞；USB 初始化完成不等于 host 已枚举／输出已发送** | diag37 PASS 只能证明保留 NUL 的基线能捕获 USB 输出、且提前初始化没有明显回归；不能证明加开关后 USB 已完成枚举。`bsd_init.c` 在 early USB init 后先调用 `annibale_input_init()`，再调用 `annibale_audio_init()`（`01-bsd_init.c:1035-1037`）；`annibale_net_init()` 位于 input init 末尾（`03-input.c:491-496`）。若后续某处停住，host 是否仍能看到设备取决于 USB 状态推进/发送机制；现有材料不足以确认其 pump 由哪个线程推进。 | 在 early init 返回时、input/audio 各阶段入口/出口分别记录本地状态；同时在 host 侧记录 USB 设备枚举事件，而不只看日志文件字节。对照“只启用开关但保留 NUL”和“可见参数相同但开关设 0”。 |
| 3 | **(a) 可见 `wifi_mac` 触发早期 Wi-Fi 路径挂死／panic** | 可能性低于 (b)/(c)。已知唯一消费点是 `annibale_wifi_radio_address()` 的 `PE_parse_boot_arg_str("wifi_mac", ...)`（`06-lx_wifi_mac.c:104-114`）；但给出的 `annibale_net_init()` 只显示 `net_trace`、`net_names` 解析并调用 stub/virtio net init（`05-net_init.c:886-893`），没有证据证明它同步触碰 Wi-Fi 或 `annibale_lx`。`annibale_net_init()` 确实在 early USB init 之后的 input init 中（`01-bsd_init.c:1035-1037`、`03-input.c:495`），但时间顺序本身不能证明它走到 Wi-Fi。 | 只改变 `wifi_mac` 可见性、保持其余字节和开关不变；另在 `annibale_net_init()` 入口/出口及 `annibale_wifi_radio_address()` 入口加可观察 breadcrumb。若失败样本已记录 net init 完成且 Wi-Fi 地址函数未进入，则该路径解释被明显削弱。 |
| 4 | **(d) 其他，例如 cmdline 其他字节/解析边界、启动阶段并发或设备状态差异** | 不能排除。现有 PASS/FAIL 列表没有足够正交对照。`qcom_usb_debug_init()` 中 `acquire()` 失败会记录拒绝状态并返回（`04-qcom_usb_init.c:961-976`）；但材料没有给出失败启动时的 `console=`/状态报告，所以也不能判定 early init 是否真的成功。 | 在 early init 紧接着记录 `qcom_usb_debug_console_active()` 和 `qcom_usb_debug_report()`；同时保留原始 cmdline 字节与 host USB 枚举时间线。 |

### 对 `wifi_mac` 的具体判断

现有证据**不支持**“`annibale_net_init()` 必然同步触碰 Wi-Fi/`annibale_lx`”。可见实现只调用 `annibale_net_stub_init()` 和 `annibale_virtio_net_init()`（`05-net_init.c:886-893`）；Wi-Fi 地址解析函数虽存在，但材料没有提供其调用者。它与 `annibale_net_init()` 的关系目前只能标为**未证实**，不能据此把 `wifi_mac` 判为根因。

## B. 若 (c) 成立：同步等待与 pump 的补丁建议

**不建议先在 `bsd_init.c` 里直接加 `qcom_usb_debug_control_pump()` 轮询。**现有材料只明确表明 control thread 通过 `cpu_xcall(qcom_usb_debug_boot_cpu(), ...)` 在 boot CPU 上调用 control pump（`02-audio.c:417-436`），并注释说明 pump 的 `acquire()` 只在 boot CPU 成功（`02-audio.c:423-425`）。它没有给出普通 console DWC3 pump 的符号或调用约束；也没有证明在 `bsd_init.c` 调用 xcall 时中断、调度器和目标 CPU 状态都适合。凭空加直接 pump 或假设某个 pump 名称，既不可保证可编译，也可能破坏 USB ownership。

**低风险第一步：先测量，不主动写 USB 寄存器，也不手动 pump。**在 `annibale_usb_debug_init()` 的 `qcom_usb_debug_init()` 返回后、`qcom_usb_debug_report()` 前后增加有限诊断记录；再在 `annibale_usb_debug_init_early()` 返回前输出一个带序号的 breadcrumb。入口处已经有 `qcom_usb_debug_console_active()` 和 `qcom_usb_debug_report()`（`02-audio.c:508-510`）。这能区分“early init 没成功”和“init 成功但后续执行/host 可见性有问题”。

**只有在确认 console active、且证明确有已缓冲但未被 host 读走的输出时**，再做有界等待实验；建议把等待放在 `bsd_init.c:1035` 的 early init 调用之后、`annibale_input_init()` 之前。先只等待 `qcom_usb_debug_console_active()`，每次只读状态；不要在该循环里调用未经证实的 DWC3/control pump。可用如下补丁骨架，但需先确认该编译单元已有 `absolutetime_to_nanoseconds()`、`mach_absolute_time()`、`clock_interval_to_deadline()` 等可用声明，以及相应计时头文件：

```c
annibale_usb_debug_init_early();

{
    const uint64_t deadline = /* now + 2 seconds, using kernel timebase */;
    unsigned int samples = 0;

    while (!qcom_usb_debug_console_active() &&
           /* now < deadline */) {
        if ((++samples & 0x3ffu) == 0) {
            /* 仅记录一次阶段/计数；避免循环内高频 printf */
        }
        __asm__ volatile("yield" ::: "memory");
    }

    /* 记录 active、samples、是否超时；不 panic、不写硬件、不无限等 */
}

annibale_input_init();
```

这个骨架**不是可直接提交的可编译补丁**：所给材料未提供目标文件中的时间 API/头文件，也未提供 console-active 的内存同步语义。若要“让 host 读到已缓冲输出”，更不能只凭 `active` 状态推断已发送或已被读走；还需在 USB 实现中找到发送队列/完成状态及合法的 pump 调用路径。材料目前不足以给出安全、可编译的 pump 补丁。

风险：在 `bsd_init.c` 上增加轮询可能延迟 input/audio init；若循环中 `printf`，而 USB 尚未工作，可能阻塞或污染测量。BootUI 风险来自延迟或停在等待阶段；因此先用很短的有界状态轮询、无强制 panic/reboot、且只读状态。不要把 control channel 的 pump 直接移植到普通 console：其 boot-CPU 限制有证据（`02-audio.c:423-425`），但中断状态及同步调用条件没有证据。

## C. 下一步实验顺序与判定表

先确保每次实验使用同一 diag37 内核、同一启动流程；每次记录**完整 cmdline 原始字节**、host 是否出现 `/dev/cu.usbmodem*`、设备枚举时间、首字节时间和捕获字节数。不要只记录“PASS/0 字节”。

1. **diag37e**：只把原 NUL 替换为空格，且不加开关。它使原本 NUL 后的 `wifi_mac` 可见、并保留其余基线参数。它能检验“仅取消 NUL 是否足以失败”，但不能单独判定是空格、可见尾部、`wifi_mac` 还是缺少终止 NUL。
2. **无开关、NUL 保留、只把 `wifi_mac` 放到 NUL 前**：其余参数、长度尽量对齐。若该版本 PASS，反对“可见 `wifi_mac` 单独足以失败”；若 FAIL，则支持可见参数尾部相关，但仍需排除排列/解析差异。
3. **无开关、NUL 保留、在 NUL 后追加 `sensors_onyx=1`**：按已知解析语义它应不可见；同时可验证字节追加本身是否影响 loader。材料显示 diag36g 在 NUL 后追加 `probe=0` 仍 PASS（`00-new-facts.md`），但该结果不能直接代表 `sensors_onyx`。
4. **`sensors_onyx=1`、保留 NUL、`wifi_mac` 留在 NUL 后**：这是分离 sensors 与“无 NUL/可见 wifi_mac”的关键对照。若失败，(c) 或其他 sensors 路径上升；若通过，diag37a 的失败更偏向 NUL/可见尾部组合。
5. **diag36a 字节布局中仅将 `sensors_onyx=1` 改为 `sensors_onyx=0`，仍无 NUL、`wifi_mac` 可见**：这是“同布局、关掉该开关”的最小配对，能判定该开关是否为必要条件；不能单独判定无 NUL 是否有害。
6. 若前述结果指向开关，再逐个对 `mesa_onyx`、`fp_onyx_log`、`modem` 做同样的开/关成对实验；不要先用四开关组合替代单变量。

| 结果 | 最直接结论 | 仍不能排除 |
|---|---|---|
| diag37e PASS | “无 NUL/可见尾部”**单独**不足以让基线失败；diag37a 的失败需要其开关或交互项。 | `sensors_onyx=1` 等开关在后续路径挂住；`wifi_mac` 与开关交互；NUL 的解析影响与开关交互。 |
| diag37e FAIL | 无开关时，去掉 NUL并使尾部可见已足以关联失败；显著支持 (b) 或可见 `wifi_mac` 路径，不支持“必须由 sensors 开关触发”。 | NUL 本身 vs `wifi_mac` 可见 vs 其他可见尾部；仍不能证明 kernel hang，可能是 USB init/枚举失败。 |
| NUL 保留、可见 `wifi_mac`、无开关 PASS | 可见 `wifi_mac` 单独不足以解释失败。 | 无 NUL 是必要因素；或者 `wifi_mac` 与某开关交互。 |
| NUL 保留、可见 `wifi_mac`、无开关 FAIL | 可见尾部/`wifi_mac` 是有力嫌疑。 | 需要 Wi-Fi 函数调用 breadcrumb 与“只改可见性”的严格字节对照。 |
| NUL 保留、`sensors_onyx=1`、`wifi_mac` 不可见 PASS；对应无 NUL的 diag37a FAIL | sensors 开关单独不足以复现；NUL/可见尾部组合更可疑。 | 开关与 cmdline 布局的交互。 |
| NUL 保留、`sensors_onyx=1`、`wifi_mac` 不可见 FAIL | sensors 路径可在不依赖可见 `wifi_mac` 的情况下复现失败，支持 (c) 或该开关相关故障。 | USB 是否已初始化/枚举；失败阶段仍需 breadcrumb 确认。 |
| diag36a 同布局下 `sensors_onyx=0` PASS，而 `=1` FAIL | `sensors_onyx=1` 是该字节布局下失败的必要差异之一。 | 不能据此证明 sensors init 本身挂住；还可能是开关解析触发的其他路径。 |

## D. diag37e 判读

**diag37e PASS、diag37a FAIL**：不能下结论说“某开关导致挂死”，因为两者同时在开关和参数布局上不同。最多能说：去掉 NUL、让 `wifi_mac` 可见在**无开关基线**下不够导致失败；diag37a 的失败需要一个或多个新增开关，或开关与 cmdline 布局的交互。下一步优先跑“保留 NUL、`sensors_onyx=1`、`wifi_mac` 不可见”和“diag36a 同布局但 `sensors_onyx=0`”。

**diag37e FAIL**：无开关条件下，仅把 NUL 换成空格并使尾部可见就能复现失败，显著提高 (b) 或 `wifi_mac` 可见路径的优先级；此时不应先追 `sensors_onyx`。但 diag37e 同时改变终止字节和可见尾部，仍不能区分 NUL 语义、`wifi_mac` 消费路径或别的尾部参数。下一步跑上表第 2 项的严格单变量对照，并加 `annibale_net_init()`／`annibale_wifi_radio_address()` breadcrumb。

### 风险与优先级

1. **最高优先级、最低风险**：做 diag37e 与 NUL 保留的 `wifi_mac` 可见性对照；仅改启动参数，不碰驱动。
2. **随后**：对 `sensors_onyx=1` 做 NUL 保留/不可见 `wifi_mac` 对照；加阶段 breadcrumb。`annibale_sensors_onyx_init()` 的实现与内部阻塞点未包含在证据里，当前不能指定其具体挂点。
3. **再后**：增加 early USB 状态的只读记录；只有确认 USB 状态推进机制后才尝试 pump 或等待输出完成。
4. **暂不建议**：在 early boot 里手动写 DWC3 寄存器、直接调用未证实的 pump、或通过无限等待“解决”0 字节问题。这些都可能影响 BootUI/USB ownership，且现有证据无法证明安全。

以上实验可以区分参数布局与开关的关联，但**0 字节本身不等于 panic 或 kernel hang**；必须结合阶段 breadcrumb、host 枚举时间线和可用的本地状态记录来定位具体停在哪一段。
