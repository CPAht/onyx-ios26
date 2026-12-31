# 更新日志

## 1. 版本策略

- 当前处于 bring-up 阶段，每次真机轮次一个版本，版本号与镜像名里的 `diagN` 对应；
- 版本号只反映「这一轮改了什么」，不代表可用性；
- 每个版本记录：改动、产物 sha256、真机判据结论、已知问题；
- 已上机与未上机必须分开写，未上机的版本标 **未验证**。

## 2. 版本

### v0.5.0-touchid-v8–v18（2026-12-31，**设置页 Touch ID 文案已实现；添加指纹仍失败，v18 诊断待验证**）

**改动**

- **QTEE / Goodix 基础层**：新增 `drivers/board/onyx_qtee.c`、`onyx_qtee_compat.inc`、`onyx_qtee_fs.inc`、`onyx_qtee_persist.inc` 与 `onyx_fp.c`、`onyx_fp_abi.h`；实现 `/dev/xiaomi-fp`、`/dev/onyx-fp`、K90 兼容 `ANNIBALE_FP_IOC_*` ABI、Goodix `1000/1001/1002` 命令和触摸→FOD 坐标钩子；root 放入 `/fw-fp/gfonyx.*` 与 `/fw-fp/keymaster64.*`。
- **KeyMint / Gatekeeper**：v13 打通 KeyMint 3 HMAC sharing（`0x220e`/`0x220f` → gfonyx `1000/10`，真机 `hm=0`）；v14 新增 `onyx_fp_gk.inc`，实现独立 uid=501 Gatekeeper、`/private/var/annibale/fingerprint/gk_ios_501.bin` 持久化结构、`preEnroll(1000/2) → verify(69 B token) → 1000/3 → postEnroll(1000/4)`；v17 修正 KeyMint 命令表映射（基址 `0x65578`，项 `{u32 cmd,u32 flags,u64 handler}`；`0x21001→0x5758 enroll`、`0x21002→0x620c verify`、`0x21003→0x6588 delete_user`、`0x21004→0x6640 delete_all`）。
- **用户态与 UI**：`userland/bkdm1/` 构建 `libBKDM1.dylib`；`components/fingerprint/fod_hud.m` 构建 `libhakios-fod.dylib`（`com.annibale.fp.hud` 0/1/2 白色指示圆盘 + 亮度 1.0 + `[fp-ui]`/`[ui2]` HUD）；`faceid.m` 在 `/arm-io/mesa` 存在时让位 Touch ID；v15 改 `mg_extra.c`，`mesa=1` 时移除 `PearlIDCapability`，设置首页标题变为「触控 ID 与密码」。
- **v18 诊断（仅诊断，不改逻辑）**：`onyx_qtee_fs.inc` 记录 `gk_sfs_file` open/O_CREAT/get_errno 及 fs/rpmb/time/gpfs 调用增量；`fp_gk_load_or_enroll()` 在 `0x21001` 发送前清零并快照，返回后打包进现有 HUD 字段，不重编 root。

**产物**

| 产物 | 大小 | sha256 |
|---|---:|---|
| `out-v18-gkdiag/boot-ios-avb.img`（已刷 `boot_b`，待验证） | 100,663,296 B | `05edb767765380b60928c4395e3e34309f4db3ab68f03cc0aa00f5664b4c9f80` |
| `out-v18-gkdiag/boot-ios.img` | 66,568,192 B | `31524bde8ae50f65b3df46fba634860fb44270820e1a181842098cc04027d731` |
| v18 内核 `mach.development.bcm2837` | 22,363,048 B | `cea61212c6e0135939f24a071bd33715391de9daea35d6b8ff0bd10e8f486e2c` |
| `root26-darwin-v15.apfs`（v15–v18 复用） | 31,617,024 B | `4bb5b2fc474feba87c5262f6a67dd4bd49e5cc25cea91cc4a2328af51d493178` |
| `bin/mg_extra`（v15 标题修复） | — | `4b56a004917c9b7b8309e4b05e6983180f0a9a4164886b23ab13026ddb7e5786` |
| `lib/libhakios-fod.dylib` | — | `51bb94289014f33af3c78d492b7e96b1188757a7da509c12baa5e589d9cb60f0` |
| `out-v17-gkcmd/boot-ios-avb.img` | 100,663,296 B | `96997f61e7dfd5ab3f0412720220ef1a1a720199ffb38109a3c5f5053c411841` |

