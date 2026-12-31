# 当前总体进展与 Touch ID v8–v18 状态（2026-12-31）

适用：`onyx`（Redmi Turbo 4 Pro / POCO F7，SM8735），A 槽 Android、B 槽 HackiOS，截至 2026-12-31 13:25 的源码、镜像与真机记录。本文先给全项目「做到 / 没做到」总表，再展开 Touch ID 主线 v8–v18 的逐轮改动、真机证据、产物 sha256 与下一步。**未上机验证的内容一律标为未验证，不把编译成功或刷入成功写成功能可用。**

## 1. 一句话结论

- **已经做到**：双系统菜单持久进 iOS；SpringBoard 桌面、壁纸图标、BootUI 退出、Metal 纹理/命令缓冲、触摸上报、SIM 显示；GPU 基线 `diag35`/`diag36g` PASS；设置一级页与二级页已显示「触控 ID 与密码」和「添加指纹…」，Touch ID 适配已从零推进到真正调用 KeyMint Gatekeeper enroll handler。
- **还没做到**：点「添加指纹…」仍立即弹出「失败 无法完成触控 ID 设置」，v17 已定位到 KeyMint Gatekeeper enroll handler `0x5758` 返回 `-30`，尚未完成录入、模板保存、验证/解锁；Wi‑Fi 搜不到/连不上、蓝牙打不开；音频/触感、相机、传感器、通话/数据/短信、第三方 App 等仍未验收。
- **当前真机镜像**：`out-v18-gkdiag/boot-ios-avb.img` 已于 2026-12-31 13:25 写入 `boot_b` 并回读校验（SHA-256 `05edb767…`），v18 只加 QTEE SFS listener / enroll 周期诊断，**真机结果尚未反馈（未验证）**；最后一个有明确真机失败结论的是 v17（`g=-30`）。

## 2. 全项目支持状态（2026-12-31）

✅ 可用 / 真机确认　🟡 部分可用或仅离线/未验收　❌ 未移植或不可用

| 状态 | 项目 | 现状与证据 |
| :---: | --- | --- |
| ✅ | 双系统引导链 | v7-touch2 写入 `boot_b`、活动槽切 `b`；真机出现 Mi8 风格菜单并可进 iOS；A 槽 Android 未改动。见[2026-12-30 持久双系统记录](2026-12-30-persistent-dualboot-v7-and-peripheral-status.md) |
| ✅ | iOS 26 桌面与 SpringBoard | iOS 26.6.2（23G90）用户态 + XNU 12377.121.6；SpringBoard 运行、桌面图标与壁纸可见、BootUI 覆盖层退出 |
| ✅ | GPU 基线 | `diag35` / `diag36g` 真机 PASS（`BO_FAIL=0`、`wrc=0`）；当前 v7/v18 基线沿用 |
| ✅ | 触摸 / SIM 显示 | `[TouchEvents]` 持续上报；SIM 可在系统内显示（用户反馈）；多点/手势与通话/数据/短信未验收 |
| ✅ | 设置页 Touch ID 文案 | v15 真机确认设置首页标题由「面容 ID 与密码」变为「触控 ID 与密码」；v9 起二级页有「添加指纹…」入口 |
| 🟡 | 屏下指纹（Goodix 光学 FOD） | 内核 QTEE/Goodix/KeyMint/Gatekeeper 适配与用户态注入已落地；已进入 KeyMint Gatekeeper enroll handler `0x5758`，但返回 `-30`，**录入/模板/验证/解锁全部未通过**；v18 诊断镜像已刷待测 |
| 🟡 | 显示 / 亮度 / 手电 | 面板点亮、120 Hz 模式；B2 背光量程与手电真值已入补丁，运行态未验收 |
| 🟡 | 声音与触感 | B3 AW8697 驱动与 48 kHz 流契约已落地，iOS 侧 `addr_w 0xb4` NACK 未修好 |
| 🟡 | 传感器 / 相机 / 基带 | B4 传感器驱动、B8 相机寄存器真值、B7 基带 PAS 真值已有；运行态未验收，SIM 仅能显示 |
| ❌ | Wi‑Fi | 开关能开/关、`en0` 存在，但搜不到网络、连不上；旧日志停在 `the radio is being brought up` 与 `apple80211 error 6 / REFUSED 102`，新 `IOSHLOG2` 未取到 |
| ❌ | 蓝牙 | 系统里打不开；旧日志停在 `ornbtfw10.tlv` 506 段之后；`receive_event()` deadline 与 download mode 3 末段等待问题已静态定位，修复未落地 |
| ❌ | 第三方 App / 音频 / USB 原生设备模式等 | 实开与稳定性未验收；USBCDC 调试串口可用，`usbmux`、原生 USB 设备模式未做 |

