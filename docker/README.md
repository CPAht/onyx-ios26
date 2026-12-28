# 容器环境（当前不使用）

本项目**没有**容器化构建：

- 内核与 Metal 驱动必须在 macOS 上构建（需要 Apple 的 `clang`、`ld`、`codesign` 与 iOS SDK，arm64e 产物无法在 Linux 容器里生成）；
- 用户态与系统卷组装依赖 `hdiutil` 解 DMG、`codesign` 做 ad-hoc 签名，同样只在 macOS 上可用；
- 主机脚本是纯 Python 3，无第三方二进制依赖，本机直接跑即可。

因此 `docker/` 目录只保留这份说明，避免别人误以为有镜像要拉。

## 未来可能需要容器化的部分

如果要把 Mu-Silicium 的 `onyxPkg` 纳入本仓库构建，那一步可以容器化（edk2 的 `nasm` / `iasl` / `uuid-dev` 依赖在 Linux 上和 macOS 上都能装），届时的形态会是：

```sh
docker build -t onyx-uefi -f docker/Dockerfile .
docker run --rm -v "$PWD/hackios-xnu-kernel:/work" onyx-uefi
```

在真正做这一步之前不会提交未经验证的 Dockerfile——这个仓库的规矩是「没跑过的东西不写进构建文档」。
