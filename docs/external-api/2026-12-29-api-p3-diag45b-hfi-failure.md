# 外部 API 分析：You are the joint GPU-driver debugger for our HackiOS/XNU port of iOS 26.6.2 to REDMI Turbo 4 Pro (onyx, SM8735, Adreno 

- 时间：2026-12-29 11:24:47
- 模型：`gpt-6.1-sol`（`https://api.hzapi.vip/v1/responses`，store=false，只读分析）
- 输入材料：
  - `/tmp/p3-api-mat/00-case-summary-and-questions.md`
  - `/tmp/p3-api-mat/01-log-window-750k-782k.txt`
  - `/tmp/p3-api-mat/02-adreno8_hfi.c`
  - `/tmp/p3-api-mat/03-adreno8_hwsched.c`
  - `/tmp/p3-api-mat/04-annibale_gpu_dispatch.c`
  - `/tmp/p3-api-mat/05-adreno8_bo.c`
  - `/tmp/p3-api-mat/06-adreno8_memory.c`
  - `/tmp/p3-api-mat/07-adreno8_context.c`
  - `/tmp/p3-api-mat/08-AnnibaleGPUWait.inc`
  - `/tmp/p3-api-mat/09-adreno8_gmu.c`
- usage：`{"input_tokens": 79350, "input_tokens_details": {"cached_tokens": 7213, "cache_write_tokens": 0, "cache_write_tokens_details": {"ttl_30m_tokens": 0, "ttl_12h_tokens": 0}}, "output_tokens": 3710, "output_tokens_details": {"reasoning_tokens": 607}, "total_tokens": 83060, "attribution": {"items": {"msg_063e77fa24a1caa1016b3327bbe7d087d0a5e03241a8aaae9c": {"input_tokens": 71909, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0, "content": [{"input_tokens": 71909, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0}]}, "msg_063e77fa24a1caa1016b3327c7a54c87d09a8d7746f53d3ba8": {"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 3103, "content": [{"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 3103}]}, "rs_063e77fa24a1caa1016b3327bcaf3887d0a8afa0bda6afe841": {"input_tokens": 2, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 516}, "rs_063e77fa24a1caa1016b3327c606ac87d0a537006ff4387181": {"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 91}}, "request_fields": {"instructions": {"input_tokens": 226, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0}}}}`

---

## Scope and citation note

The supplied evidence contains source excerpts but **no source line numbers**, and it does not include `AnnibaleGPUSubmit.inc` or the K90 v0.3.9 source tree. I therefore cite exact file/function/code anchors rather than inventing line numbers. I can assess the onyx code shown; I cannot verify K90’s implementation details or claim a backport is a code-for-code match.

## 1. What failed in `adreno8_hfi_poll()`; what to log next

**Confirmed:** the first terminal transition is the `hfi_poll` predicate, not a previously latched SMMU/context fault. The log records `BO_FAIL what=health check: hfi_poll state=1 fault_bits=0x1`; `adreno8_bo_ready()` tests `adreno8_hwsched_ready()` immediately before `adreno8_hfi_poll()` (`05-adreno8_bo.c`, `adreno8_bo_ready`). The case summary says that preceding predicate passed. The `0x1` is the memory-failed bit, which the supplied `adreno8_hfi_failed()` sets via `adreno8_hwsched_memory_failed()` (`02-adreno8_hfi.c`, `adreno8_hfi_failed`; `06-adreno8_memory.c`, `adreno8_memory_fault_bits` and `adreno8_hwsched_memory_failed`). It does **not** identify the original HFI failure cause.

**Not confirmed:** the exact failing branch. The supplied serial log has `hfi_failed step=23`, but not the preceding `adreno8_say` diagnostics; `02-adreno8_hfi.c` routes those through `printf`, defined there as `adreno8_say`.

Likelihood order, based on the code path and the reported GPU stall—not on a captured cause:

1. **GMU fault/init health test.** `adreno8_hfi_pump()` calls `adreno8_hfi_health()` before draining queues; it fails on `GMU_GMU2HOST_INFO` bit 15 or `GMU_FW_INIT_RESULT & GMU_FW_FAILED` (`02-adreno8_hfi.c`, `adreno8_hfi_pump`, `adreno8_hfi_health`). A stalled GPU makes this plausible, but the evidence contains no sampled IRQ/init values at the first failure.
2. **A queued fatal HFI message, especially 150.** The pump treats HFI 100/150 as fatal unless the context-fault path isolates it (`02-adreno8_hfi.c`, `adreno8_hfi_pump`, `received_id == 100 || received_id == 150`). An HFI 150 global GPU-hang report is compatible with EOP stuck at 288; it is not proven to have occurred.
3. **Corrupt queue indices/message length or an unexpected response.** `adreno8_queue_read()` can return `-1` for bad indices or a short message (`02-adreno8_hfi.c`, `adreno8_queue_indices`, `adreno8_queue_read`); the pump also rejects short ACKs, malformed TS_RETIRE, and unexpected START responses (`adreno8_hfi_pump`).
4. **Direct-ring ordinary-start guard.** `adreno8_hfi_poll()` has an early failure for `direct_ring && ordinary_attempted && !ordinary_started` (`02-adreno8_hfi.c`, `adreno8_hfi_poll`). That is a lower-ranked possibility only if this boot uses that path; the supplied log does not establish it.