> 除 Touch ID 外，其余模块状态沿用 2026-12-30 的真机/日志结论，本轮没有新的 Wi‑Fi、蓝牙或 GPU 改动。

## 3. Touch ID 主线逐轮记录（v7-fp～v18）

所有版本都在 `ios-onyx-build/deploy27/out-*` 下，`boot-ios-avb.img` 为写入 `boot_b` 的 100,663,296 B AVB 镜像。v16–v18 复用 v15 的 root APFS（`root26-darwin-v15.apfs`）。

| 版本 | 时间 | 改动 | 真机 / 结论 |
| --- | --- | --- | --- |
| v7-fp / v7-fp2 | 12-30 18:12 / 18:19 | 首批 Goodix FOD 内核适配产物留档 | 构建产物；后续轮次的基础，未单独作为功能判据 |
| v8-touchid | 12-30 19:06 | 内核 `/dev/onyx-fp` K90 兼容 ABI、Goodix `1000/1001/1002` 命令、触摸→FOD 坐标钩子（`451..671 × 2359..2573`）、root `/fw-fp/gfonyx.*`、`libBKDM1.dylib` 注入、`faceid.m` 在 `/arm-io/mesa` 存在时让位 Touch ID | `FLASH.txt` 明确标注 **NOT FLASHED YET**；仅离线构建 |
| v9-touchid | 12-30 19:21 | root 加入拆分后的 `keymaster64.mdt/b00..b08`；FAIL 时重试 `fp_keymaster_hmac_locked()`；新增 `libhakios-fod.dylib`（`com.annibale.fp.hud` 0/1/2 白色圆盘+亮度 1.0）；finger id 字段解析 | 真机：设置二级页出现「触控 ID 与密码」「添加指纹…」；点击立即进入「失败 无法完成触控 ID 设置。请返回并重试。」（无 HUD 浮层） |
| v10-touchid | 12-30 21:21 | QTEE mem-region 槽与 64 B 请求 header 调整 | 后续 HUD 显示 `fw=1 km=1`，QTEE 调用链跑通 |
| v11-debug | 12-30 21:36 | 增加 `[fp-ui]` HUD 诊断行 | 真机：`[fp-ui] fw=1 km=1 gk=0 err=6 ta=1012 id=0 op=0`；`enroll begin errno=6 ta=0 stage=0 derr=0` |
| v12-debug | 12-30 22:20 | 重写 `fp_ta_start_locked()`，增加 `[ui2]` 行 | 真机：`gd=0 ist=7/0 en=21/5 km=ffffd8dc oi=80110001/80120001`；`err=5 ta=1012` |
| v13-kmshare | 12-30 22:29 | KeyMint 3 HMAC sharing：调 `0x220e`/`0x220f`，把 256 B KeyMint 响应拷到 `hm_req+0x1c`，向 gfonyx 发 `1000/10`；`fp_keymaster_hmac_locked()` 检查 `hm_req+0x0c` Goodix status | 真机：`k=00000000`，`err=5 ta=1012`；Goodix HMAC handoff `hm=0` 成功 |
| v14-gk | 12-30 23:20 | 新建 `drivers/board/onyx_fp_gk.inc`：独立 uid=501 Gatekeeper，持久化 `/private/var/annibale/fingerprint/gk_ios_501.bin`（magic/uid/sid/secret[32]/handle[58]/reserved[2]/crc）；完整 preEnroll / postEnroll：`1000/2` → Gatekeeper verify 取 69 B token → `1000/3` → 模板保存后 `1000/4` | 实现与构建；具体失败阶段由 v15/v16/v17 HUD 继续定位 |
| v15-gk-title | 12-31 10:57 | 只改 `darwin/userland/mg_extra.c`：`mesa=1` 时从 MobileGestalt 缓存移除 `PearlIDCapability` | 真机确认设置首页标题变为「触控 ID 与密码」；失败页 HUD：`gd=10 ist=7/0 en=21/100 k=0/12/152 hm=0 g=0`，`err=100` |
| v16-gkdiag | 12-31 11:31 | `onyx_fp_gk.inc` 增加 HUD 诊断 | 真机：`k=1/1016/3 g=1`；当时误判为 `0x21002=GK_ENROLL` 返回 status=1，随后静态复核发现 KeyMint 命令表布局整体读错一位 |
| v17-gkcmd | 12-31 12:12 | 修正命令表：基址 `0x65578`，16 B 项布局 `{u32 cmd, u32 flags, u64 handler}`；`0x21001→0x5758 enroll`、`0x21002→0x620c verify`、`0x21003→0x6588 delete_user`、`0x21004→0x6640 delete_all`；verify 增加 `km_st/km_clen` 诊断（marker=4） | 真机：`[fp-ui] fw=1 km=1 gk=0 err=100 ta=0 id=0 op=0`；`[ui2] gd=10 ist=7/0 en=21/100 k=-30/1016/3 hm=0 g=-30`；`enroll begin errno=100 ta=0 stage=0 derr=0`。**已真实进入 `0x5758` enroll handler，KeyMint 返回 `-30`** |
| v18-gkdiag | 12-31 13:25 | 只加诊断：`onyx_qtee_fs.inc` 记录 `gk_sfs_file` open/O_CREAT/get_errno 与 fs/rpmb/time/gpfs 计数增量；`fp_gk_load_or_enroll()` 在 enroll 发送前清零并快照，返回后打包进现有 HUD 字段；不改结构体、不重编 root | **已编译、打包、刷入 `boot_b` 并回读一致（sha256 `05edb767…`），真机结果待反馈，未验证** |

