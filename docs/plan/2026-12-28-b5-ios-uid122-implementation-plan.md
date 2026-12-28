# B5 iOS 侧 UID 122 外部 TA 加载链：五项缺项实现方案（2026-12-28）

> **本文是实施方案，不是已实现代码。** 内核树 `/Users/ht/WorkBuddy/2026-12-15-15-38-58/k90-port-ref/hackios-xnu-kernel` 保持 `8d3eef5` 未改动，GPU 继续冻结，全部批次未上机 iOS。
> 依据：`docs/analysis/2026-12-28-b5-ios-uid122-apploader-chain.md`、`...-qtee-apploader-spi-truth.md`、`...-keystore-signing.md`、`...-gf-auth-payload-template.md`，以及内核 `xnu/files/bsd/dev/annibale/annibale_qtee.c`（766 行）/ `annibale_qtee.h` / `annibale_qtee_fs.inc` / `annibale_fp_onyx.c`。
> 纪律：所有常量必须来自真机取证；未取证的 SMC/arginfo/对象布局**不猜写**，以「上机探测 → 返回码对齐」方式闭环；不重签 TA、不伪造模板。

## 0. 现有内核原语（可直接复用，无需另起炉灶）

`annibale_qtee.c` 已具备五项方案的公共底座：

| 原语 | 位置 | 能力 |
|---|---|---|
| `qtee_smc64(smc_id, arginfo, a0..a3, &r1,&r2,&r3)` | `:194` | SMCCC SMC64，`QCOM_SCM_INTERRUPTED` 自动续传（session in x6），`-12`/`-3145800` 忙重试 |
| `qtee_shm_alloc(struct qtee_shm*, size)` | `:270` | `kmem_alloc_contig` + `kvtophys` + 自动试 ShmBridge 模式 1/2，返回物理连续页 |
| `qtee_invoke(obj, op, bi, n_bi, bo, n_bo, oi, n_oi, oo, n_oo, &res)` | `:455` | SMCInvoke 通用对象调用；`QTEE_COUNTS_PACK(bi,bo,oi,oo)`，`QTEE_MAX_ARGS=16`，自动处理 `QTEE_RESULT_INBOUND_REQ` 入站回调循环 |
| `qtee_client_env_open(uid, &obj)` | `:578` | 在已有 `qtee_client_env` 上 `QTEE_CLIENTENV_OP_OPEN=0` 打开指定 UID 对象 |
| `qtee_handle_inbound_cb()` | `:352` | 入站回调分发：`KRNL_SRVR_ID=0`（MAP_REGION 0 / YIELD 1 / SLEEP 2）、`MEM_RGN`/`MEM_MAP`、`CBOBJ_SRVR_ID=0x10` 且 objid 1..3（RPMB/FS/TIME listener） |
| `annibale_ufs_part_read()` | `:27` extern | UFS 分区只读，可用于把安全世界签名 TA 分片预置到内核缓冲（仅镜像来源，不替代 QTEE 验签） |

**关键判断**：Android 17 的 UID 122 链与现有 CPFM UID 119 链**共享同一套 SMCInvoke 对象协议**（`0x72000602` / `arginfo=0x224`、`counts` 打包、`CListenerCBO` 入站回调），因此不是在内核里重新实现一个 QSEECom，而是把现有 `qtee_invoke` 扩展出「CBOR 凭据 → compat apploader → dma-heap FD Object → 外部 ELF 加载」四条上层路径。

## 1. 五项缺项与依赖顺序

实际落地顺序应按依赖倒推，**不能先写 UID 122 加载**：

```
(2) /dev/smcinvoke + CBOR 凭据注册  ──┐
(4) dma-heap 分配 + FD Object 封装  ──┼──▶ (3) Forwarder / 0x1001 回调对象
                                      │        └──▶ (1) UID 122 compat apploader 路径
                                      │                   └──▶ (5) .mdt+.b00..b08 拼装与验签加载
```

