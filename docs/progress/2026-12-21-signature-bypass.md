# 红米 Turbo 4 Pro（onyx）iOS 26.6.2 移植 — run90 签名绕过诊断突破

日期：2026-12-21　设备：Redmi Turbo 4 Pro / onyx（SM8735 骁龙 8s Gen4，16GB+1TB）　方式：RAM-only，全程不写分区、不改内核

## 一句话结论

加上三个签名绕过参数后，困扰多次 run 的 `ContextService.xpc` 非平台二进制 panic **彻底消失**，系统第一次**稳定跑满 360 秒**，并且 **SpringBoard 真正启动并持续运行**——这是到目前为止离"进入 iOS 系统"最近的一次。新的、唯一的显示卡点已精确定位到**源像素合成层**（surface 没有把 UI 像素拷进 DPU 正在扫描的 framebuffer），与签名、与 DPU 扫描链都无关。

## 一、这次做了什么（单变量）

基于 run89 驱动脚本，只改一个变量——在 cmdline 末尾追加三个签名绕过 boot-arg：

```
amfi_get_out_of_my_way=1 cs_enforcement_disable=1 validation_disables=0x20000
```

来源：Polaris iOS 26.5 的成熟配置；这三个参数在 onyx 当前内核里已内置（二进制字符串确认），无需重编。脚本已用程序精确 diff 验证：相对 run89 仅新增这 3 个参数、无任何丢失。采样点从 15/35/55 延长到 15/35/55/80/110 秒（只影响观测，不影响归因）。

四个镜像哈希全部匹配基线，设备起跑前在 Android、槽位 _a、系统 OS4.0.4.0.XOLCNXM。09:44:37 起跑，09:51:07 返回，共 6 分 33 秒。设备已安全回到 Android（boot_completed=1）。

## 二、三个突破

### 1. 签名 panic 消失

run89 的致命错误：

```
panic(cpu 0): userspace panic: unexpected exec of non-platform binary:
/System/Library/PrivateFrameworks/ContextKit.framework/XPCServices/ContextService.xpc/ContextService:
com.apple.siri.context.service [134]
```

run90 里完全没有这条 panic。`com.apple.siri.context.service` 从 pid 110 正常 spawn、进入 running，并持续活动到 t110（08:02:06）。三个参数生效。

### 2. 全程无 kernel panic，系统稳定跑满 360 秒

run89 只活了 43 秒就 panic 返回；run90 跑满整个 360 秒窗口，日志量持续增长到 8774 行 / 999KB。没有 `PLATFORM_PANIC`、没有 `Panicked task`、没有 `So don't panic`。系统是在跑，不是崩了。

### 3. SpringBoard 真正启动

这是"进系统"最硬的标志，日志里证据充分：

```
pid 6 spawned: user/501/com.apple.SpringBoard, "Successfully spawned SpringBoard[6]"
say 6 SpringBoard: sb26: loaded in SpringBoard
sb26: powerdown hooks installed (6 methods)
pb26: SpringBoard writes poster snapshots as PNG
statusbar26: SpringBoard STUIStatusBarVisualProvider_DynamicSplit: cutout gap 32
backboardd: [SystemShell] System shell connected: SpringBoard.6
backboardd: START WATCHDOG for com.apple.SpringBoard
（后段）sb26: activation call=1、annibalemetal[SpringBoard 6]: blend、
       sb26: wallpaper resumed (SBCoverSheetWillPresentNotification)
```

SpringBoard、backboardd、状态栏、壁纸、poster 快照全部在工作。交接文档此前说的"到 SpringBoard 但无可见桌面、回 Android"里的"回 Android"原因，现在明确就是那个签名 panic——已解决。

## 三、新的、精确的卡点：源像素合成

### 显示链本身是好的

DPU 直扫全程正常，日志证据：

```
mdss_gdsc on；MDSS c0030000, DPU c0030000
intf1: frames 1984 -> 2008 in 200 ms  (= 120 Hz)
ctl0, pipes 0x1 (flush 0x20001); frames flip between 0xfc800000 and 0xfd600000
```

面板在扫、DPU 在跑、双缓冲在翻转。这不是显示链故障。

### 问题在 surface → framebuffer 这一步

