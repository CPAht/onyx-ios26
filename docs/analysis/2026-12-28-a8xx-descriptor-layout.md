# A8XX 纹理与采样描述符布局：Adreno 825 与 A7XX 的差异

- 日期：2026-12-28
- 适用：`diag15` 之后（`diag14` 及更早仍是 A7XX 布局）
- 参考源码：Mesa 26.2.5 `src/freedreno/fdl/fd6_view.cc`、`src/freedreno/vulkan/tu_sampler.cc`、`tu_descriptor_set.cc`、`tu_cmd_buffer.cc`、`tu_clear_blit.cc`

## 1. 为什么必须重排

`NativeMetal` 的 PM4 打包层（`cpp/pm4-a740/`）最初只实现 A740 时代的描述符布局。Adreno 825 的 chip_id 是 `0x44030000`，属于 A8XX 代际，纹理描述符与采样器描述符的字段位置变了：

- 两个 32-bit word 的语义被重排（格式/swizzle 与宽高位置互换）；
- 纹理基址从原来的低位 word 移到 `TEX_MEMOBJ_4/5`，并且与 `FLAG_LO/HI` **共用同一个 dword**；
- 采样器的 `MIPMAPING_DIS` 从别的位挪到 dword0 的 bit1；
- 新增 `UV_OFFSET_H/V` 字段。

继续按 A7XX 写，现象不是编译错误，而是 **SMMU fault**：内核把描述符里的「格式字」当成基址，GPU 去访问一个不存在的地址。`diag15` 的日志就是这种形态：

```
gfx bindless 1 slot 1 0x17f770040: 4c006880 00400080 20010000 00000010 7ff7a800 00020001 ...
SMMU FAR 0x80:0x4c006880
```

`0x4c006880` 明显是格式/swizzle 组合（不是地址），却被当成基址；真正的基址 `0x7ff7a800` 落在 w4/w5——这就是 A8XX 的 `BASE_LO/HI` 位置。

## 2. A8XX 关键字段

| 字段 | 位置 | 注意 |
|---|---|---|
| `A8XX_TEX_SAMP_0_MIPMAPING_DIS` | dword0 **bit1** | 位置与 A7XX 不同，改错会导致 mip 链被强制展开 |
| `A8XX_TEX_MEMOBJ_4_BASE_U_LO` | dword4 `[31:6]` | 与 `FLAG_LO` 共用；写基址前先保留 flag 位 |
| `A8XX_TEX_MEMOBJ_5_BASE_U_HI` | dword5 `[16:0]` | 与 `FLAG_HI` 共用 |
| `A8XX_TEX_MEMOBJ_7_UV_OFFSET_H/V` | dword7 | 新增；A7XX 无此字段 |
| 宽高 | dword1（`W` 低 16 / `H` 高 16） | A740 布局里宽高在别的 word |

## 3. 改动清单

| 文件 | 改动 |
|---|---|
| `cpp/pm4-a740/include/pm4_a740/descriptors_a740.h` | 按 A8XX 重新声明结构体与位域，保留 A7XX 结构供旧路径使用 |
| `cpp/pm4-a740/src/descriptors_a740.cpp` | 重写纹理/采样描述符打包：基址写入 `MEMOBJ_4/5` 并保留 flag 位；`MIPMAPING_DIS` 写 dword0 bit1；补 `UV_OFFSET` |
| `cpp/pm4-a740/src/emitter.cpp` | GMEM / 描述符写入顺序跟随新布局 |
| `cpp/pm4-a740/src/gmem_a740.cpp` | A8XX GMEM 配置 |
| `cpp/pm4-a740/third_party/mesa-registers/generated/a8xx_descriptors.xml.h`、`a8xx_enums.xml.h` | 由 Mesa 26.2.5 生成的寄存器头 |
| `objc/NativeAdrenoMetalV2/NativeAdrenoMetalV2.mm` | 把 `chip_id = 0x44030000` 传进 air 编译与描述符选择分支 |
| `cpp/pm4-a740/src/sysmem_3d.cpp` | LRZ base 写入修正，见 [LRZ 专题](2026-12-28-lrz-base.md) |

## 4. 结果

`diag16` 真机：

- 无运行时 SMMU fault；
- 无 `wait_timeout`；
- pid 35 / 27 / 228 的全部 fence `wrc=0`，SpringBoard 真实 draw 连续多帧成功。

这一步之后暴露出的是纯软件层的纹理分配问题（16 KB 页），不再是硬件地址问题。

## 5. 仍未覆盖的部分

- `A6XX_UBO` 布局在 A8XX 上保持不变，已由 Mesa `tu_descriptor_set.cc` 确认；
- SSBO 是否完全兼容 `air_to_nir` 的 NIR lowering 与 `ldib` 语义，尚未被真机覆盖到所有 buffer 访问形态；
- `compiler-shim` 里仍有硬编码 A740 的旧分支；`air_to_nir_cabi.cpp` 已有 A825 / gen8 分支，ObjC 侧也传了 `0x44030000`，但需要一次干净的 shader 语料回归来确认没有漏网分支。