### 3.1 v17 之后的静态定位

基于 `ios-onyx-build/fp-forensics/keymaster_a.img` 反汇编与 ELF 动态符号解析（详版见 [KeyMint Gatekeeper enroll 路径分析](../analysis/2026-12-31-onyx-keymint-gatekeeper-enroll-path.md)）：

- v17 的 `g=-30` 来自 `0x5758` fresh enroll 路径中的 `0x5b28` 调用 `0x19890 gk_get_user_data_uid(uid)`；返回 NULL 时 `0x5b98` 直接置 `w20=-30`。
- `0x19890` 先调 `0x19044 gk_storage_init`；后者任何非 0 返回都会让 `0x19890` 返回 NULL，最终统一表现为 handler `-30`。
- `0x19044` 内部可能返回失败的点：
  1. `0x20d1c gk_is_sfs_file_present`：`qsee_sfs_open("gk_sfs_file", 2)` 打不开时读 `qsee_sfs_error(0)`，**只有返回值等于 4 才进入创建分支**（`open("gk_sfs_file", 0x42)` + 写 `GK22` magic）；返回值不是 4 时继续 `seek(0)`，失败返回 `-1000`；
  2. `0x1cb84 qsee_get_uptime` 返回 0 时 `0x19198` 直接置 `-30`；
  3. `getDerivedKey(3)` 经 `qsee_kdf` 失败（`0x86f8` → `0x88d0` → `0x1a438`）。
