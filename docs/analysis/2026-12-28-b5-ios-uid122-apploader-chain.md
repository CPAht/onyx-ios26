# B5 补采：iOS 侧 UID 122 外部 TA 加载链与内核对照（2026-12-28）

> 只读取证 Android 17（`OS4.0.4.0.XOLCNXM_17.0`）真机 `/vendor/lib64` 与 `qseecomd`，逐层还原 `QSEECom_start_app` 对应的 UID 122 外部签名 TA 加载链，并与 iOS 内核树 `xnu/files/bsd/dev/annibale/annibale_qtee.c` 现有能力对照。**未改内核、未上机**。

## 1. 证据来源

| 文件 | 取证手段 |
|---|---|
| `qtee-libs/libminkdescriptor.so` (84 KB) | `nm -D`、`objdump -d`、字符串 |
| `qtee-libs/libQSEEComAPI.so` (83 KB) | `nm -D`、`objdump -d`、字符串、`.rodata` 指针定位 |
| `qtee-libs/libdmabufheap.so` (100 KB)、`libqcbor.so` (51 KB) | 符号/依赖核验 |
| `qtee-libs/qseecomd` (68 KB)、`vendor.qti.hardware.qseecom-V1-ndk.so` (132 KB) | 符号核验（AIDL `startApp`/`startAppV2`） |
| `qtee-dmesg-full.txt`、`qtee-props.txt`、`qtee-devnodes.txt` | 真机运行时交叉验证 |
| `gfonyx.{mdt,b00..b08}`、`gfonyx.b01` | 待加载 TA 本体 |

真机交叉证据：`dmesg` 中 `root object invocation ... (1100) and op 5`、`qtee-47 ... (1001)`；`/dev/dma_heap/qcom,qseecom` 与 `/dev/dma_heap/qcom,qseecom_ta` 存在、**无 `/dev/qseecom`**；`/dev/smcinvoke` 为 SMCInvoke 字符设备。

## 2. 完整调用链（实测地址与常量）

```
QSEECom_start_app(&handle, path, "gfonyx", 0x1000)                [libQSEEComAPI.so:0x9ce0]
  └─ getAppLoaderObject(uid = 0x7a = 122)                          [0xace8]
       ├─ TZCom_getClientEnvObject(&client_env_obj, ...)           [libminkdescriptor.so:0x8968]
       │    └─ MinkDescriptor_getRootEnv(4, 0x1000)                [0xc26c]
       │         ├─ open("/dev/smcinvoke", O_RDWR=2)                [0xc2b0, path@0x3116]
       │         ├─ ioctl(fd, 0xc0109803, &root_handle)            [0xc2d4, 输出 root object]
       │         └─ QCBOR 凭据 {uid=122, getuid(), timestamp} →
       │            IClientEnv_register (arginfo 0x1100, op 5)     [0x8a90..0x8cb0]
       ├─ TimedRetryForwarder_new(0x000668a0, 5, client_env_obj, &out) [0xad54]
       └─ invoke(out, op=0, arginfo=0x1001, ...) → compat apploader object [0xadf4]
  └─ invoke(apploader_obj, op=2, arginfo=0x1011, {...})            [0x9ea0..0x9ea8]
       ├─ 文件名拼装：<path> + <app_name> + ".b00"                 [0xa080..0xa0d4, ".b00"@0x3a60]
       ├─ BufferAllocator(heap = "qcom,qseecom" 或 "qcom,qseecom-ta",
       │                  handle 对象大小 0x190=400 B, align 24/30) [0xb314..0xb35c]
       ├─ TZCom_getFdObject(dma_heap_fd) → SMCInvoke FD Object     [libminkdescriptor.so:0x8ee4]
       └─ 加载 .mdt + .b00..b08 拆分 ELF，经 QTEE 验签（小米三级 ECDSA P-256）
```

关键数值逐条复算：

| 项 | 实测值 | 反汇编依据 |
|---|---|---|
| compat apploader UID | `0x7a` = **122** | `0x9df4`、`0xb9f8`、`0xd170` 三处 `mov w0, #0x7a` |
| SMCInvoke 设备/IOCTL | `/dev/smcinvoke`；`ioctl(fd, 0xc0109803, &root)` | `libminkdescriptor.so:0xc26c..0xc2d8` |
| CBOR 凭据注册 | `QCBOREncode_OpenMap_3` / `AddInt64_3` / `getuid` / `IClientEnv_register`；`arginfo=0x1100`，`op=5` | `libminkdescriptor.so` 字符串 + `0x8a90..0x8cb0`；真机 dmesg `root object invocation ... (1100) and op 5` |
| 回调监听注册 | `arginfo=0x1001` | `libQSEEComAPI.so:0xadf0`；真机 dmesg `qtee-47 ... (1001)` |
| 重试转发对象 | `TimedRetryForwarder_new(0x000668a0, 5, client_env_obj, &obj)` | `0xad54..0xad64` |
| TA 加载调用 | `op=2`、`arginfo=0x1011`、`CListenerCBO` vtable `0xf470` | `0x9e78..0x9ea8` |
| 加载成功/已加载错误码 | `0`（成功）；`0x18=24` 分支为 "App already loaded in QSEE" | `0x9eb4`、`0x9edc..0x9ef8` |
| shared buffer | `0x1000` (4096 B)，`libgf_hal.so:0x2c0c4` | 见 `2026-12-28-b5-gfonyx-ta-protocol.md` §2 |
| DMA heap 名称 | `qcom,qseecom` / `qcom,qseecom-ta` | `0xb318..0xb324`（`.rodata@0x3a53/0x3a65`），真机 `/dev/dma_heap/` 已证 |
| FD Object 封装 | `TZCom_getFdObject(fd)`：32 B 对象 `{vtable@0x10380, 0, type=1, fd}`，错误 `-0x61` | `libminkdescriptor.so:0x8ee4..0x8f90` |
| TA 文件 | `<path>/gfonyx.mdt` + `.b00`..`.b08`；`.b00` 路径由字符串拼装 | `0xa0a0..0xa0d4`；真机 `gfonyx.mdt` 含 3 张 ECDSA P-256 证书，见 `...-keystore-signing.md` |