| 编号 | 缺项 | 真机已证常量 | 建议落点 |
|---|---|---|---|
| 2 | SMCInvoke 客户端 + CBOR 凭据 | `/dev/smcinvoke`、`ioctl 0xc0109803`、CBOR map `{1:getuid(),6:unix_ms}`、`arginfo=0x1100` | `annibale_qtee.c` 新增 `qtee_smcinvoke_*` 段 |
| 4 | dma-buf heap + FD Object | `/dev/dma_heap/qcom,qseecom` / `qcom,qseecom-ta`、`TZCom_getFdObject` 32 B `{vtable,0,type=1,fd}` | `annibale_qtee.c` 新增 `qtee_dma_heap_*` 段 |
| 3 | Forwarder / `0x1001` 回调对象 | `TimedRetryForwarder_new(0x000668a0, 5, ...)`、`arginfo=0x1001`、`CListenerCBO` vtable `0xf470` | `qtee_handle_inbound_cb` 扩展 `CBOBJ_SRVR_ID` objid 4 |
| 1 | UID 122 compat apploader | UID `0x7a=122`、`op=2, arginfo=0x1011`、成功 `0` / 已加载 `0x18` | `qtee_client_env_open` 之后新增 `qtee_ext_apploader_open` |
| 5 | 外部签名 TA 拼装/验签加载 | `gfonyx.mdt` + `.b00..b08`，3 张小米 ECDSA P-256 证书，`shared buffer 0x1000` | 新增 `annibale_qtee_load_ext_ta()` |

---

## 2. 缺项（2）：`/dev/smcinvoke` 客户端与 CBOR 凭据注册

### 已证真值（Android 17 侧）
- `libminkdescriptor.so:MinkDescriptor_getRootEnv@0xc26c`：`open("/dev/smcinvoke", O_RDWR=2)` → `ioctl(fd, 0xc0109803, &root_handle)` 取得 root object。
- `TZCom_getClientEnvObject@0x8968`：以 `MinkDescriptor_getRootEnv(4, 0x1000)` 取得 root，再按 `QCBOREncode` 生成凭据：
  - `0x8a58` `QCBOREncode_OpenMap_3` 开 map；
  - `0x8a5c..0x8a74` `getuid()` 以 key `1` 写入（`AddInt64_3(map, 1, uid)`）；
  - `0x8a78..0x8a98` `system_clock::now()` 经魔术乘数 `0x20c49ba5e353f7cf`（÷1e6）得毫秒时间戳，以 key `6` 写入（`AddInt64_3(map, 6, now_ms)`）；
  - `0x8a9c` `QCBOREncode_CloseArray`，`0x8aac` `QCBOREncode_Finish2`；缓冲不足按 4 KB 递增重试；
  - `0x8b2c..0x8b38` 以 `arginfo=0x1100` 调用凭据注册（`mov w1,#2`、`mov w3,#0x1100`），真机 `dmesg` 另见 `root object invocation (1100) and op 5`。
- 真机 `dmesg`：`root object invocation ... (1100) and op 5`、`qtee-47 ... (1001)`；`/dev/smcinvoke` 存在。

### 内核落点与实现步骤
在 `annibale_qtee.c` 新增**独立前端**（保留现有 `qtee_client_env_open` 的 UID 3/87/119 legacy 路径不破坏 CPFM）：

1. `qtee_smcinvoke_root_open(void)`：
   - 内核态优先直接走已有 `qtee_invoke(QTEE_OBJ_ROOT, ...)`，把 `arginfo=0x1100` 与 CBOR 凭据作为 `struct qtee_buf_arg bi` 传入；
   - 若 QTEE 返回 `QTEE_OBJ_ERR_INVALID`（`2`，表示要求通过 `/dev/smcinvoke` 字符设备而非直接 SMC 传递凭据），则在 iOS 侧实现 `qtee_smcinvoke_dev_open()`：以 `open("/dev/smcinvoke", ...)` 语义等价的内核函数调用 `spec_open`/`d_open`，按真机 `0xc0109803`（需按 iOS 侧 SMCInvoke 驱动实际 `_IOW` 编码核对，不能直接硬套 Android ioctl 号）取得 root handle。
2. `qtee_cbor_cred_build(uint32_t uid, uint8_t *buf, size_t cap)`：
   - 手写确定性 CBOR map（2 项）：`bf 01 <int(getuid)> 06 <int(now_ms)> ff`（或定长 `a2` map），仅依赖 `<kern/clock.h>` 与 `mach_absolute_time()` → 毫秒，不引入用户态 QCBOR 库。
   - `getuid()` 在内核无直接对应；iOS 侧应取当前进程/启动的 `kauth_cred_getuid` 或固定 `0`（root 注册身份），该值是否参与 QTEE 策略校验须上机以返回码判定。