- 当前 XNU `onyx_qtee_fs.inc` 的 FS listener 在文件不存在且无 `O_CREAT` 时把 `get_errno` 返回为 POSIX `ENOENT=2`；若 QTEE 内 `qsee_sfs_error(0)` 原样返回 2，TA 的 `==4` 判定不成立，就会落入 `seek(0)` 失败返回 `-1000`，再由外层统一变成 `-30`。这是 v18 要实证的第一嫌疑。

### 3.2 v18 HUD 字段解码

v18 不改 `struct annibale_fp_status`，复用现有字段：

- `gd`：最高位固定 `0x80`；bit0=打开过 `/persist/gk_sfs_file`，bit1=尝试过 `O_CREAT`（flags 0x42），bit2=调用过 `get_errno`（cmd 540）。
- `en`：最后一条 FS listener 命令号低字节 / 高字节（514=`2/2`，518=`6/2`，519=`7/2`，540=`28/2`）。
- `ist`：最后 `qtee_fs_last_errno` / `last_fs_ret&0xff`（返回 -1 时显示 255）。
- `k`：`open_flags 低 8 位 | open_ret 低 8 位 <<8 | fs_ops 增量 12 位 <<16`（`k` 为有符号十进制显示）。
- `k_off`：RPMB listener 调用增量；`k_len`：TIME 增量低 8 位 | GPFS 增量高 8 位。
- `hm`：cmd 540 `get_errno` 实际返回给 KeyMint 的值（关键：2 还是 4）。
- `g`：Gatekeeper 状态（预期仍为 -30）。

判读逻辑：

- `fs_ops` 增量与 `k_off`（RPMB）都为 0：没有走到 SFS/RPMB listener，故障在 `qsee_get_uptime`、`getDerivedKey(3)` / `qsee_kdf` 等 TA 内部调用；
- 有 open：看 `gd & 2` 是否创建过、`hm` 是否为 2、`k` 里的 `open_flags/open_ret`，可判定是否因 `ENOENT=2 ≠ 4` 导致没有进入创建分支。

## 4. Touch ID 已做到 / 没做到

### 4.1 已做到（代码落地与可核验进展）

- **QTEE 基础兼容层**：`drivers/board/onyx_qtee.c`、`onyx_qtee_compat.inc`、`onyx_qtee_fs.inc`、`onyx_qtee_persist.inc` 等实现兼容加载器、ShmBridge/SMCInvoke 调用路径、FS/RPMB/GPFS/TIME listener、持久化支撑；root 里放入 `/fw-fp/gfonyx.*` 与 `/fw-fp/keymaster64.*`。
- **Goodix 光学 FOD 内核驱动**：`drivers/board/onyx_fp.c`、`onyx_fp_abi.h` 实现 `/dev/xiaomi-fp` 与 `/dev/onyx-fp`、K90 兼容 `ANNIBALE_FP_IOC_*` ABI、Goodix `1000/1001/1002` 命令、电源/复位/中断/触摸坐标钩子。
- **KeyMint / Gatekeeper 链路**：实现 KeyMint 3 HMAC sharing（`0x220e`/`0x220f` → gfonyx `1000/10`，真机 `hm=0`）；实现 `onyx_fp_gk.inc` 的 Gatekeeper CBOR 编解码（enroll/verify/delete_user）、独立 uid=501、磁盘持久化路径与 pre/post enroll 流程。
- **用户态注入与显示**：`userland/bkdm1/` 的 `libBKDM1.dylib`（ad-hoc 签名的 arm64e）与 `components/fingerprint/fod_hud.m` 编译为 `libhakios-fod.dylib`，提供 Touch ID HUD、FOD 白色指示圆盘和调试信息；`faceid.m` 在 `/arm-io/mesa` 存在时退出 Face ID 替代逻辑；`mg_extra.c` 在 `mesa=1` 时移除 `PearlIDCapability`，让设置页显示「触控 ID 与密码」。
- **真机已证明的进展**：设置页入口显示、`/dev/onyx-fp` 打开、QTEE 启动、Goodix HMAC handoff `hm=0`、KeyMint Gatekeeper enroll handler 真正被调用（v17 `g=-30`）。

