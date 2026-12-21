# 红米 Turbo 4 Pro (onyx) → iOS 26.6.2 完整 Bring-up 执行手册

日期：2026-12-17
目标系统：iOS 26.6.2 (23G90) / XNU 12377.121.6，路线 A（只做 26.6.2）
母本：`iola1999/hackios-redmi-k90-annibale`（K90 / SM8750 / Adreno 830）
目标机：onyx / POCO F7 / SM8735 (8s Gen 4) / Adreno 825（1+3+2+2 八核）

> 本文是所有 Phase 的总入口，按"离线已完成 → 需你准备 → 真机逐级验证"组织。
> 每条命令可直接复制。所有补丁已通过 `git apply --check` + 隔离编译/语法验证。

---

## 0. 当前进度总览（离线已做完的部分）

| Phase | 内容 | 交付 | 验证状态 |
|---|---|---|---|
| 0 | 真机 DTB 地址校验 + 补丁验证 | `phase0-地址校验报告.md` / `phase0-补丁验证报告.md` | 地址全对；94/94 补丁 PASS，blob hash 93/93 |
| 1 | 8 核拓扑接 loader | `onyx/phase1-8core-topology.patch` | 补丁 PASS，clang 零警告，拓扑自洽 |
| 2 | GPU 首帧止损点 | `onyx/phase2-gpu-firmware-alias.patch` + 验证器 | 母本 NO-GO→补丁后 GO（7 PASS） |
| 3 | **内核平台识别解锁**（新） | `onyx/phase3-platform-gate.patch` | 补丁 PASS，认 onyx GIC 0x17100000 |
| 4 | **Novatek 触摸驱动移植**（新） | `onyx/annibale_nvt.c` + `onyx/phase4-touch-nvt-wiring.patch` | 全链顺序应用零冲突，符号契约匹配 |

全补丁链按 P1→P2→P3→P4 顺序 `git apply --check` 与实际应用均通过（4 个跟踪文件改动 + 1 个新文件 2773 行）。

### 关键决策：哪些不用做（避免无用移植）

| 驱动 | 决定 | 原因 |
|---|---|---|
| 按键 | **不改** | K90 与 onyx 同为 PMIC v7 arbiter，core `0x0c400000`，PON ppid `0x013` 完全一致 |
| thermal | **不改** | K90 cpufreq 已内建 tsens + step_wise + 电池温度上限，无需 defixoff 独立 thermal.c |
| cpufreq 频率表 | **不改框架** | K90 走 SCMI/CPUCP firmware，与 defixoff EPSS 直接寄存器是两套；8 核拓扑已在 P1 接好，频率由固件table自报。P3 解锁后 `cpufreq=1` 会在 onyx 上真正初始化 |
| 电池 | **暂不改** | 读数路径硬件不同（K90 TLMM 窗口 `0x0f134000`/pin0-1 vs onyx GPIO36/37），非启动阻塞（仅电量显示），属后期硬件适配 |
| Wi-Fi | **后期** | onyx WCN7750 与 K90 WCN7850 总线不同（非 PCIe ath12k），固件/路由重写，不影响首屏 |

---

## 1. 需要你准备的东西

1. ~~官方澎湃 OS 4 线刷包~~ —— **已提取完毕**（见第 2 节，GPU 在 `onyx/fw-gpu/`、触摸在 `onyx/fw-touch/`）。
2. ~~iOS 26.6.2 (23G90) 的 3 个 iOS 磁盘镜像~~ —— **已下载并解密完毕**（见第 2.5 节，在 `~/ipsw-26.6.2/`，已接入母项目路径）。
3. **一台已解锁 bootloader 的 onyx** —— 固件已齐，不再需要为读固件而 root；最终刷机验证仍需真机。
4. ~~Linux 机器~~ —— **不需要**。全程在 macOS 上完成，纯 Python + 本地解出的 erofs 工具。
5. **工具链齐备的 Mac 终端**（构建阶段）—— 完整 Xcode、`brew install llvm 7zip`（要 `lld-link`/`7zz`）、Docker（mesa 阶段）；WorkBuddy 沙箱缺这些，**编译需你自己的终端执行**（见第 4 节）。

---

## 2. 第一步：提取固件 blob（✅ 已在 macOS 完成，2026-12-17）