3. `qtee_client_env_register_with_cred(uint32_t uid, uint32_t *env_out)`：
   - 先 `qtee_invoke(QTEE_OBJ_ROOT, 5, ...)`（与现有 `QTEE_ROOT_OP_REG_CRED=5` 对齐，但带 CBOR `bi`）；
   - 失败 `2` 时尝试 `op=2, arginfo=0x1100`；把 `arginfo` 作为 `qtee_smc64` 或新增 `qtee_invoke_ex(..., uint64_t arginfo)` 的参数暴露，**不改全局 `QTEE_INVOKE_PARAM_ID=0x224`**。
4. 新增 sysctl `kern.annibale.qtee_smcinvoke_mode` 与 `kern.annibale.qtee_cred_op` 记录实际成功的路径/操作号。

### 上机验收判据（不是编译通过）
- `qtee: smcinvoke root opened (mode=..., arginfo=0x1100)`；
- `qtee: clientEnv registered with CBOR cred (op=..., handle=...)`；
- `annibale_qtee_init()` 中 CPFM UID 119 仍成功（向后兼容不回退）。

### 未决 / 风险
- iOS 26 XNU 是否存在 `/dev/smcinvoke` 等价字符设备与 `_IOW` 编码，离线未见源码，**必须上机或查内核设备表确认**；
- `op=2` vs `op=5` 的语义归属（root object vs client env 对象）需用返回码区分；CBOR key 1/6 是否为 QTEE 强制校验字段待验。

---

## 3. 缺项（4）：dma-buf heap 分配与 FD Object 封装

### 已证真值（Android 17 侧）
- `libQSEEComAPI.so:0xb314..0xb35c`：`BufferAllocator` 以 `heap="qcom,qseecom"` 或 `"qcom,qseecom-ta"` 分配，handle 对象大小 `0x190=400 B`，对齐 24/30；`.rodata@0x3a53/0x3a65`。
- 真机 `/dev/dma_heap/qcom,qseecom` 与 `/dev/dma_heap/qcom,qseecom_ta` 存在、**无 `/dev/qseecom`**。
- `libminkdescriptor.so:TZCom_getFdObject@0x8ee4..0x8f90`：把 dma-heap fd 封装为 32 B SMCInvoke FD Object `{vtable@0x10380, 0, type=1, fd}`，错误 `-0x61`。
- `libgf_hal.so` 侧同样需 carveout Ion FD：`ifd_data={ion_size,0,ion_fd,0x20}` 随 `QSEECom_send_modified_cmd` 传入（见 `...-gf-auth-payload-template.md` §1）。

### 内核落点与实现步骤
1. `qtee_dma_heap_alloc(const char *heap_name, size_t size, uint32_t *fd_out, uint64_t *pa_out)`：
   - 优先复用 `qtee_shm_alloc()` 的连续物理页（与 ShmBridge 共用同一 PA 语义），再向 QTEE 侧声明为已注册内存段；
   - 若 QTEE 要求 dma-heap 的具体 fd 描述，则通过 iOS `dma_heap` / `ION` 内核接口分配，导出为可供 SMCInvoke 引用的 FD 句柄。
2. `qtee_fd_object_make(int fd, uint32_t *obj_out)`：
   - 构造 32 B 对象（vtable 指针需来自 iOS 侧 `mink` / `smcinvoke` 内核实现；离线仅有 Android `0x10380`，**不可直接写入 iOS 内核**）；
   - 通过 `qtee_invoke` 的 `oi`（输入对象句柄）或 `bi`（缓冲参数 `type=1, fd`）传入。
3. `qtee_invoke_ex()`：扩展现有 `qtee_invoke` 增加 `uint64_t arginfo` 与「FD 对象参数」编码，保持原签名为 wrapper（兼容 CPFM/RPMB/FS/TIME）。

