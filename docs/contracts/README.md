# 跨层契约登记

这些常量会同时出现在内核、驱动、用户态与脚本里，改一处不同步就会产生「编译过、真机挂」的问题。集中登记，改前先查这里。

| 契约 | 值 | 出现在 |
|---|---|---|
| GPU chip_id | `0x44030000`（Adreno 825） | ObjC `NativeAdrenoMetalV2.mm`、`air_to_nir` 分支、内核 `AnnibaleGPU` 匹配 |
| 内核页大小 | 16 KiB（`PAGE_SHIFT_CONST = 14`） | `osfmk/arm/arm_init.c`、`backend-xnu-adreno` 的 `kernel_page_bytes()` |
| GPU view / scanout 粒度 | 4 KiB（固定） | `link_scanout_address`、`unpair_ubwc_anchor_address` |
| BO 句柄上限 | 8192（`GPU_BUFFERS`） | 内核 `AnnibaleGPUMemory.inc`、用户态 slot 分配 |
| GPU buffer slot 大小 | 56 字节 | 内核 |
| IOKit 方法号 | `3` = BO_MAP，`BO_ALLOC` / `BO_IMPORT` / `SUBMIT` / `FENCE` 见源码 | 内核 `nativeAdrenoMethod`、用户态 `transport.rs` |
| 状态码 | `-536870206` = `kIOReturnBadArgument` | 日志判据 |
| 分区名 | `darwin` / `darwin_var` / `darwin_nvram` | loader、脚本、文档 |
| 分区大小 | 16 GiB / 240 GiB / 32 MiB | 同上 |
| 目标机型 | `iPhone18,2` | 身份文件、IPSW 路径 |
| 系统版本 | iOS 26.6.2（`23G90`） | IPSW 缓存目录名 |
| 内核版本 | XNU 12377.121.6 | 内核源码树名 |
| boot 镜像格式 | `ANDROID!` v1 + `XNUP` 载荷 | `repack_boot.py`、`xnuloader` |
| `XNUP` 条目对齐 | 条目自身长度补齐 16 字节 | `repack_boot.py`（易错点） |
| 载荷条目顺序 | `loader.efi` / `kernel` / `ramdisk` / `resident` / `bootlogo` / `cmdline` | 同上 |
| BootUI 等待行 | `[BootUI] Sustaining the boot overlay: pid 27` | 判据 |

## 机器可读版本

`numbers.toml` 是上表的机读副本，脚本可以读它来避免硬编码。修改时两边一起改。