原先判断"需 Linux lpunpack"是错的。本机有 Xcode + brew 缓存，实际做法：

- **sparse → raw**：纯 Python `tools/sparse2raw.py`（等价 simg2img），把 9.1 GB sparse 转成 11 GB raw，1 分钟完成。
- **解 LP 分区**：不用 lpunpack。erofs 逻辑分区的 superblock magic（`0xE0F5E1E2`）在分区起点 +1024 字节，直接扫 raw 镜像定位各分区起点，用 `fsck.erofs --offset=N --path=... --extract=...` 按路径提取文件。
- **erofs 工具**：从 brew 缓存的 `erofs-utils` bottle 解出二进制，依赖的 lz4/lzma 动态库在本机编译（`tools/local-lib/`），`install_name_tool` 修正路径后可直接运行，无需系统级安装。

一键复跑：

```bash
bash turbo4pro-port/tools/extract-firmware-mac.sh
```

**已提取并验证的 5 个 GPU blob**（在 `onyx/fw-gpu/`，SHA256 见脚本输出）：
`gen80000_aqe.fw`(25K) `gen80000_gmu.bin`(87K) `gen80000_sqe.fw`(109K) `gen80600_gmu.bin`(87K, **onyx 专用**) `gen80000_zap.mbn`(12K, QUALCOMM DSP6 ELF)

**已提取 4 个 Novatek 触摸固件**（在 `onyx/fw-touch/`）：
`novatek_nt38771_o10u_fw_csot.bin`(192K, SHA256 `cbb267a2…`) / `..._fw_tm.bin`(192K, `fa3b9784…`) / `..._mp_csot.bin`(192K, `aabe86eb…`) / `..._mp_tm.bin`(192K, `94b4c3e7…`)

分区来源：GPU 的 gmu/sqe/aqe 在 vendor 分区（raw 偏移 `0x1a2400000`）的 `/firmware/`；`gen80000_zap.mbn` 与触摸固件在 odm 分区（raw 偏移 `0x100000`），后者位于 **`/firmware/o10u/`** 子目录（此前只查了 `/firmware/` 根所以漏掉）。

> 关键点：onyx 是 Adreno 825（gen8_6_0），真正首帧要用的是 **`gen80600_gmu.bin`**；
> `phase2-gpu-firmware-alias.patch` 已让驱动在 `gen80000_gmu.bin` 缺失时回落到它。
> 两个文件都已就位，无需再改。

---

## 2.5 第二步：拿到 iOS 26.6.2 (23G90) 磁盘镜像（✅ 已完成，2026-12-17）

**实际走通的路子：用户自己在浏览器下载完整 IPSW → 我从本地包提取并解密 3 个 dmg。** 比母项目的 HTTP Range 远程取更简单、更可靠。

- 完整包：`~/Downloads/iPhone18,3_26.6.2_23G90_Restore.ipsw`
  大小 `11,481,186,987` 字节，SHA256 `df5557bbfb2461e77b85dc7bef660af40e431d27e9750087850852d6890e8a3a` —— **与官方完全一致，已校验通过**。
- 权威 URL（备查）：`https://updates.cdn-apple.com/2026SummerFCS/c2f9fa07-0acc-4038-99f4-d7a4b1ac9c06/iPhone18,3_26.6.2_23G90_Restore.ipsw`
- 3 个成员：`094-96558-090.dmg.aea`(os, 8.39 GB) / `094-95851-092.dmg.aea`(systemos, 2.01 GB) / `094-96441-094.dmg`(appos, 14.7 MB deflate)。
- AEA 解密：macOS 自带 `aea`，密钥用母项目 `tools/ipsw/aea-key.py` 向 Apple 密钥服务器取（已实测可取回并解封）。
- 23G90 已停签，但不影响提取用户态文件。

一键提取脚本（从本地 IPSW，流式提取 + 解密，幂等）：

```bash
PYTHONPATH=turbo4pro-port/tools/pylib /usr/bin/python3 \
  turbo4pro-port/tools/extract-ipsw-local.py \
  ~/Downloads/iPhone18,3_26.6.2_23G90_Restore.ipsw ~/ipsw-26.6.2
```

**已解密产出并验证**（在 `~/ipsw-26.6.2/`，2026-12-17 实测）：

