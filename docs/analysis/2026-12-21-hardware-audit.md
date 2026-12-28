# 红米 Turbo 4 Pro (onyx / POCO F7) 真机硬件对账
> 数据源：bugreport-2026-12-18-140432.zip + 本地 stock vendor_boot DTB（vendor_boot.img-fdt@23f3000.dtb）。
> 系统路线：仅 iOS 26.6.2（XNU 12377），不动 16.5 线。

## 主控 / CPU
- SoC：Snapdragon 8s Gen4，平台号 qcom,tuna，msm-id 0x28f（SM8735）。
- 8 核（/proc/cpuinfo 实测）：
  - cpu0..6：CPU part 0xd81 = Cortex-A720（小/中核，mpidr 0x000/0x100/…/0x600）
  - cpu7：CPU part 0xd82 = Cortex-X4 prime（mpidr 0x700，3.21GHz）
- 平台条目现状：core_mpidr {0x000,0x100,0x200,0x300,0x400,0x500,0x600,0x700}，small_cores=0x7f，bootcpu=7 cpus=8 —— 与真机一致。
- 注意：日志里 loader 列出的核心顺序 `700 600 500 400 300 200 100` 只有 7 个、缺 0x000，且 `core 700: firmware answers 0 to the request to start it`（PSCI 拉起失败），列为 SMP 待查项。

## 内存
- 16GB LPDDR5X（MemTotal 15.59GB）。内核分区表显示 16G zones。
- 预留区（DTB）：smem_region@0x81d00000；ipa_fw_region@0x94e80000；ipa_gsi_region@0x94e90000；ramoops_region；pmic_minii_dump_region@0x823e0000。

## GPU
- Adreno 825（gen8），kgsl-3d0 @0x3d00000；kgsl-smmu / kgsl-iommu @0x3da0000。
- reg 片段：0x3d00000/0x40000、0x3d50000/0x10000、0x3d61000/0x3000、0x3d9e000/0x2000、0x10900000/0x80000、0x10048000/0x8000、0x10b05000/0x1000。
- 阶段：后置（内核过 BSD/IOKit、根卷挂载之后再做 GPU）。

## 显示 / 触摸
- 面板：1280×2772，120Hz，o10u DSC video 模式；cell AHC551P0DAAE4；面板串 `qcom,mdss_dsi_o10u_42_02_0a_dsc_vid`。
- MDSS：MDP @0xae00000；DSI ctrl0 @0xae94000；DPU INTF_1。
- 触摸：Novatek NT38771，挂在 i2c/spi @0xa90000（reg 0xa90000/0x4000）；触摸刷新 480Hz（报告采样 2560Hz）。
- 现状偏差：内核默认 fbwidth=1206 / fbheight=2622 是 K90 参数；loader 屏显 1260×2800。上屏阶段需改成 1280×2772。

## 存储
- UFS 4.1，1TB；UFS 控制器 @0x1d84000（loader 日志已确认 probe）。
- 现状：`ufs: no partition information: the block service is off`（loader block service 未提供分区表）；根卷 `root_apfs=ufs_darwin` 依赖该通道，列为根挂载待查项。
- darwin 容器：sda35（NXSB 头已回读校验）；本地无 darwin_var / darwin_nvram 分区，panic/klog 不落盘，只能靠 loader 内存缓冲取日志。

## 电源 / PMIC
- SPMI @0xc42d000；pmk8550@0（PMIC 主控）；pwrkey pon_hlos@0x1300。
- 副 PMIC：pmxr2230（s1/s2/s3、l1..l6 轨）。
- 电量计：BQ27Z561（与 defixoff onyx 一致）。电池 7550mAh。

## USB / 网络
- ssusb @0xa600000（dwc 系，gadget qti）。
- WiFi/BT：WCN7750（集成蓝牙 + 2.4/5/6GHz WiFi）。

## 当前挂点（基线 R0 复现）
- 内核走到 IONVRAM `handleEphDM: ephemeral-data-mode not supported` 后 hang，未进入 BSD init / IOKit 根挂载。
- 待 A/B 变量：① 单核 cpus=1 隔离 SMP 拉起；② bootcpu=1 cpus=7（对照 onyx 16.5 好配置）；③ 再查 UFS block service / 根挂载。