**真机结论**

- v9：设置二级页出现「触控 ID 与密码」「添加指纹…」，点击立即失败（`errno=100` 失败页）。
- v13：Goodix HMAC handoff `hm=0` 成功；v15：设置首页标题由「面容 ID 与密码」变为「触控 ID 与密码」。
- v17：已进入 KeyMint Gatekeeper enroll handler `0x5758`，返回 `-30`：`[ui2] k=-30/1016/3 hm=0 g=-30`，`enroll begin errno=100 ta=0 stage=0 derr=0`；失败点收敛到 `gk_get_user_data_uid → gk_storage_init → gk_is_sfs_file_present / qsee_get_uptime / qsee_kdf`，第一嫌疑是 FS listener 返回 POSIX `ENOENT=2` 而 TA 期望 `4`。
- v18：2026-12-31 13:25 刷入 `boot_b` 并回读一致，**尚无真机结果（未验证）**。
- **未做到**：指纹未录入成功、无模板/持久化验证、无匹配与锁屏解锁、无真实局部 HBM；Wi‑Fi/蓝牙仍未修好。逐轮细节与下一步见[当前总体进展与 Touch ID v8–v18 状态](docs/progress/2026-12-31-touchid-v8-v18-status.md)。

### v0.4.0-v7-touch2（2026-12-30，**已真机进系统；Wi‑Fi/蓝牙/指纹未完成**）

**改动**

- 双系统持久引导：`boot_b` 写入 v7-touch2 镜像并设置活动槽 `b`；HyperOS 启动后由 `tools/dual-boot/ios-hyper-service-onyx.sh` 自动切回 `b` 槽（8 MiB 处校验 `IOSHBOOT` 标记，可用 `/data/adb/ios-hyper.off` 关闭）。
- loader：补回 `LOADER_CFLAGS="-DPAYLOAD_BASE=0xA8000000ULL"`（默认 `0xF0000000` 会导致 `XNULOADER v3 | UEFI recovery / no XNUP payload`）；重编 v7-touch2 loader 并用 `mkpayload.py --menu 0f100000:101:8 --autoboot boot_b` 打包。
- 菜单触控：`menu_touch.c` 校准从只读 12 帧改为最长等 1.5 s、跳过手指帧并在菜单循环每 20 ms 重试；`autoboot.c` 改为 Mi8 风格菜单，点卡片只选中、点启动按钮才启动。
- 内核离线构建：`wlfw_ath11k.h` 生成并编入 `wlfw.o`；`lx`/`ath12k` 目标文件构建完成；`root26-darwin.apfs` 重建。
- 指纹：完成 Android 侧只读取证与 onyx KeyMint/HAL 方案；**未写适配代码**。

**产物**

| 产物 | sha256 |
|---|---|
| `boot-ios-avb.img`（v7-touch2，已刷 `boot_b`） | `4d4a82d0b7101fa4af7b116496879576c5f7f96b4199ab3c5505f48816b3c042` |
| `loader-menu-mi8-v7-touch2.bin` | `0fbf56f848be51345660fb87f0759eebed180584cc15dd9e722721cd38c1fe95` |
| `ios-hyper-service-onyx.sh` | `9b38a4e8a1713b045545b5941c9e8925a08cb375ba5d5e7ec4089680acc4d795` |
| `mach.development.bcm2837`（12-30 14:47，含 `wlfw.o`） | `19189a85e9d63d4914bff32958ede9000f2965487610e5a422739a790868ae8a` |
| `root26-darwin.apfs`（12-30 16:02） | `3a550c7c3bf8f3f74f7361c2f48e4d996ca5392234c719e2d804162825d8edaf` |
| 刷 v7 前 `boot_b` 备份 | `9db60e3e0520283701349c32acca7ec851615515ba15f337940f830a183c57a5` |