| 文件 | 解密后大小 | `file` 识别 |
|---|---|---|
| `os.dmg` | 9,758,048,256 (9.1 GiB) | Apple File System (APFS), blocksize 4096 |
| `systemos.dmg` | 5,261,754,368 (4.9 GiB) | Apple File System (APFS), blocksize 4096 |
| `appos.dmg` | 14,680,064 (14 MiB) | Apple File System (APFS), blocksize 4096 |

`hdiutil imageinfo` 三者均为 `Format: UDRW` 的标准 APFS 镜像；`os.dmg` 实测可只读挂载并列出 `Applications/ System/ usr/ var/` 等目录，确认解密无误。中间 `.aea`/`.key` 已自动清理。

已用软链接接入母项目期望路径 `k90-port-ref/hackios-xnu-kernel/out/ipsw/v57/26/{os,systemos,appos}.dmg`（指向 `~/ipsw-26.6.2/`），`ios26/fetch.sh` 可直接找到。构建产物作为第 6 节 `assemble.py build --ipsw <目录>` 的输入。

> `extract-ipsw-local.py` 的 `aea` 调用必须用 `-i <input>` 显式指定输入文件（母项目文档格式）；把输入当位置参数传会被 `aea` 当成 stdin，只打印帮助并退出 1 —— 已修正并复跑通过。

### 踩坑记录（供换机/重跑参考）

1. **不要手动 `pip3 install cryptography`**：系统 Python 3.9 + pip 21 没有预编译包，会退回源码编译并因缺 Rust/OpenSSL 失败（已实测）。解法：预置 `tools/wheels/` 免编译 wheel（`cryptography==42.0.8` cp39-abi3 universal2），装到 `tools/pylib/` 隔离目录，`aea-key.py` 所需接口齐全。
2. **WorkBuddy 集成终端注入失效代理**：`http_proxy=http://127.0.0.1:49811` 是上次会话的动态端口，会话切换后失效，`urllib` 会报 `Connection refused [Errno 61]`；且系统代理开关本就是关闭的（直连）。解法：`get-ipsw-mac.sh` 下载时统一 `env -u` 清除这些变量；本地提取脚本因只访问 Apple 密钥服务器且走环境代理，实测可用。

---

## 2.6 第三步：触摸固件（✅ 已在官方包内找到，无需真机 root）

此前"触摸固件不在刷机包内"的结论是**漏查子目录**造成的误判。2026-12-17 复扫 raw super.img，在 odm 分区（偏移 `0x100000`）的 `/firmware/o10u/` 下找到 4 个 NT38771 固件，已全部提取到 `onyx/fw-touch/`。`annibale_nvt.c` 的 `onyx_nvt_find_fw_image()` 名字数组已包含 CSOT / 天马两个变体，无需改驱动。

只有当你的机器**换过屏**（屏幕模组供应商与官方包不一致）时，才需要像 defixoff / 母项目那样从真机读：

```bash
adb shell 'find /vendor/firmware /odm/firmware -iname "*novatek*" -o -iname "*nt38771*" 2>/dev/null'
adb pull <找到的路径> turbo4pro-port/onyx/fw-touch/
```

---

## 3. 第二步：打补丁序列（在 hackios-xnu-kernel 树根）

补丁分两组：loader 组（P1）与内核 files 组（P2/P3/P4）。按顺序应用：

```bash
cd <workspace>/k90-port-ref/hackios-xnu-kernel

# P1: 8 核拓扑（loader 层）
git apply -p1 <workspace>/turbo4pro-port/onyx/phase1-8core-topology.patch

# 内核 files 层（P2/P3/P4）
git apply -p1 <workspace>/turbo4pro-port/onyx/phase2-gpu-firmware-alias.patch
git apply -p1 <workspace>/turbo4pro-port/onyx/phase3-platform-gate.patch
git apply -p1 <workspace>/turbo4pro-port/onyx/phase4-touch-nvt-wiring.patch

# 新增触摸驱动源文件（Phase4 补丁改了构建列表与 init 接线，文件本体需复制）
cp <workspace>/turbo4pro-port/onyx/annibale_nvt.c xnu/files/bsd/dev/annibale/annibale_nvt.c
```

