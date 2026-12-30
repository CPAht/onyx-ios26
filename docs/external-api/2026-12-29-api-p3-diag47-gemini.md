### 1. 为什么 diag47 没有复现 P3？（按可能性排序）

**结论**：最可能的原因是 **P3 本身具有时序敏感的偶发性** 以及 **diag46 在 BO 热路径新增的 IOLog 扰动了时序**；触摸事件洪水改变了系统负载与调度节奏次之；日志在 Preferences 渲染点后 6 秒截断不是主因（diag45b 故障远早于 Preferences 启动）。

1. **P3 本身偶发与时序敏感（高可能性）**
   - **证据**：`00-diag47-summary.md`（“diag47 关键新事实”第 4(b)、5 条）显示，diag45b 首次 GPU 故障发生在 `13:01:59.797`（与 `Dismissing boot logo (pid:243)` 同刻，fence 290 / retired 288）；而 diag47 的 `BootUI didFinishFirstBoot / Dismissing overlay` 提前到 `13:01:49.965`（早约 10 秒）。单次健康启动不足以排除竞态。
2. **diag46 BO 热路径 IOLog 扰动时序（高可能性）**
   - **证据**：`04-code-bo-diag46.md` lines 242-246（`bo_note_reserve` 打 `BO_REUSE`，限 32 行）与 lines 285-288（`bo_note_release` 打 `BO_REL`，限 64 行）。`00-diag47-summary.md` 记录本次实际输出了 `BO_REL` 125 条（unique 70）和 `BO_REUSE` 15 条，且经由 USB CDC 同步输出，直接改变了 BO 分配/释放与 GPU 提交之间的相对时序。
3. **触摸事件洪水让 GPU 保持活跃或拖住 SpringBoard（中等可能性）**
   - **证据**：`00-diag47-summary.md`（签名对照表 & 关键新事实第 2、4(d) 条）及 `03-diag47-tail.txt` 显示，`13:01:51.57` 起 `input26-service` 以 ~20 ms 间隔连续上报 `tl: split`（1031 条，n 到 1033），`13:02:33.93–33.965` `backboardd` 出现 82 次 `Event enqueue error:0xe00002e8`。持续的输入与合成负载可能改变了功耗状态切换或调度时机。
4. **日志在 Preferences 渲染点之后 6 秒截断（低可能性）**
   - **证据**：`00-diag47-summary.md`（第 4(c)、5 条）显示 `openapp27` 在 `13:02:27` 返回 0，6 秒后（`13:02:33.965`）日志截断。但 diag45b 的故障发生于 `13:01:59.797`（早于 `openapp27` 的 `13:02:28`），说明 Preferences 渲染并非首次触发 P3 的必要条件。

*不确定性*：目前仅有 diag45b 与 diag47 各一次样本，无法定量区分“IOLog 时序扰动”与“P3 自身低概率偶发”的各自权重。

---

### 2. BO_REUSE `last=retired+1` 是常态，对假说与排查优先级意味着什么？

**结论**：直接削弱了“单纯 `last=retired+1` 的 BO VA 复用必然导致 HFI `memory_failed`”的假说；**应当将 BO 生命周期排查降级为辅助背景，优先抓 HFI 首错分支**。

- **证据**：
  1. `02-diag47-bo-lifecycle.txt` 显示健康运行的 diag47 中 15 条 `BO_REUSE` 全部为 `last=retired+1`（如 `pid=263->267 last=453 retired=452`、`pid=267->268 last=606 retired=605`），且 GPU 全程无故障、无 Metal 分配失败。
  2. `07-diag45b-rootcause.md`（第 1 节）已确认 diag45b 失败瞬间**无 live SMMU/context FSR fault**（`hwsched_ready` 刚通过），`smmu_fault=1` 只是 `adreno8_hfi_poll()` 失败后 `adreno8_hwsched_memory_failed()` 置位 `memory_failed` 的锁存结果。
