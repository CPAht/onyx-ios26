# 开发指南

适用：macOS 14+ / Xcode 15+（命令行工具即可）。本项目**不需要 Docker**：内核、用户态与驱动都在 macOS 原生工具链下构建；这也是 `docker/` 目录里只有说明没有容器的原因。

## 1. 环境

| 依赖 | 用途 | 检查 |
|---|---|---|
| Xcode CLT | `clang`、`ld`、`codesign`、`hdiutil`、`lipo` | `xcode-select -p` |
| Python 3.10+ | 全部主机脚本 | `python3 -V` |
| Rust（stable） | `backend-xnu-adreno` | `rustc -V` |
| `adb` / `fastboot` | 真机 | `adb version` |
| 7-Zip（可选） | 解 IPSW 的 DMG | `7z i` |
| `liblzfse`（可选） | IPSW 里 LZFSE 压缩项 | `brew install lzfse` |

交叉编译目标固定为 `arm64e-apple-ios<version>`；iOS SDK 用本机 Xcode 里最新的即可，用户态二进制由 Xcode 的 `clang` 生成，运行时再由 `codesign -s -` 做 ad-hoc 签名。

## 2. 内核

```sh
cd hackios-xnu-kernel          # 本地分支 onyx-port
./xnu26/apply.sh               # 把 xnu26/patches + files 同步到 xnu-src
./xnu26/build-macos.sh         # 增量 make，产出 mach.development.onyx-<tag>
```

要点：

- `xnu26/patches/` 是补丁序列，`xnu26/files/` 是整文件覆盖；两者都会同步到 `xnu-src/xnu-12377.121.6`；
- 本轮 onyx 的工作分支是 `onyx-port`，相对 K90 v0.3.9 基线有 23 个提交，已导出到 `patches/kernel/`；
- **不要用 `git checkout v0.3.9 -- <file>` 覆盖带 `platform_is_onyx` 的文件**（原因见[逆向分析 §1.1](analysis/2026-12-28-k90-v039-codebase-review.md)）；
- 内核镜像不随仓库分发，只记 sha256。

## 3. Metal 驱动（NativeMetal）

```sh
cd native-metal-onyx           # 分支 onyx-a825-ios26
./build-stage2-ios26-arm64e.sh
# 产物：build-onyx-a825-ios26-arm64e/NativeAdrenoMetalV2.dylib
```

组成：

| 目录 | 语言 | 职责 |
|---|---|---|
| `objc/NativeAdrenoMetalV2/` | ObjC++ | Metal 协议实现、命令缓冲、诊断日志（`NM-VN`） |
| `rust/backend-xnu-adreno/` | Rust | BO / IOVA / PM4 提交 / 16 KB 页对齐 |
| `rust/native-metal-v2-ffi/` | Rust | C ABI |
| `cpp/pm4-a740/` | C++ | PM4 包与 A7XX/A8XX 描述符 |
| `schema/` | C/Rust | 跨层常量（`NM_ADRENO740_PAGE_BYTES` 等） |

签名与打包成 bundle 的步骤见 [diag17 记录 §2](progress/2026-12-28-diag17-16k-page-fix.md#2-构建与注入流水线)。

## 4. 用户态与系统卷

```sh
./tools/extract_ipsw.py --ipsw <Restore.ipsw> --out ios26-iPhone18_2
./tools/build-system26-iphone18.2.sh      # 组装 sysroot + 打 system26.apfs
```

脚本头部有四个路径需要按本机改：userland 工作区、IPSW 解包目录、输出目录、APFS 工具目录。

## 5. 改一个 dylib 的最短路径

不需要重打系统卷：

```sh
python3 tools/apfs_inject.py --image out/root-diag16-pad.apfs \
    --path /lib/NativeAdrenoMetalV2.bundle/NativeAdrenoMetalV2 \
    --binary /tmp/bundle/NativeAdrenoMetalV2 \
    --output out/root26-helper-onyx-fw-diag17.apfs
```

脚本会：定位 inode → 校验原 decmpfs 头 → 用 64 KiB zlib 片段重写 ResourceFork → 重算 Fletcher-64 → 读回校验 sha256。全程约 30 秒。

## 6. 打 boot 镜像

```sh
python3 tools/repack_boot.py --base out/boot-ios26-onyx-diag12pad.r54.img \
    --kernel out/mach.development.onyx-diag14 \
    --ramdisk out/root26-helper-onyx-fw-diag17.apfs \
    --output out/boot-ios26-onyx-diag17.r54.img
```

`XNUP` 载荷的条目顺序是 `loader.efi` / `kernel` / `ramdisk` / `resident` / `bootlogo` / `cmdline`，对齐按条目自身长度补齐 16 字节。设备树在 gzip 流之后，**不能丢**，否则 UEFI 拿不到 DT。

## 7. 发布

1. 跑一遍[真机调试手册](plan/device-test-playbook.md)的判据；
2. 记录所有产物的 sha256（kernel / dylib / apfs / boot img）；
3. 更新 `CHANGELOG.md` 与对应 `docs/progress/`；
4. 打 tag，附件只放可由用户自己合成的中间产物或纯脚本，不放 Apple 系统文件与厂商固件。

## 8. 目录约定

```
docs/{analysis,plan,progress,backlog,contracts}
tools/            主机脚本；每个脚本 --help 自解释
patches/kernel/   onyx-port 相对 K90 基线的补丁序列
patches/legacy-uefi/  早期 RAM-only 阶段补丁
docker/           说明为什么当前不需要容器
```

原始日志、IPSW、固件、成品镜像、截图都留在本地，不进仓库。