> **注意**：母本内核树不是 git 仓库。若 `git apply` 报 "not a git repository"，先在树根
> `git init && git add -A && git commit -m base`（仅本地，用于补丁管理），再应用。
> 若构建列表在 `bsd/conf/files` 由 `xnu26/patches/04-bsd%conf%files.patch` 生成，
> 需把 Phase4 补丁里的 `bsd/conf/files` hunk 合并进 04 补丁（在打母本补丁前），
> 或在母本补丁应用后、编译前手动在 `bsd/conf/files` 加一行：
> `bsd/dev/annibale/annibale_nvt.c  standard`

### 编译期宏（关键）

`PLATFORM_ONYX` 宏必须同时使用于 **loader**（P1 已配）与 **内核 files**（P3 的 `#if defined(PLATFORM_ONYX)` 分支）。
确认构建配置里 CFLAGS 同时含 `-DPLATFORM_ONYX -DDIRECT_PHONE_PLAT`。

---

## 4. 第三步：构建 loader + 内核 + 镜像

> **环境边界（实测）**：WorkBuddy 沙箱里无法完成编译——`7zz` 被沙箱 shim 拦截（`fetch.sh` 需它读 dmg 元数据）、`lld-link` 缺失、`xcode-select` 只指向 CommandLineTools 而非完整 Xcode、clang 为 x86_64、brew 装 7zip 报 Tier 3 架构错、无 Docker（mesa 阶段需要）。**以下步骤请在你自己的 Mac 终端执行**（你有完整 Xcode + Homebrew）。

准备：把工作区正式配置同步到母项目设备目录（已完成一次，重试幂等）——
`k90-port-ref/hackios-xnu-kernel/common/devices/onyx.conf` 现已是正式版（8 核 bootargs、`PLATFORM_ONYX`、真实 FB_BASE），不是 `new-device.sh` 的 TODO 模板；模板备份在 `onyx.conf.template.bak`。`FIRMWARE` 已去掉不存在的 `fw-wifi`（后期项）。

一键构建（在母项目根，工具链齐全时）：

```bash
cd <workspace>/k90-port-ref

# 0) 前置检查：确认这些工具都在（缺哪个装哪个）
for t in clang lld-link 7zz rsync python3 docker; do command -v $t >/dev/null && echo "OK $t" || echo "缺 $t"; done
#   lld-link / 7zz: brew install llvm 7zip（你的 brew 在 ~/.homebrew/bin，已在 PATH）
#   完整 Xcode: xcode-select -s /Applications/Xcode.app/Contents/Developer

# 1) 固件白名单扩展（若 k90-port-ref 是干净重克隆才需要；我已应用到当前克隆）
git -C k90-port-ref apply --check -p1 < turbo4pro-port/onyx/phase4b-firmware-allowlist.patch 2>/dev/null \
  && git -C k90-port-ref apply -p1 < turbo4pro-port/onyx/phase4b-firmware-allowlist.patch

# 2) 用户态文件提取（读已就位的 3 个 dmg，约 15 GB，只做一次）
IPSW_DIR=$PWD/hackios-xnu-kernel/out/ipsw/v57/26 bash hackios-xnu-userland/ios26/fetch.sh

# 3) 全量构建（kernel + loader + images + boot，逐阶段日志在 out/release-build/）
bash tools/release/build-all.sh
# 或最小化只出可 fastboot 的 boot 镜像（不依赖 Docker/mesa）：
cd hackios-xnu-kernel && bash common/build.sh onyx
#   → out/onyx-boot.img
```

打包时把 `onyx/fw-gpu/` 与 `onyx/fw-touch/` 里的文件都放进 root 镜像的 `fw/` 目录；
驱动侧只认 `fw/` 下的文件名，不认 `fw-gpu/` / `fw-touch/` 这种工作区目录名。
`build-all.sh` 的 `ios` 阶段会校验 `fetch.sh` 产物是否齐备，`kernel` 阶段会自动 `xnu26/apply.sh` 展开源码树并打补丁链。

构建后**必做**镜像入口校验（UniXNU-onyx 的 `text_offset` 陷阱：填错会 `Booting OKAY` 但不执行）：

```bash
# 用仓库自带的 check-image.py 类工具（若有），确认入口地址落在 RAM 内、text_offset 已清零
python3 tools/check-image.py <生成的镜像>
```

---