### 上机验收判据
- `qtee: dma heap 'qcom,qseecom' alloc sz=0x1000 pa=... fd_obj=...`；
- QTEE 在 `op=2, arginfo=0x1011` 时不再返回 `QTEE_OBJ_ERR_INVALID`（`2`）或 `-0x61` 类 FD 描述错误；
- 入站 `MAP_REGION` 回调能映射该缓冲区（沿用 `qtee_handle_inbound_cb` `case 0u`）。

### 未决 / 风险
- iOS 侧是否存在等价 dma-heap 客户端与 FD Object vtable，需查 iOS 26 设备树/内核符号；
- `0x190` handle 对象与 24/30 对齐是否适用于 iOS QTEE，须以加载返回码对齐，不做假设。

---

## 4. 缺项（3）：`TimedRetryForwarder` 与 `arginfo=0x1001` 回调监听对象

### 已证真值（Android 17 侧）
- `libQSEEComAPI.so:0xad54`：`TimedRetryForwarder_new(0x000668a0, 5, client_env_obj, &out)`；`0xad54..0xad64` `mov w0,#0x68a0; movk w0,#0x6,lsl#16` → 超时/重试参数 `0x000668a0`，重试次数 `5`。
- `0xadbc..0xadf4`：在 forwarder 对象上调用 `op=0, arginfo=0x1001`（`mov w1,#0; mov w3,#0x1001; blr x8`），获取 compat apploader 对象；`0xad88` 释放旧 CListenerCBO 用 `op=0xffff`（`QTEE_OP_RELEASE`）。
- `0x9e78..0x9ea8`：`CListenerCBO` vtable `0xf470` 作为 `CListenerCBO_open(..., obj, name, len, ...)` 的回调宿主，`op=2, arginfo=0x1011` 时传入 `name` 与其长度。
- 真机 `dmesg`：`qtee-47 ... (1001)`；现有 `annibale_qtee.c` 的 `CListenerCBO` 仅支持 `CBOBJ_SRVR_ID=0x10, objid 1..3`（RPMB/FS/TIME），且 `counts==0x4020` 特例响应。

### 内核落点与实现步骤
1. 在 `qtee_handle_inbound_cb()` 中将 `CBOBJ_SRVR_ID` 的 objid 范围由 `1..3` 扩展至 `1..4`，新增 `objid=4` 对应 `qtee_ext_ta_cbo`：
   - `op=0` 时按 `counts` 解析监听请求，回写应答缓冲并保持 `cb->result = QTEE_OBJ_OK`；
   - `op=1` / `QTEE_OP_RETAIN=0xfffe` / `QTEE_OP_RELEASE=0xffff` 返回 `QTEE_OBJ_OK`（与现有 listener 一致）。
2. 新增 `qtee_timed_retry_forwarder(uint32_t client_env, uint32_t *apploader_out)`：
   - 用 `qtee_client_env_open` 风格获取 forwarder/compat apploader；重试 5 次，忙时 `IOSleep`（沿用 `annibale_qtee_pfm_check` 的 `QTEE_OBJ_ERR_BUSY=-99` 重试语义）；
   - 以 `arginfo=0x1001, op=0` 取对象；`0x000668a0` 仅作为 Android 侧实测超时参考常量，**iOS 侧须以 sysctl 记录实际生效值，不硬编码为已证**。
3. 把 `arginfo=0x1001` 与 `0x1011` 纳入 `qtee_invoke_ex` 参数表，与 (2)/(4) 共用一个 `arginfo` 通道。

### 上机验收判据
- `qtee: listener ext-ta-cbo (objid=4) registered`；
- `qtee: compat apploader opened (uid=122, arginfo=0x1001, retries=...)`；
- `annibale_qtee_pfm_check()` 现有 5 次重试统计不退化。

### 未决 / 风险
- `0x000668a0` 是 Android 用户态重试器参数还是 QTEE 对象 ID，离线不能定论；
- `arginfo=0x1001` 的入站回调 `counts` 布局未从真机抓到，需上机首轮 `qtee: inbound cb unknown srvr=...` 日志补齐后再实现 `objid=4` 的具体分支。

---

## 5. 缺项（1）：UID 122 compat apploader 路径