- **判断**：虽然不能完全排除极端场景下（如 `last - retired` 差值更大时）的 BO UAF，但当前最核心的未知数是 `adreno8_hfi_poll()` 究竟从哪个分支返回 `false`，以及恢复期 HFI 14 为何失败。

---

### 3. diag48 方案审查与最小可执行设计

**结论**：方案方向正确。只要**彻底移除 `BO_REL` / `BO_REUSE` 的热路径 IOLog**，改为写入内存环形缓冲，并在故障路径统一 dump 一次，即可消除时序扰动并保留完整现场。

#### 3.1 审查：会漏掉什么 & 哪里可能引入时序扰动
- **可能遗漏**：
  - `adreno8_hfi_snapshot("fail")` 目前仅在 `adreno8_hfi_failed()` 中调用（`05-code-hfi-diag47.md` line 176）。如果未来某条路径直接触发 `GPU_REPORT` 而未经过 `adreno8_hfi_failed()`，会漏掉快照（不过 diag45b 确实经过了 `adreno8_hfi_poll() -> adreno8_hfi_failed()`）。
  - 环形缓冲若容量过小（如 < 32），在高频渲染时可能只保留最近一两帧的 BO 事件，但对定位故障前瞬间的复用已足够。
- **时序扰动风险**：
  - 正常路径：`adreno8_hfi_why()` / `adreno8_hfi_why_send()` 仅在错误分支调用，零开销；`bo_note_reserve()` 中 4096 项的 `bo_history` 扫描在 diag45a 原版中已存在，去掉 `annibale_gpu_diag21()` 后不再引入 USB CDC 同步打印开销。
  - `hfi_tx`：仅在启动阶段针对 id 3/10/11/14/15 打印 9 条（`01-diag47-hfi-tx-and-acks.txt`），对运行时无影响，可保留。
  - 故障路径：`adreno8_hfi_snapshot()` 只读 GMU 寄存器与队列头，仅在故障时执行，不影响正常时序。

#### 3.2 最小 diff 设计
1. **`adreno8_bo.c`**：
   - 新增轻量环形缓冲（64 项）：
     ```c
     struct bo_evt {
         uint8_t op; /* 1=REL, 2=REUSE */
         uint64_t addr;
         uint32_t size_kb;
         int pid, prev_pid;
         uint32_t last, retired;
     };
     static struct bo_evt bo_evt_ring[64];
     static uint32_t bo_evt_head;
     ```
   - 在 `bo_note_release()`（lines 285-288）与 `bo_note_reserve()`（lines 243-246）中，**删除 `annibale_gpu_diag21()`**，改为写入 `bo_evt_ring[bo_evt_head++ & 63]`。
   - 新增 `void adreno8_bo_dump_recent(unsigned max_n)`：用 `static bool dumped` 限流只 dump 一次，最多打印最近 `max_n`（如 16）条 `bo_evt_ring` 记录到 `annibale_gpu_diag21()`。
2. **`adreno8_hfi.c`**：
   - 在 `adreno8_hfi_snapshot(const char *tag)`（lines 50-74）中，在现有 `hfi_snap`（9 个 GMU 寄存器）和 `hfi_snapq`（q0/1/2 头）基础上，追加一行只读状态：
     `annibale_gpu_diag21("hfi_snap_sw %s seq=%u step=%u fault_bits=%#x", tag, adreno8_hfi_seq, adreno8_step, adreno8_memory_fault_bits());`
   - 在 `adreno8_hfi_snapshot()` 末尾调用 `adreno8_bo_dump_recent(16);`（内部自带 `static bool dumped` 限流，保证只打一次）。
3. **编译注意事项**：
   - 在 `adreno8_private.h`（或 `adreno8_memory_private.h`）声明 `void adreno8_bo_dump_recent(unsigned max_n);`，避免 `-Wmissing-prototypes` 报错。
   - 同步修改 `xnu-src/.../bsd/dev/adreno8/` 与 `xnu/files/bsd/dev/adreno8/` 镜像。

