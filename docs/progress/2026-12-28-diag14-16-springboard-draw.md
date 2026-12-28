# diag14～diag16：SpringBoard 首帧贯通（2026-12-28）

- 镜像：`diag14`、`diag15`、`diag16`
- 设备：onyx，RAM-only `fastboot boot`
- 结论：**GPU 命令流全部完成、fence 全部 `wrc=0`**；剩下的是纹理分配与 BootUI 退出

## 1. 三个镜像各自解决什么

| 镜像 | 改动 | 真机结果 | 暴露的下一层问题 |
|---|---|---|---|
| `diag14` | per-client IOVA slot 表、BootUI/触控/Metal bundle 接线 | SpringBoard 起来、图标可见；首个真实 draw fence=10 hang + SMMU fault | 描述符布局（A8XX） |
| `diag15` | LRZ base 寄存器修正（[专题](../analysis/2026-12-28-lrz-base.md)） | IB 生效；SMMU fault 从「固定地址」变为「无」 | 纹理描述符仍按 A7XX 写 |
| `diag16` | A8XX 描述符全量重排（[专题](../analysis/2026-12-28-a8xx-descriptor-layout.md)） | 无 SMMU fault、无 `wait_timeout`；全部 fence `wrc=0` | 纹理 BO_MAP 失败 + `DRAW-SKIP` 门 |

## 2. diag16 的关键证据

```
[...][NM-VN pid=27] fence #10 wrc=0 (120x120)
[...][NM-VN pid=35] fence #10 wrc=0 (1206x2622)
[...][NM-VN pid=228] fence #2 wrc=0 (88x90)
```

- pid 35 是 SpringBoard 的主渲染进程，`1206x2622` 正好是 1280×2772 去掉安全区后的可绘制区域；
- 无 `SMMU fault`，无 `wait_timeout`；
- 有 `DRAW-SKIP-IDX` 137 次：每个 command buffer 只执行第一条 draw（调试门）；
- 200 条 `newTextureWithDescriptor: -> nil`，全部 `method: 3, status -536870206`。

## 3. 为什么「fence 全过」但应用还是白屏

fence 只说明 GPU 把提交的 IB 执行完了，不说明渲染结果正确：

1. 纹理创建失败 → render pass 没有附件 → 画出来是空白（白色卡片）；
2. `DRAW-SKIP` 让每个 pass 只画一个 draw，即使纹理正常，画面也缺内容；
3. BootUI 还在等 SpringBoard 的「首个可用帧」，所以 `Sustaining the boot overlay: pid 27` 一直不消失。

这三件事在 `diag17` 里分别处理：纹理走 16 KB 页修复，`DRAW-SKIP` 直接删除，BootUI 留待观察是否自然退出。

## 4. 实拍

- 桌面：壁纸、Dock、文件夹与大量应用图标全部显示；
- 打开应用：白色卡片浮在模糊桌面上，状态栏 13:02 / 电量 77，随后卡死。

（截图保存在本地，不随仓库分发；判据以日志为准。）

## 5. 下一步

见 [diag17 记录](2026-12-28-diag17-16k-page-fix.md)：纹理 BO_MAP 修复已构建完成，等设备上机验收。