## 5. 第四步：真机逐级验证（止损阶梯）

刷机前确认：bootloader 已解锁、电量 >50%、USB 连接正常。用 `fastboot boot <镜像>` 先临时启动（不擦写），观察串口/loader 日志。

### 阶梯 0：loader 起来
- 期望：loader 日志出现 `display WxH at 0x...`（确认 fb_base，当前 profile 写 `0xFC800000`）。
- 若卡在这里：UEFI GOP / fb_base 问题，回 Phase 0 的 fb_base 未决项。

### 阶梯 1：内核 8 核启动
- 期望：内核日志显示 8 核、`bootcpu=7`、prime X4 在 `0x700`。
- 验证器可离线复跑：`python3 onyx/verify/verify_topology.c`（编译后）。

### 阶梯 2：平台识别解锁（P3）
- 期望：`annibale_platform_is_annibale()` 返回 true——表现为 GPU dispatch / cpufreq / camera 服务不再静默跳过。
- 若无任何 GPU/cpufreq 日志：P3 补丁未生效或 `-DPLATFORM_ONYX` 未传入内核构建。

### 阶梯 3：GPU 首帧止损点（最关键）
- 当前 `adreno8=20`：期望日志 `adreno8: GPU CP wrote 0x600dc0de to scratch`。
- **看到这行 = 首帧止损点达成（GO）**。
- 若失败：按 `phase2-GPU首帧止损点报告.md` 的 L0→L3 分级排查，停在此级，不要往下做触摸。
- 确认后把 conf 改成 `adreno8=23` 重建，让 `AnnibaleGPU` 服务发布（L4）。

### 阶梯 4：触摸（P4）
- 期望：`touchscreen=3` 下出现 `onyx-touch:` 日志，NT38771 探测成功，固件从 `fw/` 加载。
- 若报 `no NT38771 firmware in fw/`：确认 `fw-touch/` 的 4 个 NT38771 blob 已被打包进启动镜像的 `fw/` 目录（不是只放在工作区）。

### 阶梯 5：按键 / 电池 / Wi-Fi
- 按键（power/volume）应直接可用（硬件一致，无需补丁）。
- 电池电量若不准：已知硬件差异，后期适配 GPIO。
- Wi-Fi 若不可用：已知 WCN7750 总线差异，属后期。

---

## 6. 止损规则（重申）

1. **阶梯 3 是主止损点**：GPU scratch 回读 `0x600dc0de` 之前，不做触摸/显示服务。
2. 每级失败停在本级，按对应 Phase 报告逐项排查，不要跳级掩盖问题。
3. 触摸驱动是 defixoff 真机验证代码的机械移植，硬件层逐字保留；若真机异常，优先核对 SPI/GPI/SMMU 地址（已在代码注释标注来源）。
4. 本机固件已全部提取（GPU 5 个 + 触摸 4 个），IPSW 因沙箱域名限制待用户在自己的终端下载；**以上离线部分已全部验证通过；真机能否出首帧以阶梯 3 日志为准**。

---

## 7. 交付文件索引

- `README.md` — 项目总览与各 Phase 链接
- `phase0-地址校验报告.md` / `phase0-补丁验证报告.md`
- `phase1-8核拓扑接线报告.md`
- `phase2-GPU首帧止损点报告.md`
- `BRINGUP-完整执行手册.md`（本文）
- `onyx/onyx.conf` / `onyx.platform.c` — 已填实证值的 profile
- `onyx/phase1-8core-topology.patch` — loader 8 核
- `onyx/phase2-gpu-firmware-alias.patch` — GPU 固件名别名
- `onyx/phase3-platform-gate.patch` — 内核平台识别（onyx GIC）
- `onyx/phase4-touch-nvt-wiring.patch` + `onyx/annibale_nvt.c` — Novatek 触摸
- `onyx/phase4b-firmware-allowlist.patch` — 母项目固件白名单扩项（onyx GPU + 触摸）
- `onyx/fw-gpu/`（5 个）/ `onyx/fw-touch/`（4 个）— 已从官方 super.img 提取的固件
- `tools/extract-firmware-mac.sh` / `tools/get-ipsw-mac.sh` — 固件提取 / IPSW 下载
- `onyx/verify/verify_gpu_firstframe.py` / `verify/verify_topology.c` — 离线验证器