## 显示花屏诊断（12-18 下午，loader 菜单阶段）
- 现象：真机 loader 菜单**逐行横纹/斜移/错位**、看不清；USB `oem screenshot` 读回的显存 PNG 完全清晰。→ loader 画进显存的内容/宽高/行宽/格式本身没问题，问题在扫描显示链路的帧缓冲几何。
- 实测对照（Android 态 root 读 DRM/SDE + u-boot DTS）：
  - u-boot DTS `sm8735-onyx.dts` simple-framebuffer@fc800000：`width=1260 height=2800 stride=1260*4=5040`，format a8r8g8b8；DTS 注释写明这是**照搬 redwood 参照、在 onyx 真机 "not yet seen" 的假设值**（注释里旧面板尺寸 1125×2436 也已过时）。loader 经 GOP 读到同一组：`1260×2800 stride 5040 BGRX base 0xfc800000`。
  - 真机面板：`1280×2772`，60/90/120Hz（当前 60）。DRM `dri/0/framebuffer` 主层 AB24（SDE 压缩 tile，modifier 0x5000…01）：`1280×2784 pitch 5120`；SDE `sspp-linewidth=0x1400=5120`（=1280×32bpp），与主层 stride 互证。
  - 错位机理：扫描层 MDP/DSI 按 stride **5120** DMA，loader 按 **5040** 写每行，逐行差 80 字节累积 → 横纹/斜移；宽 1260≠1280、高 2800≠2772 同时不符。
- 修复方向（RAM-only，不刷普通分区）：
  1. 把 DTS simple-framebuffer 节点改为真机几何：`width=1280`、`height=2772`（高度是否按 SDE 对齐 2784 待真机验证）、`stride=5120`、reg 大小 `1280×2772×4`，重建 u-boot.bin 随 ramdisk 加载。
  2. 核对 loader 平台硬编码 `platform_onyx`（1280×2772 stride 5120）与之一致；GOP 路径只取 info 宽高/行宽、未读 pixel_format，需一并确认像素通道。
- 未决项：ABL cont_splash 缓冲在 0xfc800000 的真实格式/stride（线性还是 SDE 压缩）上屏前再核；u-boot 不重配面板时钟/时序，沿用 ABL 留下的 MDP 配置。

### 方案 A 实施记录（12-18 15:06）
- 改动：`loader_06_usb_entry.inc` GOP 分支，`PLATFORM_ONYX` 编译目标下保留 fb_base=0xfc800000，覆盖 `width=1280 height=2772 stride=1280*4=5120`（不再采用 GOP info 报错的 1260×2800/5040）。改动前备份：`xnuloader/loader.efi.bak-1218-gopgeo`、`loader-wip/loader-phone.efi.bak-1218-gopgeo`、`loader_06_usb_entry.inc.bak-1218-gopgeo`。
- 工具链：loader 链接器为工程内 `turbo4pro-port/tools/bin/lld-link`（转发 Zig 0.13.0 捆绑 LLD 18.1.6），需把该目录加入 PATH；系统 clang 17 编译。
- 产物：新 `loader-phone.efi` / 部署 `xnuloader/loader.efi` SHA256 前缀 `81334feaf54f0d5d9f3a`，158720B；反汇编已见常量 0x500/0xad4/0x1400（1280/2772/5120）。
- 复验：`xl screenshot` 上报几何 `1280 2772 5120 bgra`；USB 读回显存 PNG 卡片/文字/图标正常清晰。**真机目视结果待用户确认**（显存清晰不等于真机清晰，上一轮即显存清晰、真机横纹错位）。
- 待迭代：高度用原生 2772 还是 SDE 对齐 2784；若真机仍错位，再核 ABL cont_splash 真实 stride/格式；必要时转方案 B（改 u-boot DTS simplefb 几何重建 u-boot.bin，u-boot 走 GCC+ELF binutils，不依赖 LLD）。
- 备注：菜单显示 "Loader unknown / Kernel unknown" 是本次构建未设 BUILD_ID/LOADER_VERSION 所致，与显示几何无关。

### 二轮观察（12-18 傍晚，方案 A 部署后）
- 新症状（与一轮"一进去就花"不同）：真机**刚进去清晰 → 随后变花**（错位/横纹/斜纹斜移，隐约可见菜单）→ 又自行好转；花屏形态每次不完全一致。
- 同一时刻 USB 读回的显存（0xfc800000）始终清晰：fix1 三卡片菜单、fix2/fix3 均为 `WAITING FOR HOST` 等待页 + LOADER CONSOLE 日志，几何 `1280 2772 5120 bgra`，文字/卡片可读。
- 状态机梳理（`loader_06_usb_entry.inc`）：`efi_main` → GOP 探测 → `inspect_storage/usb_start` → `ui_boot_menu()` 三卡片菜单；选 Fastboot 后 `menu_enter_fastboot` → `usb_command_loop()` 才画 `WAITING FOR HOST`。当前显存为等待页，说明已离开菜单阶段；要复现菜单花屏需重启进 loader、在菜单阶段观察。
- 缓存/双缓冲事实：
  - fb 绘制路径（`ui_fill/ui_round_rect/ui_draw_text_ex`）**从不 clean_dcache**；`clean_dcache` 只用于通信共享内存（charger_shared / block_shared / hc_area）。
  - 第二缓冲 `0xfd400000`：仅 `ui_flush_splash_fb()` 在 `skip_ufs_arbitration && SCREEN.base==0xfc800000` 时，把 height×stride 从 0xfc800000 拷过去并 clean_dcache；调用点只有 fallback 路径与 fault/panic banner。**主菜单与等待页路径均不 flush**。
  - `0xfd400000 = 0xfc800000 + 0xC00000`。