**真机结论**：用户实拍确认双系统菜单显示，并确认可以进入 iOS；SIM 卡可显示。Wi‑Fi 开关可开/关但搜不到网络/连不上；蓝牙打不开；指纹尚未适配。详见[持久双系统与无线/指纹现状](docs/progress/2026-12-30-persistent-dualboot-v7-and-peripheral-status.md)。

### v0.3.1-diag35 / diag36g（2026-12-29，**已验证 PASS**）

**改动**（内核 `b2fd8d6`，[补丁 `0036`](patches/kernel/0036-onyx-stop-zero-address-reap-unmap-from-killing-BO-st.patch)）

- `AnnibaleGPUMemory.inc` `reap()` 跳过 `address=0`；`adreno8_bo_unmap(0)` no-op（不再 `bo_fail("unmap range")`）；
- `NO_RANGE` 细因写入 USBCDC（`why=range|conflict`、`hold/free/runs/longest/span`）；未改分配策略与 TLB 策略。

**产物**

| 产物 | sha256 |
|---|---|
| `mach.development.onyx-diag35` | `fcc255017da0f324d86d0310d8987332ceff25774078de3f4968866fcb3b6844` |
| `boot-ios26-onyx-diag35.r54.img` | `5e71f7c6cf58aff552f2d311ba79bd21109bb06e0b16f0dad9277943e3375bab` |

**判据**：`check_capture.py` PASS，`BO_FAIL=0`、`wrc=0`（83 次，diag36g 77 次）、`diag18 A825 TRUTH=3`、`Overlay didFinishFirstBoot=1`；`NO_RANGE why=conflict want=0x1bf9f0000`（`free=11877MB`），证伪碎片耗尽。
**合并臂**：diag36 / 36a–36e 0 字节，diag36g（原 cmdline + NUL 后追加不可见 token）PASS；0 字节归因 `sensors_onyx=1` / `mesa_onyx=1` / `modem=1`，未验收。详见 [GPU 修复与合并测试](docs/progress/2026-12-29-gpu-fix-api-github-merged-test.md)。

### v0.3.1-diag26 / diag31–diag34（2026-12-29，**GPU PASS / B3 未验收**）

- diag26 SMMU `fsr=0x8` 竞态单独复跑 PASS，未归因，不改 TLB 策略；
- B3 AW8697 probe 日志移至 USB CDC 后，diag32 抓到 `addr_w addr=0x5a reg=00 byte=0xb4` NACK；修 `aw_line()` 开漏 IO bit、GPIO38 复位极性、`aw_bus_delay()` 2→5 µs（[补丁 `0034`/`0035`](patches/README.md)），diag33/34 仍 NACK；Android 只读证实 `awinic_haptic 5-005a` 正常。详见 [B3 分步诊断](docs/progress/2026-12-29-b3-step-diagnosis-and-diag26-rerun.md)。

### v0.3.0-diag27–diag30（2026-12-29，**GPU PASS / B2、B3 未验收**）

- `adreno8_tlbiva=0` A/B 消除 SMMU 写权限故障并转出 `unmap range` BO 故障；diag29/30 GPU 判据 PASS；B2/B3 未取得有效运行态日志。详见 [diag27 A/B 与外设批上机](docs/progress/2026-12-29-gpu-ab-and-b2-b3-ondevice.md)。

### v0.3.0-diag18–diag26 与 K90 路线外设（2026-12-28～29，**离线落地 / 部分上机**）

