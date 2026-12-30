# 外部 API 分析：你是内核/GPU驱动专家。我们在为 REDMI Turbo 4 Pro (onyx/SM8735/Adreno 825, chipid 0x44030000, gen8.6.0, iOS26.6.2 HackiOS XNU) 移植原生驱动。

- 时间：2026-12-29 11:46:27
- 模型：`gpt-6.1-sol`（`https://api.hzapi.vip/v1/responses`，store=false，只读分析）
- 输入材料：
  - `/tmp/p3-api-mat2/01-android-fw-msm_kgsl-gen860-truth.md`
  - `/tmp/p3-api-mat2/02-android-gpu-live.txt`
  - `/tmp/p3-api-mat2/03-P3-diag45b-rootcause-and-diag46.md`
  - `/tmp/p3-api-mat2/04-adreno8_hwsched.c`
  - `/tmp/p3-api-mat2/05-adreno8_hfi.c`
  - `/tmp/p3-api-mat2/06-adreno8.c`
- usage：`{"input_tokens": 38183, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0, "cache_write_tokens_details": {"ttl_30m_tokens": 0, "ttl_12h_tokens": 0}}, "output_tokens": 5259, "output_tokens_details": {"reasoning_tokens": 676}, "total_tokens": 43442, "attribution": {"items": {"msg_01a89ae561bcb848016b332cb3e84087d0bb4002e63b6d351c": {"input_tokens": 37955, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0, "content": [{"input_tokens": 37955, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0}]}, "msg_01a89ae561bcb848016b332cc0c0e487d09fd8584d414d1e88": {"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 4583, "content": [{"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 4583}]}, "rs_01a89ae561bcb848016b332cb48cd487d08ca8dbd710ef1ed6": {"input_tokens": 2, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 516}, "rs_01a89ae561bcb848016b332cbddb1487d0acd1569c518fc247": {"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 160}}, "request_fields": {"instructions": {"input_tokens": 226, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0}}}}`

---

## 结论先行

**不要把“队列实现同构”扩大成“整个 HFI 启动与厂商 bit 级一致”。**材料支持队列头布局、索引偏移、环形区大小/填充值、门铃偏移及 HFI 14 `{14,0}` 一致；但启动序列明确不同，而且 XNU 已经在 HFI step 13 发 HFI 15 性能表，不能把它归类为“缺少 perf table”。【材料01 §3.2–3.3、§3.5；`adreno8_hfi.c` step 13；`adreno8_hwsched.c:137-174`】

**建议先 RAM-only 启动 diag46，拿到一次实际 `hfi_poll` / HFI 14 失败证据，再决定 diag47 是否加入任何新消息。**diag46 尚未真机运行；既有 P3 证据只能把终态定位到 HFI/GMU 路径，不能把原因归到启动时缺少某个 feature。【材料03 §1、§3–4】

---

## A. 队列、门铃和 HFI 14 是否 bit 级一致？

可判定为**材料所覆盖的协议字段/布局同构**，但不宜宣称整个实现已被证明“bit 级一致”。

- Android 反汇编给出的队列头步幅是 `0x30` 字节，容量、读指针、写指针分别在 `+0x24/+0x40/+0x44`；数据区按队列号位于 `base + (0x350 | q<<12)`，每队列 4 KiB，空位填 `0xfafafafa`。【材料01 §3.2】
- XNU 的 `ADRENO8_HFI_HEADER(q)=6+12q` dword 对应每队列 `0x30` 字节；`adreno8_hfi.c` 使用 header `+12/+40/+44` dword、1024 dword 队列和同一填充值；`GMU_HOST2GMU_SET=GMU(0x1f994)` 与反汇编门铃偏移相同。【材料01 §3.2；`adreno8_wire_private.h:104-129`、`adreno8_hfi.c:42,73,93`、`adreno8_private.h:176`】
- Android 的 HFI 14 payload 是 `{14,0}`（8 字节）；XNU `adreno8_hwsched.c:161` 通过 `handle=0`、count 1 发送同一 payload。【材料01 §3.3；`adreno8_hwsched.c:161`】

这些证据支持**队列协议形状及 HFI 14 消息内容一致**，却不证明完整访问时序、cache/DMA 可见性、所有状态检查及响应处理也与 Android 一致；现有材料没有逐条比对这些实现的全部机器指令或运行时轨迹。因此，“不是明显的队列格式/14 payload 错误”有证据支持；“整个 HFI 实现 bit 级一致”证据不足。【材料01 §3.2–3.3；材料03 §1】

---

## B. 差异与 P3 的可能关联：由强到弱

### 1. HFI poll 看到 GMU 故障、致命消息或队列/响应异常——**已支持为直接故障类别，具体分支待诊断**