**Minimal diagnostic change:** instrument the failure *before* calling `adreno8_hfi_failed()` in `adreno8_hfi_poll()`, and instrument each false return in `adreno8_hfi_pump()` / `adreno8_hfi_health()` with a compact reason code and the relevant values. At minimum capture:

- reason code; `GMU_GMU2HOST_INFO`, `GMU_FW_INIT_RESULT`, HFI control status;
- all three queue headers’ status/read/write/capacity and, on malformed data, the offending header/message words;
- fatal message ID, length, and first 9 words (or the existing HFI-150 dump);
- for HFI sends: ID, sequence, elapsed time, queue indices, and whether failure was enqueue, pump, ACK timeout, or negative ACK.

Use `annibale_gpu_diag21()` for the compact summary and retain the existing detailed `adreno8_say()` path. Add those diagnostics at `02-adreno8_hfi.c` functions `adreno8_hfi_health`, `adreno8_queue_read`, `adreno8_hfi_pump`, `adreno8_hfi_poll`, and `adreno8_hfi_send`. Do **not** add speculative MMIO writes. This should distinguish the branches on the next run; the current logs cannot.

## 2. Recovery validity and minimal safe change

**Confirmed behavior:** recovery performs software/state resets, then firmware/GMU/queues/tables, then `adreno8_hwsched_start()`, then `adreno8_step_gx_power()` (`04-annibale_gpu_dispatch.c`, `annibale_gpu_recover`). HWSCHED start sends three HFI 11 messages and then HFI 14 (`03-adreno8_hwsched.c`, `adreno8_hwsched_start`). The case summary reports HFI 11 ×3 succeeded and HFI 14 failed. The actual cause inside HFI 14’s `adreno8_hfi_send()` is absent from the serial log.

**What cannot be concluded:** the evidence does not prove that recovery is valid or invalid on SM8735 after this particular GMU/HW failure, nor that a GX/CX cycle is required. The shown recovery does not visibly power-cycle GX/CX before HWSCHED start; that ordering is a concrete concern, not a verified hardware requirement (`04-annibale_gpu_dispatch.c`, `annibale_gpu_recover`). A claim that a full power cycle, skipped HWSCHED start, or another reset sequence fixes it would exceed the evidence.

The case summary says K90 v0.3.9 adds `adreno8_space_clear_fault/sync` and `adreno8_hfi_quiesce()`, but the K90 source is not provided here, so neither the exact implementation nor its applicability can be checked. The shown onyx preflight already calls `adreno8_space_clear_fault()` and `adreno8_space_sync()` for the GPU space (`04-annibale_gpu_dispatch.c`, `annibale_gpu_recover`); it rejects GMU/secure-space faults rather than clearing them. Whether that matches K90 is unverified.

**Minimal, low-risk change now:** do not change reset/power ordering. Add failure classification inside `adreno8_hfi_send()` for HFI 14 and include it in `RECOVER_ABORT`: queue-write result and indices, elapsed/timeout, ACK status/data, pump failure reason, and GMU registers. The existing HFI send already distinguishes queue-write failure, timeout, and pump failure in its `adreno8_say()` output (`02-adreno8_hfi.c`, `adreno8_hfi_send`); make those outcomes visible in diag21 rather than inferring from `hfi_failed step=23`.

Also record the recovery stage and `adreno8_memory_fault_bits()` immediately before and after each reset stage. The current abort log includes stage and fault bits (`04-annibale_gpu_dispatch.c`, `annibale_gpu_recover_abort`), but not the HFI state that explains HFI 14.

**Recovery verdict:** treat recovery as **unproven and currently failing**, not as the primary fix target. First determine why HFI 14 fails. A new power-cycle sequence is a higher-risk change: it could affect the running BootUI/Metal path and would write hardware state without evidence that it is the required sequence. If failures show the GMU remains wedged after the existing reset sequence, then compare a documented K90 quiesce/reset sequence before changing power ordering.

## 3. IB BO lifetime: plausible, not established

The hypothesis is **plausible and not ruled out**. `adreno8_context_submit_slot()` validates that an IB is mapped, then writes its address/length into the context queue; it does not take a BO reference or attach a release callback (`07-adreno8_context.c`, `adreno8_context_submit_slot`). `adreno8_bo_unmap()` explicitly does not wait for GPU completion and relies on its caller to have waited (`05-adreno8_bo.c`, `adreno8_bo_unmap`). `adreno8_bo_release()` clears the reservation after ownership checks but has no fence check (`05-adreno8_bo.c`, `adreno8_bo_release`). Thus safety depends on the omitted `AnnibaleGPUMemory.inc` free path actually waiting for every submission that could read the BO.