### 已证真值（Android 17 侧）
- `libQSEEComAPI.so` 中 UID `0x7a = 122` 出现 3 处：`0x9df4`、`0xb9f8`、`0xd170`（`mov w0, #0x7a`）；`QSEECom_start_app@0x9ce0` 和 `_V2@0xb904` 均经 `0xace8` 的 UID 122 路径。
- `0x9e98..0x9ea8`：`invoke(apploader_obj, op=2, arginfo=0x1011, {name, strlen(name), ...})`；成功返回 `0`，`0x18=24` 为 "App already loaded in QSEE"。
- 现有 `annibale_qtee.c`：`QTEE_UID_APPLOADER=3`、`QTEE_APPLOADER_OP_EMBED=2` 只加载 4 B `'qwes'` 内嵌 TA，与 UID 122 外部签名 TA 路径不等价。

### 内核落点与实现步骤
1. 新增常量（与现有编号分区，保持 UID 3 不动）：
   ```c
   #define QTEE_UID_COMPAT_APPLOADER 122u
   #define QTEE_COMPAT_APPLOADER_OP_LOAD_EXT 2u
   #define QTEE_COMPAT_APPLOADER_ARGINFO    0x1011u
   #define QTEE_COMPAT_APPLOADER_ARGINFO_OPEN 0x1001u
   #define QTEE_EXT_APP_ALREADY_LOADED      0x18
   ```
2. 新增 `qtee_ext_apploader_open(uint32_t *obj_out)`：
   - 走 (2) 的 CBOR 凭据 client env → (3) 的 `arginfo=0x1001, op=0` 获取 compat apploader 对象；
   - 与 UID 3 `qtee_app_loader` 并存（两个静态句柄，不覆盖）。
3. 新增 `qtee_ext_ta_invoke(const char *app_name, uint32_t *ctrl_out)`：
   - `op=2, arginfo=0x1011`，`bi[0] = {app_name, strlen(app_name)+1}`（对齐 `0x9e8c stp x20, x0, [sp,#0x110]` 的 `{ptr, len}` 对），必要时按 `0x9e90 stp x8, x9, [sp,#0x120]` 补 `{out_ptr, 4}`；
   - `res==0x18` 视为已加载，进入「已存在实例查询」分支而非报错。

### 上机验收判据
- `qtee: compat apploader uid=122 opened (obj=...)`；
- `qtee: ext TA 'gfonyx' load invoke -> res=0 (or 0x18 already loaded)`；
- UID 3 `'qwes'` 与 UID 119 CPFM 仍正常。

### 未决 / 风险
- `op=2` 的实际参数个数（`counts`）需以真机 `dmesg` 或上机日志核对，离线仅确认 `{name,len}` 与 `{ptr,4}` 两项在栈上连续；
- UID 122 是否依赖 Android 侧属性值（`persist.vendor.sys.fp.*`）参与 QTEE 策略校验，需上机排除。

---

## 6. 缺项（5）：`.mdt + .b00..b08` 拼装与小米三级 ECDSA P-256 验签加载

### 已证真值
- 真机 `/vendor/firmware_mnt/image/gfonyx.{mdt,b00..b08}` 已全部只读补齐至 `evidence/Turbo4Pro/live-20261228/b5-fp/gfonyx-ta/`，sha256 见 `...-keystore-signing.md` 与实际文件；`gfonyx.mdt` 4,752 B ELF64（ET_DYN / EM_AARCH64，9 phdrs），`0x238` QSEE 哈希/签名头，`0x350` 起 256 B 签名，3 张 ECDSA P-256 X.509 证书三级链至 `0xd4d` 后全 `0xff`；`gfonyx.b01` 6,086,096 B 明文 AArch64 TA 代码段。
- `libQSEEComAPI.so:0xa080..0xa0d4` 拼装 `<path>` + `<app_name>` + `".b00"`，随后由 QTEE 按哈希段逐个接收 `.b01..b08`。
- `libgf_hal.so:CaEntry::startTap@0x2c064`：`QSEECom_start_app(..., "gfonyx", 0x1000)`；`shared buffer 0x1000`。
- 厂商签名链不可重签：iOS 侧必须**原样加载**厂商签名分片，由 QTEE 用内置小米 Root CA 验签。