P3 的记录显示提交完成检查在 `adreno8_hfi_poll()` 失败，随后锁存 `memory_failed`；恢复时 HFI 11 ACK 通过、HFI 14 失败。【材料03 §1】这证明故障终点位于 HFI poll/GMU 交互路径，但**没有证明启动序列差异是原因**。

diag46 正是为区分 `gmu_fault`、`pump_150`、队列索引/长度损坏、ACK/超时等分支而加的只读记录；在它真机运行前，不能进一步排序成某个已确认分支。【材料03 §2–4；材料05 `adreno8_hfi_health()`、`adreno8_hfi_pump()`、`adreno8_hfi_poll()`、`adreno8_hfi_send()`】

**可证伪测量：**故障时若 diag46 没有相应 `hfi_why` 分支，而是仅有其他路径触发，则该分支判断不成立；若出现 `gmu_fault`、`pump_150`、`q_idx/q_len` 或 `timeout`，则可直接缩小范围。【材料03 §3–4】

### 2. “缺少 perf table”——**不成立为当前 XNU 的缺失项；两侧表格式仍有差异待核对**

XNU `adreno8_step_tables()` 已发送 HFI 15 GPU 性能表，并且还构造、发送 HFI 3 带宽表；这发生在 HWSCHED 启动之前。【材料05 `adreno8_step_tables()`；材料01 §3.5】Android 也在其 `gen8_hfi_start` 开始处发送 GPU perf table，但材料没有证明两边生成的 HFI 15 payload 内容逐字段相同。【材料01 §3.5】

所以“XNU 没发 perf table，导致 P3”与给定代码不符。**性能表内容不匹配**可以保留为候选，但需比较实际 payload；diag46 的现有描述没有说它会记录全部 HFI 15 payload。【材料01 §3.5；材料05 `adreno8_step_tables()`】

**可证伪测量：**在 HFI 15 发送前后只读记录其字数和 payload（或在 Android 与 XNU 两侧对照相同字段）。若内容和 ACK 均吻合，性能表内容差异假设减弱；若出现字段/表项差异，才有依据继续判断其影响。

### 3. IFPC 当前关闭、Android 开启——**差异已确认；与 2.5 分钟故障的因果关系只是候选**

Android 运行时 `ifpc=1`；P3 的 cmdline 没有 `adreno8_ifpc`，而 XNU `adreno8.c:400,402` 默认按 boot-arg 关闭，`adreno8_hwsched.c:139-140` 因而发送 IFPC feature 9 的值 0。【材料01 §2.2、§3.5】Android 的启动顺序在 HFI 14 前发 IFPC feature 9，参数来自 `[dev+0x3a2c]`；XNU 当前则在 HFI 14 前发送 `{9,0,0}`。【材料01 §3.5；`adreno8_hwsched.c:137-174`】

这足以确认**配置和参数不同**，不足以证明 IFPC 关闭会导致运行约 2.5 分钟后 poll 失败，或开启它会修复。Android 的 `ifpc_count` 是运行时计数，不是因果证据。【材料02 `ifpc=1`、`ifpc_count=0xCBF3E4`；材料03 §1】

**可证伪测量：**先从 diag46 取到失败原因；只有在后续单变量对照中，受控改变 IFPC 且复现结果稳定变化，才支持因果关系。没有可靠参数真值时，不做该对照。

### 4. preemption 当前关闭、Android 运行时开启——**配置差异确认；与 P3 的关联较弱且未证实**

Android sysfs 报告 `preemption=1`；P3 cmdline 没有 `adreno8_preempt`，而 XNU 的对应 boot-arg 默认关闭，启动仍发送 HFI 11 PREEMPTION 值 0。【材料02 `preemption=1`；材料01 §2.2；`adreno8.c:400,402`、`adreno8_hwsched.c:137-174`】材料03 的 P3 失败链没有给出 preemption 错误或 preempt 超时证据。【材料03 §1】

因此它是配置差异，不是当前根因结论。开启 preemption 还会改变调度/上下文行为；在当前已经有未解释的 HFI 故障时，不应把它和其他 feature 一起试。

**可证伪测量：**diag46 若记录到与 preemption 相关的 HFI fatal/error，才提高其优先级；若失败表现为 GMU 状态、队列损坏或与 preemption 无关的 ACK 超时，则其解释力下降。

### 5. ACD、CLX、BCL、LPAC、HW_FENCE、640 B inline——**是协议差异/候选，不是已知缺失故障修复**

Android 启动路径包含 ACD、BCL、CLX 及 640 B inline；feature ID 表也确认 LPAC=24、HW_FENCE=25 等名称。【材料01 §3.4–3.5】XNU 当前 `adreno8_hwsched.c:137-174` 未列出这些启动发送；但材料没有证明其中每一项都必须对这版 GMU 固件发、何时必须发、或 XNU 现有资源/固件是否支持这些 payload。【材料01 §3.5】