```
MiniIOSurface: backboardd created surface: 1206x2622 'BGRA', 4864 bytes/row, 1 plane
annibaledrawable: no AnnibaleGPU service: booted without gpu=1
                  → surface plane 0 using software CPU mirror from 0x115184000
MiniIOMobileFramebuffer: swap 1 ... layers set 0x80000007
mfb: zero-swap surface 1 drawn 0 layers 0x80000007  ← 关键：drawn 0
（全程 swap 只有 4 次）
```

关键点：

1. **swap 全程只有 4 次**，其中两次是 `zero-swap ... drawn 0`——源 surface 到 boot framebuffer 的像素拷贝量是 0。UI 内容根本没被写进 DPU 正在扫的那块 buffer。
2. **尺寸不匹配**：surface 是 1206×2622，framebuffer 是 1280×2772；`tl:src` 显示 `top 169/161`（每帧有偏移）。
3. **GPU 缺席**：`booted without gpu=1`，surface 走的是 CPU 软件镜像（software CPU mirror），合成链是软件路径。

### 截图时序把因果钉死

| 截图 | 时间 | 大小 | 内容 |
|---|---|---|---|
| t15 | ~08:00:32 | 272 KB | 完整 iOS 启动画面：Apple logo、"Handing display to iOS WindowServer..."、进度条 100% |
| t35 | ~08:00:55 | 10422 B | 全黑 |
| t55 | ~08:01:15 | 10422 B | 全黑 |
| t80 | ~08:01:45 | 10422 B | 全黑 |
| t110 | ~08:02:08 | 11175 B | 顶部红绿测试色块（fb_src_tl 探针），UI 区全黑 |

t110 的色块是诊断探针画在内存 framebuffer 上的——它证明**内存 fb 在更新**，但 SpringBoard 的 UI 没有合成进去。所以"黑屏"的准确含义是：**DPU 扫的是一块还在更新、但只有探针色块、没有 UI 像素的 buffer**。

## 四、次要问题（不影响主线，但需记录）

- **persona 错误 694 次**：`Unable to find persona with type 6` / `kpersona_find_by_type() failed`。用户身份服务不完整，可能影响部分 App 数据隔离。
- **UFS OCS3 仍出现**：`slot 1 read LBA ... OCS 3; slot retired, read put in again in another slot` —— 但有恢复机制（换 slot 重读），随后 `apfs: piece read/decode failed (5)` 仍偶发。不是这次黑屏的原因。
- **mobileactivation "Migration failed" usertrap**：反复 spawn 但非致命，不导致 panic。
- **录像转录失败**：仅因缺 `ffmpeg`（工具缺失），不影响截图证据。

## 五、下一步（离桌面可见最近的一步）

主线从"攻签名/攻显示链"转为**攻源像素合成**：

1. 在 `MiniIOMobileFramebuffer` 的 swap/draw 路径上查：为什么 swap 只有 4 次就停？`zero-swap drawn 0` 的判定条件是什么？
2. 核对 surface 1206×2622 到 framebuffer 1280×2772 的映射与 `top 169/161` 偏移——这很可能就是 UI 像素没落进可见区域的原因。
3. 对照 marble 的 LegacyDisplay / IOSurface→framebuffer 拷贝路径（本地已有源码副本 `research/newprojects/case-study/src/marble/`），看它的尺寸/格式/偏移是怎么对齐的。
4. 备选：评估 `gpu=1` 路径（当前是 CPU 软件镜像合成），但要按真机 Adreno 825 的实际支持情况定，不能照抄 marble。

## 六、证据与边界

证据文件（均在 `turbo4pro-port/onyx/ramonly-run88/`）：

- `run90-driver.out`、`run90-capture.out`
- `run90-shots/t15.png`、`t35.png`、`t55.png`、`t80.png`、`t110.png`
- `run90-log-t15.txt` / `t35` / `t55` / `t80` / `t110`（内核+用户态日志）
- `logs/094500-run.log`（loader 侧）
- 脚本 `run90-signbypass-driver.sh`

边界：所有结论来自本次真机 run 的日志与截图，可复核；签名绕过、SpringBoard 启动、源像素卡点均为直接证据。下一步的修复方向是基于源码与 marble 架构的推断，仍需真机验证。本轮全程 RAM-only，未写任何分区，未改内核。