### 内核落点与实现步骤
1. **镜像来源（离线预置，不改签名）**：iOS 侧无 `/vendor/firmware_mnt/image` 时，由引导/用户态把 `gfonyx.mdt` 与 `.b00..b08` 原样放入指定 UFS 分区或 initramfs 路径，内核通过 `annibale_ufs_part_read()` 或 `vnode_open` 只读取得，**逐片 sha256 与真机一致才允许提交**。不得由内核拼接/重算哈希或签名。
2. `qtee_ext_ta_load(const char *app_name, const char *path)`：
   - 先按 (1) 取得 compat apploader；
   - 以 `<path>/<app_name>.b00` 的全路径作为 `op=2, arginfo=0x1011` 参数，由 QTEE 侧读取并校验 `.mdt` 哈希段 + `.b00..b08`；
   - 共享缓冲按 `0x1000` 分配并注册（复用 `qtee_shm_alloc` + (4) 的 FD Object 封装），作为 `QSEECom_start_app` 的 `sb_buf` 等价物。
3. 新增 `annibale_qtee_load_ext_ta("gfonyx", path)` 导出给 `annibale_fp_onyx.c`：
   - 成功后才允许把 `fp_ta_pending()` 中 ENROLL/MATCH/LIST/DELETE/TOKEN_TEST 的 `EOPNOTSUPP` 切换为真实 TA 命令通道；
   - 失败保持 `TA_BRIDGE_PENDING`，不伪造 `fw_open`/`gk_ready`/`fpapp_ok`。

### 上机验收判据
- `qtee: gfonyx mdt+b00..b08 sha256 verified, sb=0x1000, ctrl=...`；
- QTEE 验签通过且 `op=2` 返回 `0`（或 `0x18` 已加载）；
- `annibale_fp_onyx.c` PROBE 的 `fw_open`/`fpapp_ok` 由真实加载结果驱动，而非常量 0；
- `keymaster64` 握手 `{0x00000002_00000205}` 经 (4)+(5) 通道返回有效 HMAC key 状态。

### 未决 / 风险
- iOS 内核能否直接读取厂商固件分区（SELinux/APFS/UFS 分区布局差异）需上机确认；
- QTEE 验签所用根证书链是否随 `tz.mbn` 一致（即同一设备同一 TZ），必须由真机返回码判定；
- 上述任一项未闭环前，TA 加载不可宣称成功。

---

## 7. 分期实施与总验收口径

| 期 | 内容 | 通过标准（上机可观测） |
|---|---|---|
| P1 | (2) CBOR 凭据 + (4) dma-heap/FD Object | `smcinvoke` root 与 client env 注册成功，入站 `MAP_REGION` 正常，CPFM 不回退 |
| P2 | (3) Forwarder / `0x1001` + (1) UID 122 | `compat apploader uid=122` 打开成功，`op=2, arginfo=0x1011` 返回 `0`/`0x18` |
| P3 | (5) `gfonyx` 分片加载 + `0x1000` 共享缓冲 | QTEE 验签通过、`gfonyx` ctrl 句柄有效、`keymaster64` 握手可用 |
| P4 | 接 `annibale_fp_onyx.c` 与 `GF_CMD_AUTH_*` 命令通道 | ENROLL/MATCH/LIST/DELETE 由 TA 返回码驱动；模板结构补齐见 `...-gf-auth-payload-template.md` §4–5 及后续补采 |
| P5 | MiniAKS / MiniACM 生物解锁钩子 | iOS 侧符号需另行移植，当前内核树不存在，**本期不涉及** |

**验收红线**：编译通过 ≠ 可用；只有 P1–P3 各自在上机取得上表返回码，才允许解除对应阶段的 `TA_BRIDGE_PENDING`。任何一步失败都停在失败层，不用用户态 mock 或伪造模板绕过。

## 8. 明确排除项

- 不重签/替换 `gfonyx.{mdt,b00..b08}`，不修改厂商 ECDSA P-256 证书链；
- 不把 `QTEE_UID_APPLOADER=3` / `QTEE_APPLOADER_OP_EMBED=2`（内嵌 `qwes`）当作外部签名 TA 加载；
- 不把 Android `0x10380` FD Object vtable 或 `0x000668a0` 超时常量未经核实直接写进 iOS 内核；
- 不实现/合成安全世界模板加密字节，不以 HAL 侧 `gf_algo_auth_image_t` 冒充模板结构。
