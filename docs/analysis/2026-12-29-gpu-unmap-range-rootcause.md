# 2026-12-29：`BO_FAIL what=unmap range` 根因取证（diag27/28）

## 0. 结论（一句话）

`unmap range` **不是 SMMU 硬件写权限故障**，而是 XNU 侧把「从未成功分配 IOVA（`address=0`）的 buffer」在 `reap()` 里当成已映射 buffer 送进了 `gpuReleaseMapping(0, size)` → `adreno8_bo_unmap(0, size)`，`bo_range(0, size)` 必然为假，`bo_fail("unmap range")` 随即把 `bo_state` 永久置为 `BO_FAILED`，关闭全部 BO 准入。GPU 仍按 12-28 决策保持冻结，本文只做根因取证，不改 GPU 代码。

## 1. 日志实证

`diag27-r54-capture-20261229.log` 行 9679–9683：

```
AnnibaleGPU[native]: bo map handle 336 iova 0x1beb20000 refused (2)
[NAP-FREE] handle=336 iova=0 bytes=98304 action=release-unmapped
AnnibaleGPU[diag21]: BO_FAIL what=unmap range state=1 fault_bits=0
AnnibaleGPU[diag21]: bo_stop from state=1
AnnibaleGPU[diag21]: release-mapping fail addr=0 size=1490944 reported=0 ready=0
```

`diag28-r54-capture-20261229.log` 行 8698–8703 为同一序列：

```
AnnibaleGPU[native]: bo map handle 528 iova 0x1ffb80000 refused (2)
[NAP-FREE] handle=528 iova=0 bytes=262144 action=release-unmapped
AnnibaleGPU[diag21]: BO_FAIL what=unmap range state=1 fault_bits=0
AnnibaleGPU[diag21]: bo_stop from state=1
AnnibaleGPU[diag21]: release-mapping fail addr=0 size=49152 reported=0 ready=0
```

判读要点：
- `state=1` = `BO_ENABLED`，`fault_bits=0` = 无 SMMU 故障寄存器位，属于纯内核状态机误判；
- `release-mapping fail` 中 `reported=0 ready=0`：`reported` 在进入 `gpuReleaseMapping()` 时尚未置位，`ready` 是在 `annibale_gpu_unmap()` 触发 `bo_fail()` 之后**二次求值** `annibale_gpu_ready()` 得到的 0，证明失败正发生在 `annibale_gpu_unmap()` 内部；
- `addr=0` 与 demand IOVA `0x1beb20000` / `0x1ffb80000` 无关，是被拒后 `b->address` 保持 0 的 buffer；
- `size=1490944`（diag27）/ `49152`（diag28）与紧邻的 `[NAP-FREE]` 的 `bytes` 不一致，说明触发者不是刚 free 的那个 handle，而是 `fLeft` 中更早留存的 `address=0` 条目。

对照各轮 `refused (2)` / `NAP-FREE` / `BO_FAIL` 次数（均 150 s 抓取）：

| 轮次 | `refused (2)` | `[NAP-FREE]` | `BO_FAIL` |
|---|---:|---:|---:|
| diag26（tlbiva 默认） | 1 | 1 | `health check: commands`，`fault_bits=0x2`，SMMU fault |
| diag27（`adreno8_tlbiva=0`） | 7 | 7 | `unmap range`，`fault_bits=0` |
| diag28（B2） | 3 | 1 | `unmap range`，`fault_bits=0` |
| diag29（B3 阶段1） | 1 | 3 | 0 |
| diag30（B3 阶段2） | 0 | 0 | 0 |

`refused (2)` 与 `NAP-FREE` 本身不必然致命：diag29 有 1 次 `refused (2)`、3 次 `iova=0` 释放却 0 次 `BO_FAIL`——触发条件是那个 `address=0` 条目先进入 `fLeft`，再被 `reap()` 回收。

## 2. 代码链（逐跳）