特别是 ACD 后的 276 B struct、640 B inline 内容、BCL 参数和 CLX/LPAC/HW_FENCE 的准确 payload/条件并未在证据中完整解码。现在补发属于猜测，可能影响启动或固件状态；**不建议作为 diag47 的默认行为**。

**可证伪测量：**需要先由 Android 反汇编恢复每条消息的完整 payload、条件及 ACK 行为，并和目标 GMU 固件版本确认；若精确 payload 对照证明 XNU 缺少必需启动消息，再单项测试。

---

## C. diag47 补丁计划

### C1. 先做诊断版，不改消息序列或硬件写入行为

以 diag46 为基线，保留其 HFI failure reason 和 BO 取证，**不改 `adreno8_hwsched_start()` 的发送顺序、不新增 HFI feature、不做电源循环或 speculative MMIO 写**。diag46 已有的诊断点覆盖 poll/send/pump 的失败分支；先让它在真机复现一次。【材料03 §3–4；材料05 `adreno8_hfi_poll()`、`adreno8_hfi_send()`】

建议只补充/确认以下只读日志，限制在已有失败点或已有 HFI 发送路径，走 `annibale_gpu_diag21()`：

1. **故障分类与阶段：**保留 `hfi_why`/`hfi_send`，增加 `adreno8_step`、send 的 ID/sequence、失败前后 elapsed，以及 `fault_bits`。不要把 error 路径变成额外队列读写。【材料05 `adreno8_hfi_send()`、`adreno8_hfi_poll()`】
2. **GMU 只读寄存器：**故障点记录 `GMU_GMU2HOST_INFO`、`GMU_FW_INIT_RESULT`、`GMU_HFI_CTRL_STATUS`；若沿用现有 hang dump，可同时记录 `GMU_PWR_CLK_STATUS`、`GMU_RPMH_POWER_STATE`、`GMU_GMU2HOST_MASK`、`GMU_CX_BUSY_STATUS`、`GMU_AO_INTERRUPT_STATUS`、`GMU_AHB_FENCE_STATUS`。这些寄存器已在 HFI health/hang dump 路径中被读，不应在诊断中新增清除或写入。【材料05 `adreno8_hfi_health()`、`adreno8_hfi_hang_dump()`；材料03 §2】
3. **HFI 队列只读快照：**对 queue 0/1/2 记录 header `status`、capacity、read、write、以及由两指针计算的 used；在有效指针范围内最多打印当前 head 的 8–9 个 dword。不要推进 read 指针，不要从故障路径排空队列。`adreno8_hfi_dump_queues()` 当前只打印索引，队列头布局见材料01 §3.2。【材料05 `adreno8_hfi_dump_queues()`、`adreno8_queue_indices()`；材料01 §3.2】
4. **HFI 发送记录：**对 ID 15、3、11、14、10 等现有发送，只记录“已发送的消息字数/少量 payload、是否入队、ACK/错误”；不要为记录而重发或改变消息。HFI 15/3 的发送路径在 `adreno8_step_tables()`，HFI 11/14/10 在 `adreno8_hwsched_start()`。【材料05 `adreno8_step_tables()`、`adreno8_hwsched_start()`】

### C2. 可选 feature 补发应 gated、可回退；但目前只开放已知 payload 的单项实验

若 diag46 结果和 Android 反汇编进一步支持做 A/B，补丁采用独立 boot-arg，每次只开一项，默认关闭，且保留当前序列：

- `adreno8_hfi_extra_acd=1`：**目前不实施发送**。材料只支持 ID 12、val 1，以及后续 276 B struct 存在；struct 内容未解码，不能安全构造。【材料01 §3.5】
- `adreno8_hfi_extra_bcl=1`：**目前不实施发送**。Android 反汇编描述的 16 B 消息为 `{0x0b,0x0b,1,[dev+0x3a00]}`；XNU 必须先知道最后字段的真实值及其来源，不能把地址本身直接当 payload。【材料01 §3.5】
- `adreno8_hfi_extra_clx=1`：**目前不实施发送**。feature ID 21 已知，但启动时实际 value/payload 的完整事实不足以写补丁。【材料01 §3.4–3.5】
- `adreno8_ifpc=1`：已有开关，但不建议 diag47 默认开启；IFPC 参数真值未确认。当前 XNU 发送 `{9,0,0}`，Android 发 `{9,1,param}`，两者不是只差一个 enable 位。【材料01 §2.2、§3.5；`adreno8_hwsched.c:137-140`】
- `adreno8_preempt=1`：已有开关；保持默认关闭，先不要和 IFPC 或其他新消息合并测试。【材料01 §2.2；`adreno8.c:400,402`】