### 4.2 没做到（明确阻塞与未验收）

- **指纹录入未成功**：KeyMint Gatekeeper enroll 返回 `-30`，未生成 `handle`/`sid`，未写入 `/private/var/annibale/fingerprint/gk_ios_501.bin`；v18 诊断结果未出。
- **Gatekeeper 完整链路未通**：`1000/2 preEnroll → Gatekeeper verify 取 69 B token → 1000/3 → 1000/4 postEnroll` 尚未走通，模板保存与重启后持久化未验证。
- **指纹验证/解锁未开始**：没有实际指纹采集、模板匹配、锁屏解锁；`libBKDM1.dylib` 与 SpringBoard 的完整联动未验收。
- **硬件局部 HBM 未接**：当前只有 `fod_hud.m` 的白色圆盘 + 亮度拉满；没有 `mfp-daemon`/`disp_feature` 等价的局部 HBM/绿点控制，也没有真实采集亮度验证。
- **SFS 错误码映射尚未修复**：v18 只诊断，未改 `get_errno` 或 open 行为；是否兼容其它 TA（如 libdrmfs 依赖 POSIX errno）还需确认。
- **源码未导出补丁**：Touch ID 新驱动与用户态源码目前在本地内核树 `refs/ios-onyx`，尚未打成 `patches/` 补丁上传本仓库；本仓库只记录文档与 sha256。

## 5. 下一步（按顺序）

1. 取 v18 真机失败页 HUD，按 §3.2 解码，先确认 `fs_ops`/RPMB 增量是否为 0：
   - 若为 0：在 `0x19044` 各子调用（`qsee_get_uptime`、`getDerivedKey(3)`/`qsee_kdf`、后续校验）加返回值 HUD 标记；
   - 若走了 SFS：核对 `gd` 的 open/create/get_errno 位、`hm` 是 2 还是 4。
2. 若证实是 `ENOENT=2` 未映射成 TA 期望的 `4`，在 `onyx_qtee_fs.inc` 或兼容层做不影响其它 TA 的映射/open 行为修正，重测 enroll。
3. enroll 返回 0 后，验证 `gk_ios_501.bin` 落盘与重启读回，再推进 `preEnroll → verify(0x21002) → 69 B token → 1000/3` 与 `postEnroll(1000/4)`。
4. 走通录入后继续 `MATCH` / 指纹验证、局部 HBM 与 SpringBoard 解锁集成。
5. 非指纹主线仍待办：取 v7 之后的新 `IOSHLOG2`（`wifi_loud=1`）定位 Wi‑Fi `whole_thread`；修蓝牙 `receive_event` deadline 与 mode 3 末段等待并抓 `ornbtfw10.tlv` + `ornnv10.bin` 日志。

## 6. 产物与校验值