| # | 位置 | 行为 |
|---|---|---|
| 1 | `iokit/Kernel/AnnibaleGPUNative.inc:387-396` (`napBoMap`) | `req->iova != 0` 时调用 `annibale_gpu_address_at(req->iova, b->size, &refusal)`；返回 0 时打印 `bo map handle %llu iova %#llx refused (%u)`，`b->address` 保持 0，返回 `kIOReturnNoSpace` |
| 2 | `bsd/dev/annibale/annibale_gpu_dispatch.c:101-108` | `annibale_gpu_address_at()` 直通 `adreno8_bo_reserve_at()` |
| 3 | `bsd/dev/adreno8/adreno8_bo.c:397-474` | `ADRENO8_BO_REFUSE_NO_RANGE = 2` 由 `!size \|\| !bo_range(want, size)`（406 行）或已占用页冲突（446–448 行，打印 `bo_say_no_range` / `[A8-BO] reserve-at conflict`）返回 |
| 4 | `iokit/Kernel/AnnibaleGPUMemory.inc:430-452` (`napBoFree`) → `gemClose` → `freeBuffer` | `b->address == 0` 且 `busy` 为真时，进入 `fLeft` 队列，`left->address = b->address = 0`（105–114 行） |
| 5 | `iokit/Kernel/AnnibaleGPUMemory.inc:143-169` (`reap`) | fence 退休后，**无条件**调用 `gpuReleaseMapping(left->address, left->size)`（161 行），未像 `freeBuffer()` 119 行那样先判 `address != 0` |
| 6 | `AnnibaleGPUMemory.inc:59-70` (`gpuReleaseMapping`) | 调用 `annibale_gpu_unmap(address, size)` |
| 7 | `annibale_gpu_dispatch.c:138-142` | 直通 `adreno8_bo_unmap(address, size)` |
| 8 | `adreno8_bo.c:554-571` | 先 `adreno8_bo_ready()` 通过，再 `bo_range(0, size)` 失败 → `bo_fail("unmap range")`；无 SMMU 访问，故 `fault_bits=0` |
| 9 | `adreno8_bo.c:32-49` (`bo_fail`) → `21-30` (`adreno8_bo_stop`) | `bo_state = BO_FAILED`、`adreno8_reset_required = true`、`adreno8_hwsched_memory_failed()`；此后 `adreno8_bo_ready()` 恒假，`BO_ALLOC not-ready` 连续刷屏 |

## 3. 为什么 `adreno8_bo.c` 的拒绝细因在 USBCDC 日志里看不到

`adreno8_bo.c:8` 把 `printf` 重定向到 `adreno8_say()`（`adreno8.c:118-135`）：当 `!ml_get_interrupts_enabled() || disable_serial_output || disable_kprintf_output` 时写 `loader_log_line()`，否则写 `printf()`。实测 diag27 中所有 `^adreno8:` 行都停在第 6660 行（启动早期），而 `AnnibaleGPU[...]` 的 `IOLog` 一直持续到日志结尾。因此 `bo_say_no_range()`、`[A8-BO] reserve-at conflict`、`[A8-BO] reserve` 这些细因行**没有进入 USBCDC 抓取**，只能从 `refused (2)` 反推是 `ADRENO8_BO_REFUSE_NO_RANGE`（`bo_range` 或页冲突）。要区分两者，需要把这些诊断行改成 `IOLog`，或让 `adreno8_say` 在 USBCDC 活跃后走同一输出通道。

## 4. 候选修复（未实施，GPU 保持冻结）

最小且正交的修复点是第 5 跳：

- `AnnibaleGPUMemory.inc:161`：`reap()` 中增加 `left->address != 0` 守卫，与 `freeBuffer()` 119 行保持一致——从未映射的 buffer 只需释放内存/surface，不应进入 `gpuReleaseMapping()`；
- 防御性第二点：`adreno8_bo_unmap()` 对 `address == 0` 直接 `return false` 而不调 `bo_fail()`，避免任何调用方把「无 IOVA」升级成全 GPU 停摆。

更上游还有独立问题：为什么 `adreno8_bo_reserve_at()` 在 12 GiB BO 窗口内多次返回 `NO_RANGE`？因细因日志不可见，需先把 `adreno8_say` 的 `no_range`/conflict 行迁到 `IOLog` 再单变量取证，不能凭猜测修改 VA 分配器。

## 5. 边界

- 与 `adreno8_tlbiva` 的关系：`adreno8_tlbiva=0` 消除了 diag26 的 SMMU 写权限故障（`fault_bits=0x2` / `fsr=0x8` / `BO_FAIL what=health check: commands`），把失败面转移到 `unmap range`，并非修复；两轮都是 GPU 停摆。
- 本轮未修改任何 GPU 代码，未解冻 GPU；内核树唯一改动是 `annibale_audio.c` 的 AW8697 probe 日志时机（B3 单变量复跑）。
