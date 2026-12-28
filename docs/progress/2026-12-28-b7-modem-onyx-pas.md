# B7 基带：onyx PAS + SMEM/GLINK/QMI 路径纠错与离线适配（2026-12-28）

> **纠错结论**：计划表与真机补采文档此前称「K90 `annibale_mhi.c` 路径不适用、须改走 PAS/QMI」，
> 但内核树中**根本不存在 `annibale_mhi.c`**。K90 `annibale_modem.c` 本来就是
> PAS remoteproc + SMEM GLINK IPCRTR + IPCC + SMP2P + QMI，与 onyx 真值同构；
> 差异集中在 MPSS/DTB/DSM 内存区物理地址。本次按 onyx DTS 真值做平台分支并编译验收，
> **默认不启用，未上机验证**。

## 1. 同构真值（行级证据）

| 项 | K90 `annibale_modem.c` | onyx `live-merged.dts` / 真机 | 结论 |
|---|---|---|---|
| SMEM | `0x81d00000` / `0x200000`（行 84–86） | `smem_region@81d00000` `0x81d00000/0x200000`（行 152–154） | ✅ 逐字节相同 |
| IPCC MPROC | `0x00406000` / `0x1000`（行 88–89） | `qcom,ipcc@406000`（行 7620）；`406000.qcom,ipcc/consumer:platform:soc:qcom,smp2p-modem` | ✅ 相同 |
| PAS | `remoteproc-mss@04080000` | `modem_pas: remoteproc-mss@04080000` `reg=<0x4080000 0x10000>`（行 3599–3602） | ✅ 相同 |
| GLINK/IPCRTR | partition 0↔1，IPCRTR | `glink-edge qcom,remote-pid=<1> transport="smem"`，`qcom,modem_qrtr qcom,glink-channels="IPCRTR"`（行 3620–3634） | ✅ 相同 |
| 固件名 | `modem.mdt` / `modem_dtb.mdt` | `/vendor/modem_firmware/image/modem.mdt`（9648 B，sha256 `6bf78c26...`）、`modem_dtb.mdt`（6396 B，sha256 `03b63648...`） | ✅ 相同 |
| 分区 | `modemfirmware` / `modem` | `modem_a/b`、`modemfirmware_a/b`、`modemst1/2` | ✅ 相同 |
| MHI | 无 | `/sys/class/mhi` 不存在 | ✅ 一致（双方都不走 MHI） |

## 2. 差异真值：MPSS 内存区

| 区 | K90 宏值 | onyx DTS 真值 |
|---|---|---|
| `mpss` 固件加载 | `0x8ba00000` / `0x0f600000` | `mpss_region@88100000`：`0x88100000` / `0x0cd00000`（行 221–223） |
| `q6_mpss_dtb` | `0x9b000000` / `0x00080000` | `q6_mpss_dtb_region@94e00000`：`0x94e00000` / `0x00080000`（行 227–229） |
| `dsm_partition_1` | `0x84a00000` / `0x04900000` | `dsm_partition_1_region@84a00000`：`0x84a00000` / `0x03700000`（行 214–216） |
| `dsm_partition_2` | `0x89300000` / `0x00a80000` | **onyx DTS 无此区**（不调用 TZ 分配） |

## 3. 本次代码改动

- `xnu/files/bsd/dev/annibale/annibale_modem.c`：
  - 新增 `ONYX_*` 内存区常量与运行时静态变量 `mpss_{dtb,fw,dsm1,dsm2}_mem_{phys,size}`，
    默认 K90 真值；`modem_select_truth()` 在 `annibale_platform_is_onyx()` 时切换为 onyx 真值。
  - `annibale_modem_init()` 门控扩展为同时允许 `annibale_platform_is_annibale() || annibale_platform_is_onyx()`。
  - 初始化日志打印当前平台真实 `dtb=` / `mpss=` 地址。
- `xnu/files/bsd/dev/annibale/annibale_modem_boot.inc`：
  - 6 处 `MPSS_*_MEM_*` 宏替换为运行时变量；`mpss_dsm2_mem_size == 0` 时跳过 DSM2 的
    `annibale_tz_assign_mem()`，避免向 onyx 不存在的区发起 TZ 调用。

## 4. 发布边界（未闭环项）

- `MPSS_DTB_PAS_ID = 38` / `MPSS_FW_PAS_ID = 4`、`MPSS_VMID_MSA = 15` 保持 K90 值：
  onyx (SM8735) 的 PAS ID 未在 DTS 给出，须由 iOS 下 `modem=1` 调查模式与
  `HYP_PAS_IS_SUPPORTED` 日志实证，不猜改。
- `annibale_ipa.c` / IPA 时钟与 `annibale_adsp.c` 的 onyx 适配尚未验收，MPSS 完整启动依赖其就绪。
- boot-arg `modem` 默认未设 → `modem_boot_arg == 0` → 只注册设备节点与 sysctl，不触碰硬件；
  `modem=1` 为只读调查模式（打印 SMEM/分区/固件存在性），`modem>=3` 才执行 PAS 认证。

## 5. 离线编译验收

`./xnu26/build-macos.sh` `rc=0`，`annibale_modem.c` 与 `annibale_modem_boot.inc` 0 error；
新增代码无 warning（日志中 `-Wshorten-64-to-32` / `-Wcast-align` / `-Wmissing-prototypes`
均为 K90 原有 `annibale_modem_dev.inc` 与函数声明风格警告）。
镜像 sha256 `c8f03fa074713b69110aa6ed4294bc240d5fe6934abed7eb5b23561f287744b4`。
