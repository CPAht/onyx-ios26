# 外部 API 分析：onyx (SM8735/Adreno825) HackiOS iOS 26.6.2 (23G90) port: opening an app (Preferences) starts the SpringBoard launch tran

- 时间：2026-12-29 11:00:43
- 模型：`gpt-6.1-sol`（`https://api.hzapi.vip/v1/responses`，store=false，只读分析）
- 输入材料：
  - `/tmp/p3-mat/00-brief.md`
  - `/tmp/p3-mat/log-d44-openapp.txt`
  - `/tmp/p3-mat/log-d45-openapp.txt`
  - `/tmp/p3-mat/nmv2-summary.txt`
- usage：`{"input_tokens": 8949, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0, "cache_write_tokens_details": {"ttl_30m_tokens": 0, "ttl_12h_tokens": 0}}, "output_tokens": 3215, "output_tokens_details": {"reasoning_tokens": 733}, "total_tokens": 12164, "attribution": {"items": {"msg_0b2d444e06b6a1a2016b332220821c87d0a9d86618da1da81f": {"input_tokens": 8721, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0, "content": [{"input_tokens": 8721, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0}]}, "msg_0b2d444e06b6a1a2016b33222e341c87d0a51bb9592471f844": {"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 2482, "content": [{"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 2482}]}, "rs_0b2d444e06b6a1a2016b332220fdd887d0ad5f009e292478ed": {"input_tokens": 2, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 516}, "rs_0b2d444e06b6a1a2016b33222a554487d089c50a8f56c7e0d1": {"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 217}}, "request_fields": {"instructions": {"input_tokens": 226, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0}}}}`

---

## 1. Ranked hypotheses

**The evidence does not establish a confirmed root cause.** It establishes that SpringBoard began a launch transition and that the target process was alive afterward: `log-d44-openapp.txt` has `openApplicationWithBundleID returned 1`, the brightness fade, the Switcher appearance-transition warning, and `Preferences[272] ... started as uid 501`. The same excerpt shows repeated BackBoard event-delivery cycle warnings. None of those observations proves whether the app published a usable scene, rendered a frame, or completed the FrontBoard handshake.

1. **App-side scene activation / FrontBoard–FBScene handshake fails or stalls — highest priority.**  
   A running Preferences process plus a transition that remains at the card is consistent with SpringBoard having started launch but not receiving the scene/activation progress it needs. The supplied evidence contains no scene-ready, scene-connection, or activation result: `log-d44-openapp.txt` shows process start and transition symptoms, but no such lifecycle records.  
   **Falsifier:** show Preferences’ threads progressing through UIKit/scene activation and a connected/active scene while its visible surface is still not presented. Conversely, a blocked thread or absent scene activation after process start supports this hypothesis.

2. **Injected dylib constructor or early UIKit/dyld interaction stalls the app — plausible and close behind.**  
   Preferences is listed for injection of `libannibale-sb26.dylib`, `libannibale-app.dylib`, and `libannibale-statusbar.dylib` in `nmv2-summary.txt` (“which procs got libannibale-sb26 injection” and “onxy inject.conf” excerpts). That makes injection a concrete differentiator from a normal app launch, but the evidence does **not** show that any constructor ran, hung, or crashed. The app is reported alive and no Preferences crash is reported in the supplied excerpts (`00-brief.md`, “What fails”).  
   **Falsifier:** a Preferences thread snapshot showing execution beyond constructors into normal UIKit/scene work, plus explicit constructor-entry/exit instrumentation. A thread parked in a shim/loader path, or constructor entry without exit, supports it.

3. **SpringBoard-side transition/Switcher state is wedged — plausible.**  
   The `Unbalanced calls to begin/end appearance transitions for <SBSwitcherViewController>` and repeated `[EventDelivery] cycle detected between [242-8] -> [242-3]` are direct transition/event-path symptoms (`log-d44-openapp.txt`). They could be causes or consequences of the app failing to activate; the log does not establish ordering or causality.  
   **Falsifier:** demonstrate a healthy active Preferences scene and first-frame presentation while the Switcher remains in the stuck state. That would shift the fault toward SpringBoard’s transition/presentation state rather than app activation.