| 版本 / 产物 | 大小 | SHA-256 |
| --- | ---: | --- |
| v18 `out-v18-gkdiag/boot-ios-avb.img`（已刷 `boot_b`，待测） | 100,663,296 B | `05edb767765380b60928c4395e3e34309f4db3ab68f03cc0aa00f5664b4c9f80` |
| v18 `boot-ios.img` | 66,568,192 B | `31524bde8ae50f65b3df46f634860fb44270820e1a181842098cc04027d731` |
| v18 内核 `mach.development.bcm2837` | 22,363,048 B | `cea61212c6e0135939f24a071bd33715391de9daea35d6b8ff0bd10e8f486e2c` |
| v15/v16/v17/v18 复用 root `root26-darwin-v15.apfs` | 31,617,024 B | `4bb5b2fc474feba87c5262f6a67dd4bd49e5cc25cea91cc4a2328af51d493178` |
| `bin/mg_extra`（v15 标题修复） | — | `4b56a004917c9b7b8309e4b05e6983180f0a9a4164886b23ab13026ddb7e5786` |
| `lib/libhakios-fod.dylib` | — | `51bb94289014f33af3c78d492b7e96b1188757a7da509c12baa5e589d9cb60f0` |
| v17 `out-v17-gkcmd/boot-ios-avb.img` | 100,663,296 B | `96997f61e7dfd5ab3f0412720220ef1a1a720199ffb38109a3c5f5053c411841` |
| v16 `out-v16-gkdiag/boot-ios-avb.img` | 100,663,296 B | `b4a130896e62e4fa33272575e32b81ee67b20ae18aaf3c9a3486aa5e7abe871a` |
| v15 `out-v15-gk-title/boot-ios-avb.img` | 100,663,296 B | `efea908d0a509cf1f13db4dec2a3819cf619bcec16a6013d081abf38d352fee1` |
| v14 `out-v14-gk/boot-ios-avb.img` | 100,663,296 B | `7c37c00e163b6f9bc3a132d52f2dbcd8a7d0de8fddfce48d39da18b3352188a1` |
| v13 `out-v13-kmshare/boot-ios-avb.img` | 100,663,296 B | `4afd29c2c25be0479b1a3c906a22056e5893f23280bc835a7adbba0e0d6a98fb` |
| v12 `out-v12-debug/boot-ios-avb.img` | 100,663,296 B | `37e8ff82ab3de341b7fc6c02198db9992edf39f31ad913504bfc716451997860` |
| v11 `out-v11-debug/boot-ios-avb.img` | 100,663,296 B | `8169a375c499f9aab4f8bc697bc1abecc77bbe909474040203d39533d4953a22` |
| v10 `out-v10-touchid/boot-ios-avb.img` | 100,663,296 B | `d814d3495356c191e5f8404be986052a3d74fa26c3709456981083553bc85826` |
| v9 `out-v9-touchid/boot-ios-avb.img` | 100,663,296 B | `de8eb9eff4c066a66b7e5117c0ab50f024323db64d305d6d0d801bae2420ff65` |
| v8 `out-v8-touchid/boot-ios-avb.img` | 100,663,296 B | `b7bbceac6f91f44f726ebc7efae323b25835298e2b4ec9217c03e0f3708955a3` |
| v7-fp2 `out-v7-fp2/boot-ios-avb.img` | 100,663,296 B | `bc12e4ed8b73f26afbb78499b886bc25969ef2ade94bb76ec02c4ce923aede29` |
| v7-fp `out-v7-fp/boot-ios-avb.img` | 100,663,296 B | `abfa90227aff63901a364f8f0743b115b63f4a4825e020635670928b63533202` |

Touch ID 源码清单（本地内核树，未上传仓库）：`drivers/board/onyx_fp.c`（2120 行）、`onyx_fp_gk.inc`（517 行）、`onyx_fp_abi.h`（180 行）、`onyx_qtee.c`（1231 行）、`onyx_qtee_compat.inc`（650 行）、`onyx_qtee_fs.inc`（1246 行）、`onyx_qtee_persist.inc`（723 行）、`components/fingerprint/fod_hud.m`（217 行）、`tools/fp/onyx-fp.c`（180 行）、`userland/bkdm1/` 用户态组件。

## 7. 边界与合规

- 只改 B 槽 `boot_b` 与 `darwin*` 相关系统/root 数据，A 槽 Android 未改动；刷机前保留 v16/v17 等已验证镜像可回滚。
- 仓库不提交 IPSW、Apple 二进制、厂商固件（`gfonyx.*`、`keymaster64.*` 等）和成品 boot 镜像；只保留结论、脚本、源码补丁与校验值。
- 真机结论以用户实拍/日志为准；v18 尚未有真机结论，本文已明确标为未验证。