Android 报告了 LPAC=1，但材料未提供 LPAC 启动消息的 payload/顺序；HW_FENCE 也仅有 feature ID，未提供目标启动序列中的发送证据。因此，不要仅凭 ID 表新增 `{24,...}` 或 `{25,...}` 消息。【材料01 §2.2、§3.4–3.5】

**payload 长度的边界：**XNU 当前 feature-control 使用三字 payload（`{feature_id, value, param}`），通过 HFI 11 `adreno8_hfi_send(11,...,3,...)` 发送；其 HFI header 加 3 个 payload dword 是 16 B，和 Android BCL 描述的总长相符。但这不证明其它 feature 的第三个字段可以填 0，也不证明 276 B/640 B inline 可由零填充替代。【材料05 `adreno8_hwsched_start()`、`adreno8_hfi_send()`；材料01 §3.5】

### C3. 改顺序：暂不做

Android 在 HFI 14 前发送 ACD/CLX/IFPC，而 XNU 当前发送 IFPC/HWSCHED/KPROF，随后 HFI 14、PREEMPTION、AQE、START。【材料01 §3.5；`adreno8_hwsched.c:137-174`】这确实是顺序差异，但在没有 diag46 首错分支、精确 payload 和启动状态依据前，不应挪动 HFI 14 或将 Android 整套序列移植进来。特别是 ACD/inline payload 未解码，直接补顺序并不等同于安全地“试一试”。【材料01 §3.5；材料03 §2–4】

---

## D. `[dev+0x3a2c]` 的来源及安全处理

现有证据只说明 `gen8_hfi_send_ifpc_feature_ctrl` 把设备结构中偏移 `+0x3a2c` 处的值作为 IFPC feature 参数；**没有证明它是寄存器地址，也没有证明它的语义或数值**。【材料01 §3.5】较稳妥的解释只是“驱动内部的字段/配置值”；要确定它代表什么，必须沿反汇编数据流查找该字段的写入者、初始化路径、宽度和使用条件，而不是凭 offset 命名。

安全取真值的顺序：

1. 对 `msm_kgsl.ko` 的该函数及所有对 `[dev+0x3a2c]` 的读写做离线交叉引用，确认加载宽度、默认值、设置路径，以及该值是否来自 DT、硬件读取或固件配置。【材料01 §3.5 所列反汇编符号地址】
2. 若离线交叉引用仍不够，再用受控 Android 侧只读观测获取**该字段的运行时值及配置路径**；必须能明确绑定到同一设备/固件/启动条件。材料现有 sysfs 的 `ifpc=1` 不能替代这个字段值。【材料02 `ifpc=1`；材料01 §3.5】
3. 若无法可靠取得，XNU 保持 IFPC 关闭、第三 payload 维持现有 0，并保留默认关闭的 `adreno8_ifpc`；**不要猜测一个参数值，也不要把 `dev+0x3a2c` 的地址当参数值**。【`adreno8_hwsched.c:137-140`；材料01 §3.5】

---

## E. 是否先跑 diag46？

**先跑 diag46，再决定 diag47 的功能性变化。**理由是 diag46 尚未真机启动，而它的目标正是区分 HFI health、fatal message、队列异常、timeout、ACK 等首个失败原因；目前新增 Android 证据确认了差异，却没有证明哪项差异导致了 P3。【材料03 §3–5】

可执行顺序：

1. 使用 diag46 RAM-only 启动，保持现有 P3 cmdline，不同时加 `adreno8_ifpc=1` 或 `adreno8_preempt=1`。
2. 保存故障前后的 diag21 串口，重点核对 `hfi_why`、`hfi_send`、GMU 状态、queue 0/1/2 指针和 `BO_REL`/`BO_REUSE`。
3. 只有出现明确首错分类后，才决定 diag47：若是 queue corruption，先修队列边界/可见性证据；若是 GMU fault/fatal message，先分析其 payload/寄存器；若是 HFI 14 timeout，再检查恢复阶段状态，不先改 payload；若证据指向某一 feature，再以该单项、boot-arg 默认关闭的实验验证。
4. 在拿到上述日志之前，diag47 可以准备为**只读诊断增补版**，但不应直接合并 ACD/CLX/BCL/LPAC/HW_FENCE、640 B inline 或启动顺序改动。

这一路径对 BootUI/Metal 的风险最低：diag46 的材料描述为只读诊断、未改变状态机/寄存器写序列；新增 HFI feature 或改变启动顺序则会改变固件状态，可能影响 GPU bring-up 和随后 Metal 分配路径。现阶段没有证据证明任何一个新增 feature 能降低白片风险。【材料03 §3–4；材料01 §3.5；材料03 §1】
