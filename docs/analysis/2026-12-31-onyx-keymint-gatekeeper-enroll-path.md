# onyx KeyMint Gatekeeper enroll 路径反汇编与 SFS 错误码嫌疑（2026-12-31）

适用：`onyx`（Redmi Turbo 4 Pro / POCO F7，SM8735），针对 `keymaster_a.img`（QTI KeyMint 3 TA，ELF64 aarch64，无 section headers、PIE）与本地 XNU `onyx_qtee_fs.inc` 的静态复核。用于解释 v17 真机 `g=-30` 的来源，并指导 v18 HUD 诊断。**下列反汇编地址均为 vaddr；尚未用 v18 真机结果实证的推断已注明。**

## 1. 结论摘要

- KeyMint 命令表已校正：表基址 `0x65578`，每项 16 字节，布局 `{u32 cmd, u32 flags, u64 handler}`。v16 曾按 `{u64 handler, u32 cmd, u32 flags}` 误读导致命令号整体错位一位。
- v17 真机 `[ui2] k=-30/1016/3 g=-30` 说明已经进入 `0x21001` 对应的 enroll handler `0x5758`；`-30` 是 handler 返回值，不是 CBOR 响应里的 application status。
- `0x5758` 中最可能产生 `-30` 的路径是 `0x5b28` 调 `0x19890 gk_get_user_data_uid(uid)` 返回 NULL，随后 `0x5b98` 直接置 `w20=-30` 返回；`0x19890` 又先调 `0x19044 gk_storage_init`，其任何非 0 返回都会使 `0x19890` 返回 NULL。
- `0x19044` 内有三个主要失败点：`0x20d1c gk_is_sfs_file_present`（`gk_sfs_file` 打开/创建与 `qsee_sfs_error(0) == 4` 判定）、`qsee_get_uptime` 返回 0 直接 `-30`、`getDerivedKey(3)` 经 `qsee_kdf` 失败。
- 当前 XNU FS listener 对不存在的 `gk_sfs_file` 返回 POSIX `ENOENT=2`；TA 多处把 `qsee_sfs_error(0) == 4` 当作“文件不存在”的特殊值。若平台传输层原样返回 2，TA 不会进入创建分支，而会走 `seek` 失败返回 `-1000`，最终由外层统一表现为 `-30`。**这是第一嫌疑，v18 正在实证。**

## 2. 命令表校正（`keymaster_a.img`）

- 命令表基址：`0x65578`（函数 `0x2ed88` 中 `adrp 0x65000 + 0x578`）。
- 项布局：16 字节 `{u32 cmd, u32 flags, u64 handler}`。
- 关键映射（v17 已按此修正 `drivers/board/onyx_fp_gk.inc`）：

| 命令号 | handler | 语义 |
| --- | --- | --- |
| `0x21001` | `0x5758` | `enroll`（日志 `enroll` / `gk_encrypt_user_credentials`） |
| `0x21002` | `0x620c` | `verify`（日志 `verify` / `verify_password`） |
| `0x21003` | `0x6588` | `delete_user`（调 `0x29c54` 解析 uid，再调 `0x18e8c`） |
| `0x21004` | `0x6640` | `delete_all`（无参数，调 `0x1969c`） |
| `0x205` | `0x1d300` | 旧命令，保留确认 |
| `0x204` | `0x1cd4c` | 旧命令，保留确认 |
| `0x220e` / `0x220f` | `0x7504` / `0x7678` | KeyMint 3 HMAC sharing（v13 已验证可用） |
| `0x216` / `0x20d` | `0x2eda8` / `0x2ed98` | stub，返回 `-10008` |

## 3. PLT / 动态表校准

ELF 各 `PT_LOAD` 的 `file_offset = vaddr + 0x1000`（文本 file `0x1000` → va 0；`LOAD[6]` file `0x69000` → va `0x68000`）。动态表：

- `DT_STRTAB` vaddr `0x6b1f0` → file `0x6c1f0`
- `DT_SYMTAB` vaddr `0x6a710` → file `0x6b710`
- `DT_RELA` vaddr `0x69b40`，size `0x828`
- `DT_JMPREL` vaddr `0x68130`，size `0x1a10`
- PLT 桩地址 `0x20 + 0x10*k` 对应 GOT 槽 `0x65018 + 8*k`