The log supports checking this: submissions 282–289 name IB address `0x1fe820000`, and the history reports that address as released and later live again. But the later CP IB register is not proof of the active fault address: the case summary explains it came from the hang dump reading `CP_IB1_BASE_PIPE` after recovery. The evidence also does not map handle 497/514 to each fence, nor prove whether a release preceded the EOP stall. So this is a serious lifetime audit target, not a confirmed root cause.

**Check/falsify it:**

- In `AnnibaleGPUMemory.inc` `freeBuffer()` and submit/reclaim paths, trace the exact BO/address, process, submit timestamp(s), and the fence used as the retirement barrier. Verify that every IB referenced by a submission is retained until EOP reaches that submission (or later), including all IBs in a multi-IB submit.
- In `adreno8_bo.c`, correlate `bo_note_reserve`, `bo_note_release`, `adreno8_bo_unmap`, and `adreno8_bo_release` with the same address and fence. Instrument release with `last_submitted` and observed EOP. A release with `EOP < last_use_fence` confirms the lifetime violation; repeated runs with release always after EOP falsify this specific hypothesis.
- Keep reserve and release records distinct for reused addresses. The current BO history records address/size/PID/time and read-only status, but not the submission fence that last used the reservation (`05-adreno8_bo.c`, `struct bo_record`, `bo_note_reserve`, `bo_note_release`).

**Minimal fix if confirmed:** in the user-client free path, wait for the maximum fence that referenced the BO before unmap/release; if the client already tracks that fence, correct the missing/incorrect barrier there. If it does not, add a small BO-use record keyed by reservation and update it at submit time for every IB address range, then reject/defer release until that fence retires. Do not make `adreno8_bo_release()` infer retirement from an address or CP register. A global “drain GPU on every free” is simpler but much more disruptive to latency and BootUI/Metal throughput.

## 4. Backport priorities

Because K90 v0.3.9 files are not included, these are **priorities for comparing/backporting**, not claims that a specific K90 patch is correct. Preserve the current HWSCHED/Annibale architecture; do not wholesale replace the onyx route.

| Priority | Candidate | Evidence and safety |
|---|---|---|
| **1 — diagnostics, very low risk** | HFI failure classification and retained last-HFI words/debug-queue snapshot; expose the snapshot through the existing GPU fault diagnostic path/sysctl if the K90 implementation supports it. Target `02-adreno8_hfi.c`: `adreno8_hfi_health`, `adreno8_hfi_pump`, `adreno8_hfi_send`, `adreno8_hfi_poll`, plus the existing `adreno8_hfi_dump_queues`/post-mortem. | Directly addresses the missing cause in this incident. Add read-only capture first; avoid changing queue semantics. Existing onyx code already has `adreno8_gmu_post_mortem()` and queue dumps (`09-adreno8_gmu.c`, `adreno8_gmu_post_mortem`; `02-adreno8_hfi.c`, `adreno8_hfi_dump_queues`). |
| **2 — recovery hygiene, low-to-moderate risk** | Compare/backport HFI quiesce/reset-state handling only after verifying K90’s preconditions and its ordering against onyx’s reset functions. Target HFI reset/quiesce and the recovery sequence in `04-annibale_gpu_dispatch.c`, `annibale_gpu_recover`. | Current recovery gets through firmware, GMU, queues, tables and fails at HFI 14 per the case summary. That supports investigating stale HFI/GMU protocol state, but does not prove quiesce fixes it. Avoid power/reset writes until traced and reviewed. |
| **3 — context and BO lifetime correctness, moderate risk** | Compare context reset/rebind and BO release/fence handling. Target `07-adreno8_context.c`, `adreno8_context_reset_for_recovery` / `adreno8_context_rebind_for_recovery`; `05-adreno8_bo.c`, unmap/release; and the omitted `AnnibaleGPUMemory.inc` free/submit path. | Context reset sets SOP/EOP to `last` and clears queue indices (`07-adreno8_context.c`, `adreno8_context_reset_for_recovery`); the case summary correctly warns that post-reset `retired=290` is not the original EOP. The BO code depends on caller-side retirement before unmap. Backport only a demonstrated lifetime or reset fix; changing timestamp semantics risks fence behavior. |
| **4 — GMU/PM/clock policy, defer** | Compare K90 GMU, unit wake/sleep, bus-rest and governor changes only if the HFI capture indicates a power/clock/firmware-liveness issue. | The supplied log has no captured GMU status at the initial failure. The `adreno8_hfi.c` excerpt includes speed-policy code and a DCVS path, but no evidence ties it to this failure. Broad PM changes have the highest risk of regressing BootUI/Metal. |

**Recommended next build:** add the HFI reason/register/queue diagnostics first, plus BO release-vs-EOP fence logging if it can be added without changing ownership. Keep the existing recovery sequence and clocks unchanged for that run. This yields evidence for both the HFI trigger and the BO lifetime question while minimizing risk to the currently working boot-time rendering path.