`QSEECom_start_app_V2@0xb904` 与 `QSEECom_start_app@0x9ce0` 同走 `0xace8` 的 UID 122 路径（`0xb9f8`），二者仅在传入 callback / Ashmem 参数上不同。AIDL 服务端 `vendor.qti.hardware.qseecom-V1-ndk.so` 暴露 `IQSEECom::startApp` / `startAppV2` / `sendModifiedCommand`（`ModifiedBuffer` 4 项数组），`qseecomd` 同样链接 `TZCom_getClientEnvObject` 与 `TZCom_getFdObject`。

## 3. iOS 侧 `annibale_qtee.c` 逐项对照

`xnu/files/bsd/dev/annibale/annibale_qtee.c`（766 行，内核提交 `8d3eef5`）现具备：

| 现有能力 | 实现 |
|---|---|
| QTEE SMC64 调用 | `qtee_smc64` / `QTEE_SMC_INVOKE` + legacy 回退 |
| ShmBridge | `qtee_shm_enable` / `qtee_shm_alloc` / in/out 共享缓冲 |
| SMCInvoke 对象调用 | `qtee_invoke(obj, op, ...)` |
| Root clientEnv | `QTEE_ROOT_OP_REG_CRED=5` / `REG_LEGACY=2`、`QTEE_CLIENTENV_OP_OPEN=0` |
| 内嵌 TA 加载 | `QTEE_UID_APPLOADER=3`、`QTEE_APPLOADER_OP_EMBED=2`，仅加载 4 B 名称 `'qwes'` |
| QSEE listener | `qtee_listeners[3]`：RPMB `0x2000`、FS `0x0a`、TIME `0x0b` |
| CPFM | `QTEE_UID_CPFM=119`（`qwes`） |
| 分区读取 | `annibale_ufs_part_read()` |

与 UID 122 外部 TA 加载链的**缺口**（逐项，缺一不可）：

1. **UID 122 路径不存在**：仅有 UID 3 的 `IAppLoader_loadEmbedded`（内嵌 `qwes`）；外部签名 TA 需 compat apploader UID 122 + `op=2, arginfo=0x1011`，与 UID 3 不等价。
2. **无 `/dev/smcinvoke` 客户端与 CBOR 凭据注册**：`qtee_client_env_open` 走 QTEE SMC64 的 `IClientEnv_open`，不是 Android 17 的 `MinkDescriptor_getRootEnv` → `ioctl(0xc0109803)` → QCBOR `{uid,getuid,timestamp}` → `IClientEnv_register(arginfo=0x1100, op=5)`；真机 dmesg 的 `root object invocation (1100)` 证明运行时确实走此路径。
3. **无 `TimedRetryForwarder` / `arginfo=0x1001` 回调监听对象**：`CListenerCBO` vtable 与 `qtee-47 ... (1001)` 对应监听未在内核实现。
4. **无 dma-buf heap 分配与 FD Object 封装**：缺 `/dev/dma_heap/qcom,qseecom` / `qcom,qseecom-ta` 客户端、`TZCom_getFdObject` 等价的 32 B FD Object、以及把 FD 编入 `qtee_invoke` 参数列表的能力。
5. **无 `.mdt` + `.b00..b08` 拼装/验签加载路径**：`annibale_ufs_part_read()` 可只读分区，但没有把 `gfonyx.mdt` ELF 头 + 9 个 hash segment 经 QTEE 校验并加载的 SMC 流程；且厂商签名链（小米三级 ECDSA P-256）要求原样加载，不可重签。

## 4. 边界与结论

- 本轮补采把「缺 QTEE TA 加载 SMC 编号」收敛为**完整 UID 122 外部 TA 加载调用约定**（`/dev/smcinvoke`、IOCTL、CBOR、arginfo/op、DMA heap、FD Object、重试转发、`.b00` 拼装）。
- 但 iOS 内核侧上述 5 项能力均未实现，`annibale_qtee.c` 仍不能加载 `gfonyx`；`annibale_fp_onyx.c` 的 ENROLL/MATCH/LIST/DELETE/TOKEN_TEST 继续 `EOPNOTSUPP` + `TA_BRIDGE_PENDING`。
- 下一步若推进，应先在 iOS 侧实现 (2)+(4)（SMCInvoke 客户端与 dma-heap FD Object），再以 `gfonyx.mdt` 实测 UID 122 `op=2` 加载返回码为准逐步对齐；**未上机前不猜改内核常量**。
