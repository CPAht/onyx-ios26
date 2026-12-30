针对 `diag48` 补丁的代码审查与风险分析如下（未修改任何文件）：

---

### 1. 补丁正确性 / 编译 / 锁 / 并发 / 内存访问隐患
* **并发与无锁读风险（低风险，可接受）**：
  * `bo_note_reserve` 和 `bo_note_release` 通常在 BO 锁保护下串行执行，`bo_event_next++ % BO_EVENT_COUNT` 本身不会写冲突。
  * 但 `adreno8_bo_dump_recent(32)` 是在故障快照（`annibale_gpu_report` 或 `adreno8_hfi_failed`）上下文中调用的，此时**不一定持有 BO 锁**。如果此时恰好有其他线程在分配/释放 BO，`bo_event_next` 递增可能导致某一行读到半写入的条目。不过这是只读故障诊断，不会导致内存越界或崩溃。
* **环形缓冲索引计算（安全）**：
  * `BO_EVENT_COUNT` 为 `128`（2 的幂）。在 `bo_event_next < 128` 时，`total = bo_event_next` 且 `max_n <= total`，`bo_event_next - i` 不会下溢；在 `bo_event_next >= 128` 时，无符号减法后模 `128` 也是精确的。
* **只读状态与空指针保护（安全）**：
  * `adreno8_hfi_snapshot` 对 `b != 0` 和 `t != 0` 均做了判空保护；`adreno8_bo_dump_recent` 使用 `static bool dumped` 保证只打印一次，避免重复刷屏。
  * 已知编译 `BUILD_RC=0`、0 error，说明 `adreno8_hfi_trace` 的 `extern` 声明等已正确处理。

---

### 2. 正常路径是否已足够“接近 diag45a”？`adreno8_context_retired()` 的 MMIO 读取
* **热路径 IOLog 扰动已消除**：
  * `bo_note_reserve` / `bo_note_release` 改为纯内存 ring 记录，`hfi_tx` 默认由 `adreno8_hfi_trace=0` 关闭。正常路径不再有 USB 串口/IOLog 写阻塞，时序上已非常接近 `diag45a`。
* **关于 `bo_note_release` 中的 `adreno8_context_retired()`**：
  * 单次 MMIO 读取的开销在微秒/亚微秒级，与 `IOLog`（毫秒级、带锁与 USB 传输）完全不在一个量级，**一般不会引起 `input26-service tl: split` 或 `backboardd Event enqueue dropped`**。
  * 建议 `diag48` 先保持现状直接上机验证。如果后续仍想追求极致零扰动，再考虑用 boot-arg 控制是否采样 `last/retired`。

---

### 3. 故障路径快照是否覆盖首错现场？顺序、上限与行数
* **调用顺序（合理）**：
  * 在 `annibale_gpu_report` 中，`adreno8_hfi_diag_snapshot("report")` 位于 `GPU_REPORT` 之后、`adreno8_hfi_poll()` 和 `adreno8_gpu_hang_dump()` **之前**，能够在任何可能改变队列/寄存器状态的恢复或 poll 动作前抓到原始首错现场。
* **`snapshot_logs` 上限 4 次（合适）**：
  * 既能覆盖首次 `hfi_failed` 和首次 `report`，又防止连续报错时日志刷屏截断。
* **`adreno8_bo_dump_recent(32)` 一次 32 行（合适）**：
  * 仅在首次 snapshot 时打印 32 条最近事件（外加 1 行汇总），足以还原最近几帧的 BO 分配/释放时序，不会造成日志截断。

---

### 4. 还需要补哪些只读证据 & 下一次真机验证前的离线检查
* **可备选的只读证据（当前可先不加，视 `diag48` 结果决定）**：
  * 目前 `hfi_snap`（GMU 状态寄存器）、`hfi_snapq`（队列 `st/cap/rd/wr`）和 `hfi_snap_sw`（`seq/step/fault_bits/secure/direct`）已覆盖核心现场。如果后续复现 `hfi_failed` 且队列 `rd != wr`，可再考虑只读打印队列中 `rd` 到 `wr` 之间的前 8~9 个 dword，以确认具体卡住的 HFI 消息。
* **下一次真机验证前的离线检查**：
  1. 确认启动参数（boot-args）中未残留 `adreno8_hfi_trace=1`，确保默认 `0` 生效。
  2. 核对即将刷入/引导的 `mach` 镜像 sha256 为 `45d9da10103ee9114131bcdb0f4696beaaa95985b4897e70b9326c5d859e45d3`，避免误用旧产物。
  3. 重点观察正常启动及运行期是否还会出现 `input26-service tl: split` 与 `backboardd Event enqueue dropped`，以确认移除 BO 热路径 IOLog 后系统调度与输入链路已恢复正常。