已核对的关键 PLT 符号：

| PLT 地址 | 符号 | 用途 |
| --- | --- | --- |
| `0x30` | `qsee_get_uptime` | 取 uptime |
| `0x230` | `qsee_kdf` | 派生密钥 |
| `0x240` | `qsee_sfs_open` | 打开 SFS 文件 |
| `0x250` | `qsee_sfs_close` | 关闭 SFS 文件 |
| `0x260` | `qsee_sfs_error` | 取 SFS 错误 |
| `0x270` | `qsee_open` | 打开 QSEE 文件 |
| `0x280` | `qsee_sfs_getSize` | 取文件大小 |
| `0x290` | `qsee_sfs_read` | 读文件 |
| `0x2a0` | `qsee_sfs_write` | 写文件 |
| `0x2b0` | `qsee_sfs_rm` | 删除文件 |
| `0x3c0` | `qsee_stor_read_sectors` | RPMB 读 |
| `0x3d0` | `qsee_stor_write_sectors` | RPMB 写 |
| `0x3e0` | `qsee_sfs_seek` | 文件 seek |
| `0x3f0` | `qsee_get_secure_state` | 安全状态 |

## 4. `0x5758` fresh enroll 路径

按执行顺序：

1. `0x58ec` 调 `0x16090` 取 8 B 随机数，失败返回 `-49`。
2. `0x5900` 调 `0x480ec gk_generate_user_key`；内部 `qsee_open_singleton(301, ... op 0x1001)`，失败返回 `-49` / `-38`，不会给出 `-30`。
3. `0x5970` 调 `0x48740 gk_update_km_auth_list`；开头 `0x48778 bl 0x1cb84`（`qsee_get_uptime`）但不检查返回值；其返回经 `0x19b84 → 0x1cfbc`，只会是 `0` / `-17` / `-18` / `-26` / `-41`，不会给 `-30`。
4. `0x5aec` 附近调 `0x19dd8` 做软件 SHA 哈希（`qsee_SW_Hash_Init/Update/Final/Deinit`），错误会透传但通常为 0。
5. `0x5b28` 调 `0x19890 gk_get_user_data_uid(uid)`；返回 NULL 时 `0x5b98` 置 `w20=#-30` 并返回，这是 `-30` 最可能的直接来源。
6. `0x19890` 内部先调 `0x19044 gk_storage_init`；其任何非 0 返回都会让 `0x19890` 记日志并返回 NULL，最终被 handler 统一表现为 `-30`。

## 5. `0x19044 gk_storage_init`

- 分配 `0x3000` 缓冲（失败 `-41`），调用 `0x20d1c(buffer, 0x3000)`（日志字符串显示函数名 `gk_is_sfs_file_present`）。
- `0x19148` 调 `0x1cb84 qsee_get_uptime`；若返回 0，`0x19198` 置 `w20=-30` 返回。
- 随后 `0x86f8(3, sp+0x40, 0x20)` 即 `getDerivedKey` type 3（字符串 `GK HMAC HW Crypto Derived key` / `GK HMAC HW Crypto key derived from SHK`）。
  - case 3：`0x87b0` → 公共 `0x88d0` 构建 KDF 上下文 → `0x1a438` → `qsee_kdf`（PLT `0x230`）；失败返回非 0（可能恰好 `-30`）。
  - case 4（`0x2118` handler 会用）：不走 KDF，读全局字节 `0x66518` bit0，未就绪直接 `-10020`；`0x8578` 会拷贝最多 `0x40` 字节到 `0x664b8` 并置 `0x66518=1`（更像预共享密钥设置）。
- 之后还有多个校验/比较分支，非 0 时同样让外层返回 `-30`。

## 6. `0x20d1c gk_is_sfs_file_present`