4. **Sandboxed app Metal / IOSurface / accelerator-port path fails — possible, not currently evidenced for Preferences.**  
   SpringBoard, BackBoard, and other daemons create devices and submit work (`00-brief.md`, “What works”; `nmv2-summary.txt`, device-creation and per-pid summaries). That does not establish that Preferences creates a device: the brief explicitly says app-process `fprintf(stderr)` diagnostics go to `/dev/null`, so missing `[NM-V2 pid=...]` lines are not evidence either way (`00-brief.md`, NOTE). The observed `NO_RANGE` refusal is a single 256-KB mapping refusal with substantial free space (`log-d45-openapp.txt`; `nmv2-summary.txt`, “BO reserve refusals”), and is not tied to Preferences. The camera pipeline failures are explicitly in cameracaptured and use formats 540/543 (`nmv2-summary.txt`), not evidence of a Preferences failure.  
   **Falsifier:** trace a Preferences accelerator-port/device request and its result, then correlate its IOSurface/BO map and submit/fence activity with the stuck launch. No app GPU request while the app is blocked would substantially weaken this hypothesis; successful app submits/fences and a valid surface would weaken it further.

5. **Missing rootfs service or entitlement (RunningBoard/FrontBoard/mobilegestalt, etc.) — lower priority absent a specific denial.**  
   The supplied evidence has no Preferences-specific service lookup failure, entitlement denial, or FrontBoard error. `log-d44-openapp.txt` does show `mobileinstallation=no-answer` and `poster_service=absent`, but those are probe results, not demonstrated causes of this launch. The `aonsensed` crash is explicitly unrelated in `00-brief.md`.  
   **Falsifier:** capture a Preferences-specific `deny`, failed XPC/service lookup, or RunningBoard/FrontBoard rejection at launch time. Successful scene registration and activation would weaken this hypothesis.

## 2. Next live diagnostics, in priority order

Run one command at a time through `tools/sxnu_control.py SHELL`; each command below is under the 40-byte annsh limit. Use the **current** Preferences PID, not the old `267`/`272` values (those are from `00-brief.md` / `log-d44-openapp.txt`).

1. `ps`  
   Establish current SpringBoard, BackBoard, Preferences and relevant service PIDs. The supplied logs show PID reuse across launches (`Preferences[267]/[272]` in `00-brief.md` and `log-d44-openapp.txt`), so don’t assume either remains valid.

2. `process <PreferencesPID>`  
   Capture the app’s process state while the white card is present. Repeat after a short delay; a stable non-exiting process is not by itself proof of a healthy scene.

3. `threads <PreferencesPID>`  
   Capture all thread states at the stuck card. This is the best available low-risk discriminator for an early constructor/UIKit stall versus a process that is running but awaiting scene/service work.

4. `maps <PreferencesPID>`  
   Check whether the expected injected libraries and relevant Metal bundle mappings are present. A mapping proves presence, not successful initialization or execution.

5. `threads <SpringBoardPID>`  
   Compare SpringBoard’s thread state during the stuck transition; specifically look for a blocked or repeatedly cycling transition/event path. The event-cycle and Switcher warnings in `log-d44-openapp.txt` justify collecting this alongside the app snapshot.

6. `process <SpringBoardPID>`  
   Record SpringBoard state and compare it with the app process snapshot.

7. `threads <backboarddPID>`  
   Check whether BackBoard is blocked during the same interval; this is relevant because the fade and event-cycle messages in `log-d44-openapp.txt` are from BackBoard.

8. `maps <SpringBoardPID>`  
   Confirm the SpringBoard injection/mapping baseline against Preferences. It will not prove that SpringBoard’s transition code is correct.

For each snapshot, preserve the raw USBCDC output and timestamp it relative to the tap/openapp action. Repeat the app `process`/`threads` pair while the card is still stuck; a single snapshot can miss a transient stall. annsh’s listed verbs do **not** include unified-log querying, XPC introspection, or arbitrary execution (`00-brief.md`, “Constraints”), so these commands cannot directly prove an FBScene handshake result. They narrow the issue to process/thread/mapping state; use targeted instrumentation for the missing lifecycle signal.