- GPU 故障遥测、USBCDC SXNU1 控制通道、自动重启（[补丁 `0024`](patches/kernel/0024-onyx-diag18-25-gpu-truth-fault-chain-usb-control-auto-reboot.patch)、[`0025`](patches/usbcdc/0025-onyx-diag23-25-usbcdc-shell-reboot-pump.patch)）；
- K90 v0.3.9 全源码逆向与 B1–B8 离线移植：[`0026`](patches/README.md)–`0035` 覆盖 B2 背光/手电、B3 AW8697、B4 传感器岛、B5 指纹 ABI/TA、B6 BT UART、B7 基带 PAS；B8 相机寄存器真值见 [`docs/analysis/2026-12-28-b8-camera-register-truth.md`](docs/analysis/2026-12-28-b8-camera-register-truth.md)；
- 外部 API 只读分析与 GitHub GPU 调研结论见 `docs/external-api/`。

### v0.3.0-diag17（2026-12-28，**已由 diag19/20-a/diag35 等后续轮次验证**）

**改动**

- `backend-xnu-adreno` 全路径改用运行时内核页（onyx 16 KB）：IOVA 分配器、owned/host import、PM4 ring、IB1/IB2 上传、`align_log2`；
- 删除 `NativeAdrenoMetalV2.mm` 的 `DRAW-SKIP` / `DRAW-SKIP-IDX` 调试门；
- 新增 `tools/apfs_inject.py`，把 dylib 原位注入 APFS 系统卷。

**产物**

| 产物 | sha256 |
|---|---|
| `NativeAdrenoMetalV2.diag17.dylib`（16,402,832 B） | `ffb922d337981092d1cf3891fb8f00ae6c991b29455528b2c8d30c67135c4572` |
| `root26-helper-onyx-fw-diag17.apfs` | 读回校验与 dylib 一致 |
| `boot-ios26-onyx-diag17.r54.img`（100,663,296 B） | `d7f2318a7a0cdec7431d5c5b5e4aa2ffb728c16cb77ee33e6f5b6e8ec4dddcf7` |

**判据（待上机）**：`-> nil` = 0、`method: 3` 错误消失、`DRAW-SKIP` = 0、fence 全 `wrc=0`、无 SMMU fault、BootUI 是否退出。

### v0.2.2-diag16（2026-12-28，已验证）

- A8XX 纹理/采样描述符全量重排（对照 Mesa 26.2.5），`chip_id = 0x44030000` 传入 air 编译；
- 结果：无 SMMU fault、无 `wait_timeout`，pid 35/27/228 全部 fence `wrc=0`；
- 遗留：200 条纹理 `-> nil`、137 次 `DRAW-SKIP`。

### v0.2.1-diag15（2026-12-28，已验证）

- 修正 LRZ base 寄存器写入；SMMU fault 从固定 `FAR` 变为消失。

### v0.2.0-diag14（2026-12-28，已验证）

- per-client GPU IOVA slot 表（`diag14` 内核）；
- BootUI / 触控 / Metal bundle 接线；
- 结果：SpringBoard 起来、桌面图标可见；首个真实 draw fence=10 hang + SMMU fault（转 diag15/16）。

### v0.1.1-diag13（2026-12-28，已验证）

- APFS synthetic 目录恢复「已存在即接受」语义（内核 `825ba15`）；
- 移植 K90 v0.3.9 APFS 整模块、EL0 `CNTVCT` 策略。

### v0.1.0-diag12pad（2026-12-28，已验证）

- 第一个能稳定进桌面的基线：软合成出图、SpringBoard 持续运行；
- 作为所有后续轮次的回退镜像。

### v0.0.x-run88～run93（2026-12-21，已验证）

- RAM-only 从 Android fastboot 引导 iOS 26：UFS/APFS、pthread/workqueue、签名绕过、GPU step1–14；
- 卡在 GPU step15（GMU HFI fatal 100）。

## 3. 升级说明

- **diag12pad → diag17**：只需换 `ramdisk`（系统卷）与用户态 dylib，内核可继续用 `mach.development.onyx-diag14`；
- **跨 iOS 版本**：必须重新解 IPSW、重新合成系统卷，不能复用旧盘；
- **APFS 系统卷**：不要用整盘 `dd` 覆盖，优先 `apfs_inject.py` 原位替换；
- 回退：任何失败都 `fastboot boot` 回 `diag12pad`。