#### 3.3 diag48 一次运行最多能回答的问题
- **若复现 P3**：100% 指认 `adreno8_hfi_poll()` 首个 false 分支（`gmu_fault` / `space_fault` / `pump_150` / `q_idx` / `q_len` 等）、失败瞬间 GMU 9 个状态寄存器与 3 个队列头、恢复期 HFI 14 失败原因，以及故障前最近 16 次 BO_REL/BO_REUSE 的 `last/retired` 状态。
- **若仍未复现**：可确认“消除 BO 热路径 IOLog 后系统仍健康”，进一步坐实 P3 具有偶发性或受触摸洪水/外部时序影响。

---

### 4. 不重启、纯离线改码/编译前提下的交叉验证清单

1. **核对 `adreno8_gpu_faulted()` 的全部置位条件**：
   - `05-code-hfi-diag47.md` lines 196-200（`adreno8_hfi_health`）和 lines 625-628（`adreno8_hfi_send`）均检查 `adreno8_gpu_faulted()`。离线确认除 `memory_failed` 外是否还有其他软件状态会锁存该函数返回 `true`。
2. **对照 Android `msm_kgsl.ko` 的 `gen8_hfi_start()`**：
   - 对照 `01-diag47-hfi-tx-and-acks.txt`（9 条启动 HFI 序列 `15 -> 3 -> 11 -> 11 -> 11 -> 14 -> 11 -> 11 -> 10`）与 `06-code-hwsched-start.md` lines 137-187，重点核对：恢复期再次发送 HFI 14（core firmware）前，GMU 固件是否要求先执行 `quiesce` 或 GX/CX 电源循环，否则拒绝第二次 HFI 14。
3. **检查 `adreno8_queue_indices()` 与内存屏障**：
   - `05-code-hfi-diag47.md` lines 77-85 要求 `((*read | *write) & 3) == 0` 且 `< ADRENO8_HFI_QUEUE_DWORDS`。离线核对 `adreno8_hfi_view_table` 的内存映射属性及 `adreno8_settle()` 实现，排除弱序读导致偶发 `q_idx` 误判。
4. **对比 diag45b fence 290 与 diag47 健康 fence 推进节奏**：
   - 对比 diag45b 日志中 fence 1..290 期间与 diag47（`02-diag47-bo-lifecycle.txt` 中 `last=2->3->8->9->19..22->453->606`）的提交节奏，确认 `iconservicesagent` (pid 227) 在 BootUI 退场瞬间是否有特殊提交模式。

---

### 5. 下一次真机验证的采样设计（不扰动时序且捕获首错现场）

- **boot-arg 开关**：保持现有 cmdline（`adreno8_floor=1 adreno8_inflight=2 adreno8_keep=1 adreno8_no_thermal=1 adreno8_speed=14`），不引入改变电源/调频行为的新参数。
- **日志限流**：正常路径（BO 分配/释放/复用、`hfi_poll`）**零 IOLog 输出**；仅保留故障路径限流输出（`hfi_why` ≤32、`hfi_send` 错误 ≤32、`hfi_snap` ≤4、`bo_dump_recent` ≤1 次/16 条）。
- **采集时长**：设置 `capture_boot.py` 超时为 **200–230s**，确保覆盖 BootUI 退场（~13:01:50–13:02:00）及 `openapp27` 之后至少 30s 的稳定窗口。
- **重点观察 Marker**：
  - 首错定位：`hfi_why`、`hfi_send`、`hfi_snap`、`hfi_snapq`、`hfi_snap_sw`、BO 环形缓冲 dump；
  - 故障确认：`GPU_REPORT`、`RECOVER_ABORT`、`[A8-SNAP] reason=wait_timeout`、`[Metal] Failed to allocate`；
  - 时序对照：`Dismissing boot logo` / `BootUI`、`openapp27`、`tl: split`（观察触摸洪水是否复现）。