## 3. K90 v0.3.9 comparison targets

The supplied evidence names the K90 tree and component families but does **not** include its source files, function names, or line numbers. I cannot responsibly claim exact K90 symbols or prescribe a verified diff. In that tree, compare these narrow paths and call sites against onyx:

- **Kernel `hackios-xnu-kernel/bsd/dev/annibale`:** find the NativeAdrenoABI v2 tunnel dispatch and compare the accelerator-port lookup/authorization, per-client state, BO import/map, submit, and fence completion paths. The specific evidence to correlate is the app-process path that is currently unobserved, versus the known successful daemon device creation/submit paths in `nmv2-summary.txt`. Also compare the VA reservation failure handling around the logged `reserve-at NO_RANGE` / `bo map ... refused (2)` event (`log-d45-openapp.txt`). Do **not** change the allocator or add hardware writes based on that isolated event.

- **`libannibale-sb26` shim:** inspect its constructor and every Preferences-specific hook, especially any SpringBoard/PosterBoard behavior that is also injected into Preferences. Compare injection order and conditional process/bundle filtering. The injection list confirms Preferences is a target (`nmv2-summary.txt`), but gives no evidence that a particular hook is responsible.

- **`libannibale-app` and `libannibale-statusbar` shims:** inspect constructor entry/exit and Preferences-specific UIKit/status-bar hooks. Their inclusion in Preferences’ injection set is concrete (`nmv2-summary.txt`); whether either blocks launch is unknown.

- **`NativeAdrenoMetalV2.mm`:** compare device initialization from the accelerator port, error propagation, IOSurface-backed resource import/map, command-buffer submission, and fence wait/return behavior. Add Preferences PID-tagged observation before considering behavior changes. Daemon success does not prove a sandboxed app’s port, surface, or mapping path works (`00-brief.md`, “What works” and stderr NOTE).

A K90-to-onyx change should be made only after a specific mismatch is tied to the live failure. The evidence supports comparing these paths; it does not support guessing a K90 fix or copying an unverified hardware/allocator change.

## 4. Minimal instrumentation patch

**First choice: add observational logging at the existing AnnibaleGPU ABI dispatch boundary**, not speculative GPU register/SMMU changes. In the file/function that dispatches NativeAdrenoABI v2 requests under `bsd/dev/annibale`, log a compact record on device-create/port lookup, BO import/map, submit, and fence-wait entry/return:

```text
pid, request/opcode, port or handle, rc, size/iova if applicable
```

Include both entry and return for potentially blocking operations. This directly tests whether Preferences reaches the kernel GPU tunnel, and whether a request fails or remains outstanding, without changing allocation or submission behavior. Use the existing kernel log mechanism and rate-limit or restrict records to the Preferences PID / relevant request classes to avoid flooding. The evidence shows that the current NM-V2 stderr channel is unavailable for app processes (`00-brief.md`, NOTE), while kernel-side BO and submit diagnostics are visible in the supplied logs (`log-d44-openapp.txt`, `log-d45-openapp.txt`).

If kernel records show **no** app GPU requests, add a small shim-side lifecycle trace to the existing injection code: constructor entry/exit plus the earliest available scene/activation callback entry/return, tagged with PID and bundle ID. Route it to a channel actually collected for app processes; do **not** rely on `fprintf(stderr)`, because the brief says Preferences stderr goes to `/dev/null`. Keep the patch observational and avoid changing hook order or return values.

This instrumentation cannot, on its own, prove an FBScene handshake if the shim has no relevant lifecycle hook. In that case the next useful evidence is a Preferences thread snapshot plus a trace at the existing FrontBoard/scene boundary; do not infer handshake success or failure merely from the white card. **BootUI/Metal risk:** the kernel patch should only log and should leave the frozen K90/GP route, allocator, and hardware programming unchanged. Even logging can perturb timing, so keep it filtered and short. Dylib instrumentation can affect launch timing; limit it to a few lifecycle records and avoid changing constructor or callback behavior.