- 若全局字节 `0x66610 == 0`：`qsee_sfs_open("gk_sfs_file", 2)`（PLT `0x240`）。
- `qsee_sfs_open` 返回值按 fd 处理：`w0==0` 视为打开失败，进入 `0x20ec4` 日志 `qsee_sfs_open failed in %s`（x2=`gk_is_sfs_file_present`），再调 `qsee_sfs_error(0)`（PLT `0x260`）。
- 若 `qsee_sfs_error(0) == 4`：判定文件不存在，走创建分支：`qsee_sfs_open("gk_sfs_file", 0x42)`（`O_CREAT|O_RDWR`），成功后写 `GK22` magic（`0x3232474b` little-endian）及版本/头字段，`qsee_sfs_write` 并校验；创建失败返回 `-49` / `-101` 等。
- 若 `qsee_sfs_error(0) != 4`：日志 `%s: qsee_sfs_open_failed for %s with ret: %d`，然后 `w20=0` 继续 `qsee_sfs_seek(fd=0, 0, 0)`；seek 失败返回 **`-1000`（`-0x3e8`）**，同样导致 `0x19890` NULL、handler `-30`。
- 若 `qsee_sfs_open` 返回非 0 fd：日志 `gk_sfs_file file already present`，`qsee_sfs_seek(fd, 0, 0)`、`qsee_sfs_getSize`、`qsee_sfs_read` 读入 `0x3000`；检查 `GK22` magic 与 `+8` 字段非零；不满足时构造新头并 `qsee_stor_write_sectors`（PLT `0x3d0`）。后续还有 RPMB 相关日志 `start_sector=%d, magic=%d, version=%d` 等。
- 若全局 `0x66610 != 0`：直接 `qsee_stor_read_sectors(&0x66638, 0, size>>9, buf)`（PLT `0x3c0`）从 RPMB 读 `0x3000`；失败日志带 `rpmb ret=%d`。`0x212c8` 会在 `0x2122c` 检查 `qsee_get_secure_state` 的 `(state & 0x67)==0x40` 后置 `0x66610=1`。
- **一致性旁证**：TA 多处（`0x1a64c`、`0x40c20`、`0x20ee0`）都调用 `qsee_sfs_error(0)` 并比较 `==4` 作为“文件不存在”的特殊值。

## 7. 当前 XNU FS listener 行为与嫌疑

`drivers/board/onyx_qtee_fs.inc` 的 `qtee_listener_dispatch_fs`：

- cmd `514 open` / `515 openat` / `518 creat`：`qtee_vfs_norm_path()` 把无前导斜杠的 `gk_sfs_file` 映射为 `/persist/gk_sfs_file`；仅当 `flags & QTEE_LINUX_O_CREAT (0x40)` 时创建文件。文件不存在且无 `O_CREAT` 时设 `qtee_fs_last_errno = ENOENT`（POSIX 2）并返回 `-1`。
- cmd `540 get_errno`：直接返回 `qtee_fs_last_errno`。
- 打开成功 fd 从 1 开始，失败 `-1`；与 `qsee_sfs_open` 侧“0 失败、非 0 fd”语义吻合。

**待实证点**：`qsee_sfs_error(0)` 在 QTEE 内部是否把 listener 的 errno 2 原样返回，还是翻译成 SFS 专用码 4。若原样返回 2，则 TA 走 `!=4` 分支，`seek(0)` 失败 → `-1000` → `0x19890` NULL → handler `-30`，与 v17 现象一致。v18 的 HUD 字段会记录 `gk_sfs_file` 是否 open、是否 `O_CREAT`、`get_errno` 实际返回值与 fs/rpmb 计数增量，可直接判定。

## 8. 证据边界

- 上述命令表、PLT 与关键分支来自本地 `keymaster_a.img` 反汇编（完整反汇编 `/tmp/km_full_onyx.txt` 为工作文件，不随仓库分发）。
- v17 真机结论：`[ui2] k=-30/1016/3 hm=0 g=-30` 与失败页 `errno=100`；仍未确定 `0x19044` 内具体哪一步失败。
- v18 只增加诊断，不改变逻辑；其真机结果尚未反馈。若 v18 表明没有走到任何 FS/RPMB listener，则应在 `qsee_get_uptime`、`getDerivedKey(3)` / `qsee_kdf` 或后续校验分支继续加返回值标记。