- 扫描层机理（u-boot `drivers/video/simplefb.c`）：simplefb 仅从 DTS 读 width/height/stride/format/address 写入 `plat->base`，u-boot 自绘行宽用 DTS 值；**面板 DMA 实际扫描几何由 ABL/LK 阶段初始化的 MDP/DSI 寄存器决定**，DTS simplefb 节点值只影响 u-boot 自己，不等于硬件扫描配置。
- stock DTB 静态节点中**无 splash/framebuffer 节点**：splash 缓冲几何是 ABL/LK 运行时传参，静态 DTB 读不到；`sspp-linewidth=0x1400=5120`、`mixer-linewidth=0xa00=2560` 是 SDE 硬件能力上限，非 splash 缓冲实际 stride。面板主缓冲在 Android 为 UBWC 压缩 tile（`ubwc-version 0x50000001`）；splash 缓冲是否线性未证实。
- 反复性判断：固定 stride 错位的花屏形态应稳定一致，不会"时好时坏"。方案 A 已把写缓冲几何切到 1280×2772/5120、显存清晰，但真机仍反复花，说明扫描链路尚有未匹配项（DMA 扫描缓冲地址 / 真实 stride 与高度 / 线性或 UBWC 布局 / TE 撕裂 / 双缓冲未同步），尚未定位到"先清晰后变花"的触发机制。
- 待实证（成本从低到高）：① 回 Android 态 root 读 DRM fb 层真实 stride/width/height/format/modifier 与扫描缓冲地址，必要时读 MDP/DSI 寄存器当前值；② loader 态 dump 0xfc800000 与 0xfd400000 两块内存对比，判断 DMA 扫哪块（xl 现无 memdump/读寄存器命令，需走 fastboot 自定义命令或补工具）；③ 真机花屏阶段拍一张照片，按撕裂（水平切缝）/逐行错位（逐行下移）/tile 压缩错乱（马赛克块）区分形态。

### Android 态 root 实测（方案①，12-18 傍晚，slot _a，boot_completed=1，adbd uid=0 ksu）
- **面板活动模式**：`1280x2772x60vid`（DSC video）；时序 60Hz，htotal 1370（1280+42+16+32），vtotal 5696（2772+2904+2+18）。
- **splash_region**（reserved-memory）：reg=`0x00000000fc800000`，size=`0x02b00000`（43,008,960B ≈ 41MB）；节点**只有 label/name/phandle/reg，无 width/height/stride/format/bpp 属性**。
- **运行态 DRM 帧缓冲层**（`dri/0/framebuffer`）两套布局：
  - 线性层 fb[288]：format=`BG24`(0x34324742)，**modifier=0x0（无压缩）**，size=**1280×2772**，pitch=**3840**（=1280×3，24bpp/3 字节像素），obj size 10,645,504B。
  - 全屏合成层（fb 295/286/296/306/293…）：format=`AB24`(0x34324241)，**modifier=0x500000000000001（UBWC 压缩 tile）**，size=**1280×2784**，pitch=**5120**（=1280×4，32bpp），obj size 14,344,192B。
  - 当前上屏主层 plane-5 fb=296：AB24/UBWC/1280×2784/pitch5120，crtc-pos 1280×2772；另有 plane-6 fb=303 全屏同布局；plane-4 状态栏 1280×160/pitch5120。
