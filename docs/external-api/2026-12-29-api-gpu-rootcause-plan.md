# 外部 API 分析：Give a concise, ranked, minimal patch plan (<=1800 words, code sketches only for exact changed lines) for the Adreno 825

- 时间：2026-12-29 08:07:13
- 模型：`gpt-6.1-sol`（`https://api.hzapi.vip/v1/responses`，store=false，只读分析）
- 输入材料：
  - `/Users/ht/WorkBuddy/onyx-ios26/docs/analysis/2026-12-29-gpu-unmap-range-rootcause.md`
  - `/Users/ht/WorkBuddy/onyx-ios26/docs/external-api/2026-12-29-github-gpu-research.md`
  - `/Users/ht/WorkBuddy/onyx-ios26/docs/external-api/2026-12-29-gpu-evidence-packet.txt`
- usage：`{"input_tokens": 14287, "input_tokens_details": {"cached_tokens": 14141, "cache_write_tokens": 0}, "output_tokens": 1620, "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 15907}`

---

## Ranked minimal patch plan

**Evidence boundary:** The local packet supports the zero-address reap failure and documents `NO_RANGE` plus a separate SMMU-fault run. It does **not** establish that a write-permission race is the root cause, or that any GitHub technique is validated on this SM8735. Keep each change isolated; do not combine allocator or TLB experiments with the lifecycle fix.

### 1. Stop `reap()` from unmapping an unmapped BO — confirmed, lowest risk

**Patch** — `iokit/Kernel/AnnibaleGPUMemory.inc`, `AnnibaleGPUUserClient::reap()`, line 161:

```c
} else if (left->address != 0 && !gpuReleaseMapping(left->address, left->size)) {
```

This matches `freeBuffer()`’s existing `b->address != 0` guard at lines 119–123. Refused maps leave `b->address == 0` (`napBoMap`, source lines 387–396 in the root-cause document); a busy buffer can retain that zero address in `fLeft` (lines 105–114), and `reap()` currently releases it unconditionally (evidence packet lines 147–164). The resulting `bo_range(0,size)` failure calls `bo_fail("unmap range")` (`adreno8_bo.c:554–558`), which stops BO submissions (`:25–30`). Logs show this sequence with `fault_bits=0` (diag27 lines 9714–9718; same pattern in diag34 lines 11014–11028).

**Fixes:** The local `address=0` → `unmap range` escalation only. It does not make refused mappings succeed or establish the cause of `NO_RANGE`.

**Risk:** Low; preserves mapped-buffer release and avoids a bogus unmap. No new hardware writes. BootUI/Metal risk is limited to changed deferred-free behavior for unmapped buffers; verify memory/surface reclamation remains correct.

**Falsification test:** Replay the same workload that previously produced `NO_RANGE` and busy zero-address `fLeft` entries. If it still logs `BO_FAIL what=unmap range` for `addr=0`, the guard is absent, ineffective, or another caller is issuing zero-address unmaps. Check that no mapping release is attempted for those entries and that normal mapped-buffer reap continues.

### 2. Add a defensive zero-address rejection at unmap — secondary containment

**Patch** — `bsd/dev/adreno8/adreno8_bo.c`, `adreno8_bo_unmap()`, before the range check at line 558:

```c
if (address == 0) return false;
```

This prevents a zero address from reaching `bo_range()` and being escalated through `bo_fail()`. Prefer the reap guard as the primary fix: this fallback may cause callers that treat `false` as a release failure to retain resources or report an error.

**Fixes:** Accidental zero-address unmap escalation from any caller, not only `reap()`.

**Risk:** Low hardware risk; possible lifetime/retention behavior change for unexpected callers. Review every caller’s handling of `false` before landing. No BootUI/Metal execution claim is supported by this evidence.

**Falsification test:** Instrument/count zero-address unmap calls and exercise the same workload. If a zero-address call still produces `BO_FAIL what=unmap range`, the guard is not on the active path. If the guard prevents the BO failure but creates repeated retained-buffer reports, remove this redundant patch or fix that caller’s ownership path.

### 3. Diagnose `NO_RANGE` before changing allocation policy — evidence-backed problem, incomplete cause

**Patch:** No allocator behavior change yet. The evidence shows `refused (2)` and zero-address frees (diag27 lines 7769–7770, 8208–8210, 9714–9715), while `adreno8_bo_reserve_at()` returns `NO_RANGE` for invalid range or occupied-page conflict (`adreno8_bo.c:397–448`, root-cause document). The packet does not expose which branch occurred: `adreno8_say()` diagnostics are missing from the capture (root-cause document §3). Add capture-visible diagnostics for the refusal reason and requested range using the project’s existing logging path; do not infer fragmentation from refusal code alone.

**Cross-check:** K90 G33 reports a 512 MiB cursor window and contiguous-allocation fragmentation, but its cited measurements are from that project, not this device; local `BO_WINDOW` and cursor behavior are visible at `adreno8_bo.c:139–145, 348–389`. G33’s `gpu_keep=0` result is a useful *single-variable experiment*, not proof that changing retention is safe or sufficient here. The dispatch’s address-space statistics are stubbed to zero (`annibale_gpu_dispatch.c:118–124`), so do not use them as live allocator measurements.

**Fixes:** Better distinguishes range validation from reservation conflict and makes a later allocator proposal testable.

**Risk:** Logging-only change; avoid high-volume logging that perturbs timing.

**Falsification test:** Capture each refusal’s requested address/size, range-check result, and conflicting reservation (if applicable). If failures are not conflicts and do not correlate with contiguous free-space limits, the G33 fragmentation explanation is falsified for those events. Only then consider a narrowly measured retry/placement policy.

### 4. Treat SMMU write-permission race as unconfirmed; do not yet alter TLB policy

The local evidence has a distinct SMMU fault in diag26: `fault_bits=0x2`, `fsr=0x8` (diag26 lines 7386–7388), and says `adreno8_tlbiva=0` changed the observed failure to `unmap range`, not that it fixed the GPU (`adreno8.c:107`, `:426–427`; root-cause document §5). That is **not** evidence of a write-permission race. The local unmap failure has `fault_bits=0` and occurs before an SMMU operation (root-cause document §§1–2).

Adreno830’s `sync_after_map` practice and drm/msm’s TLB-operation work justify investigating map publication/invalidation, but do not establish a needed change here. Locally, `adreno8_bo_commit()` publishes changed PTEs and fails on synchronization error (`adreno8_bo.c:510–517`); `adreno8_space_publish_range()` cleans PTEs then invalidates (`adreno8_smmu.c:415–440`), with range or ASID paths both waiting for `TLBSTATUS` (`:1208–1229`, `:606–621`). ArmSmmu4K transaction/threshold patterns and HakiOS G13’s ignored-status warning are comparative research, not local findings; this implementation checks the sync result.

**Patch:** None until a permission fault is attributed to a mapped page and timing window. In particular, do not add unconditional `TLBIASID` writes or change write permissions speculatively.

**Falsification test:** Collect repeated fault snapshots plus the target IOVA’s PTE and map/commit/unmap/sync timestamps. The race hypothesis is falsified for a repro if the faulting PTE was not writable at the relevant time, or if faults persist despite confirmed map publication and successful sync preceding submission. It gains support only if a faulting write targets a correctly intended writable mapping during an identifiable publication/invalidation interval. BootUI/Metal risk for untested TLB or permission changes is high; keep them out of the first patch set.