- **无 legacy fbdev**：`/sys/class/graphics`、`/dev/fb0` 均不存在（纯 DRM/KMS）；`/proc/cmdline` 无 fb/splash/stride 参数（仅 `video=vfb:640x400,bpp=32` 虚拟帧缓冲占位）。
- **clients**：`vendor.qti.hard`(2009)、`vendor.xiaomi.h`(2079)，全是 SurfaceFlinger 合成客户端；**运行态这些缓冲都是 SF 分配的 GPU 合成层，不代表 ABL/LK 留给 u-boot/loader 的开机 splash 缓冲布局**。
- **寄存器 dump 受限**：`debug/sde_reg` 默认仅 6 行（0x00–0x50，近乎全 0，0x50 行见 0x50000001），`vbif_reg` 仅 1 行；受 `dump_mode/reg_dump_blk_mask` 控制，且已被 SurfaceFlinger 重配，**运行态读不到 ABL splash 阶段的线性缓冲 stride/格式/地址配置**。
- **方案①结论**：运行态可确认面板原生分辨率 1280×2772@60、splash_region 基址/大小、Android 合成层走 UBWC(AB24/2784/5120)；但 **ABL splash 缓冲的真实 bpp/stride/高度/线性或 UBWC，运行态无法回溯**，必须在 **loader 态（MDP 尚未被 Android 重配）** 读 MDP layer 0 寄存器，或 dump splash_region 内存比对 ABL 留下的首帧。

### 三轮：SDE 寄存器取证 + dcache 写回假设 + 测试图案（12-18 15:40-16:00）
- loader 态 dump SDE SSPP0（`$W/logs/reg/loader-sspp0.raw`）：SRC_SIZE=OUT_SIZE=1280×2772、SRC0_ADDR=0xfc800000、YSTRIDE0=0x1400(5120)、SRC_FORMAT=0x000237ff、OP_MODE=PE_OVERRIDE、UBWC_STATIC_CTRL=0xc0000101（bit31/30/8/0，linear 下这组位是 ABL 自己写的格式选择）、FETCH_CONFIG=0x87。→ 扫描窗口几何与 loader 写显存的几何一致，**几何不是原因**。
- 尝试 `oem memdump ae00000 93800`（整块 SDE reg）→ get_staged 中途 USB 断（读到大块里某个门控/空洞寄存器后 loader 卡住或异常）→ 看门狗复位 → 手机回到 Android。**教训：MMIO 只能小步 rd32，不能整块 memdump；fastboot 不要带 `-s 8b882c23`（loader 的序列号是 xnuloader）**。
- 主假设升级为 **dcache 脏行未写回**：UI 绘制路径（ui_fill/ui_round_rect/ui_draw_text_ex/ui_draw_icon24/ui_draw_spinner_ring）从不 clean_dcache，CPU 写留在 D-cache 脏行里；SDE 直接从 DRAM 取像素 → 屏幕显示的是「旧内容 + 新内容混合」。USB screenshot 是 CPU 读（走 cache）所以永远清晰。也解释「刚进去清晰→变花→又好了」（脏行被逐出/写回的随机性）与「错位/横纹/斜纹」——旧内容是 ABL 留下的另一套几何的画面，按 5120 stride 去看就是斜纹错位。
- 改动（loader-wip，12-18 15:55 构建，sha256 前 24 位 `9cc8411df7a923ba8d4c9dde`，155136B）：
  - `ui_font_private.h`：新增 `ui_clean_fb()`（clean_dcache 整屏），在 `ui_fill`/`ui_round_rect`/`ui_draw_text_ex`/`ui_draw_icon24`/`ui_draw_spinner_ring` 末尾各调用一次（每画完一块就把脏行写回 DRAM）。
  - `loader_06a_screen_ui.inc`：新增 `ui_test_pattern()`（8 色竖条 白/黄/青/绿/品红/红/蓝/黑 + 4px 白边框，画完 clean，并置 UI.ready=0 冻结 ui_tick）。
  - `loader_06_usb_entry.inc`：新增 `oem fbclean`（只 clean 不画）、`oem testpat`（画测试图）两条快启命令。
  - 部署：`xnuloader/loader.efi`（备份 `loader.efi.bak-1218-fbclean` = 上一版 memdump 159232B）。
- 真机状态（15:57）：`xl reload`（要 `DEVICE=onyx XL_FIRMWARE=u-boot`）→ 菜单 → `oem fbclean` → `oem clearscreen`（打断菜单进 usb_command_loop）→ `oem testpat`。显存取回确认图案正确（/tmp/pat.bin，bars 颜色对）。**真机目视结果待用户确认**：屏幕是否清晰 8 条竖彩条+白框；若清晰 → dcache 根因坐实；若依旧斜/错位 → 几何外还有别的原因，继续查 MIXER/INTF/DSC。
- 顺带发现：Mac 上有个 USB 摄像头（XiaoMi Webcam，/tmp/camgrab 可抓帧 1280×720），当前对着房间没对手机；若用户把它对着手机屏幕，可由助手直接看图判断真机画面。
- 注：`oem clearscreen`、`oem memmap`、`oem run` 等属于 lc_blocked_cmd，会打断 boot menu 倒计时；`oem fbclean`/`oem testpat` 不会。fastboot_idle_resident() 在菜单被打断后为真 → watchdog 一直喂 → 可长驻测试图案。
