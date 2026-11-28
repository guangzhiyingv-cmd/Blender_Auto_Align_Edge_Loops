# Auto Align Edge Loops

一个 Blender 插件，用于在编辑模式下自动对齐两条循环边（Edge Loop），并附带衰减移动、权重平滑、法线平滑和后续处理功能。

最初为了解决角色模型"换头"时脖子循环边需要手动桥接和雕刻的问题。

## 演示视频

[![B站演示视频](https://i0.hdslb.com/bfs/archive/6807457797ee69fbb93d08f3268e529eacfc8769.jpg@672w_378h_1c.avif)](https://www.bilibili.com/video/BV1pQMJ6UEy1)

---

## 功能概览

### Reduce Loop A（独立功能）
选中两条循环边后，将顶点数较多的那条（A）中多余顶点溶解掉，使其顶点数与较少的（B）一致，并自动重连边和面。

缩减会检查所有 UV 图层，优先保留跨 UV 岛的切口、固定的 UV 点和标记接缝的端点、分叉点。若这些点多于 B 的顶点数，或试算发现保留顶点的面角 UV 坐标、固定状态会改变，插件会取消操作并说明原因。缩减改变了面形，接缝附近的贴图拉伸仍需结合模型检查。

### Align Edge Loops（主流程）
将循环边 A 吸附到循环边 B 上，四个可选步骤依次执行：

| 步骤 | 说明 |
|------|------|
| **Position Falloff** | 从 A 沿网格向外扩散，固定 B 环，按距离衰减移动附近顶点，形成平滑的位置过渡 |
| **Weight Smoothing** | 按 Seam Blend 混合 A↔B 未锁定组的权重 → 无映射顶点沿循环边插值 → BFS 向外扩散 |
| **Normal Smoothing** | 同上逻辑处理法线，写入 Custom Split Normals |
| **Post-Process** | 焊接已配对的 A→B 顶点，三角化并平滑接缝附近的面 |

每步都可独立开启/关闭，参数可调。

---

## 安装

1. 将 `auto_align_edge_loops` 文件夹复制到 Blender 的 addons 目录：

   ```
   %APPDATA%\Blender Foundation\Blender\4.x\scripts\addons\
   ```

   或在 Blender 的插件首选项中选择 **Install from Disk…**（旧版为 **Install…**），打开插件 ZIP。

2. 打开 Blender → **Edit → Preferences → Add-ons**。
3. 搜索 **"Auto Align Edge Loops"**，勾选启用。

---

## 使用方法

### 前置条件
- 在 **Edit Mode** 下。
- 选中一个网格物体上的**两条循环边**，也可选择两条无分支的开放边链。点数不等时固定较短的一侧。点数相等时，最后激活的顶点或边指定固定侧；Reduce 成功后会自动指定原 B 环。

### Reduce Loop A（缩减顶点数）
1. 按 `N` 打开侧栏，切到 **Edge Loop** 标签页。
2. 点 **Reduce Loop A** 按钮。
3. 两条循环边的顶点数变为一致。

### Align Edge Loops（对齐吸附）
1. 在同一个面板中配置参数。
2. 点 **Align Edge Loops** 按钮，支持 `Ctrl+Z` 撤销。
3. 如果需要整圈焊接，先用 **Reduce Loop A** 使点数相等，再启用 **Post-Process**。点数不等时只有配对点会焊接，插值点仍属于 A。

---

## 面板参数

| 参数 | 说明 |
|------|------|
| **Position Falloff** | |
| Falloff Type | 衰减曲线：Smooth / Linear / Sphere / Root / Sharp |
| Radius Factor | 衰减半径倍数（无上限，基于平均边长计算） |
| Apply Falloff | 启用位置衰减 |
| **Weight Smoothing** | |
| Smooth Weights | 启用权重平滑 |
| Seam Blend | 接缝混合强度，1 表示配对点的可编辑权重取平均；锁定组保留各自权重 |
| Outer Weight Falloff | 第一圈的权重混合强度，向外逐圈递减 |
| Weight Rings | BFS 扩散圈数 |
| **Normal Smoothing** | |
| Smooth Normals | 启用法线平滑 |
| Outer Normal Falloff | 第一圈的法线混合强度，向外逐圈递减 |
| Normal Rings | BFS 扩散圈数 |
| **Post-Process** | |
| Post-Process | 启用后续处理 |

---

## 算法说明

### 映射（B → A）
沿两条边环的弧长顺序分配不同的锚点，比较正反两个方向的配对误差。开放边链两端强制配对。

### 位移计算
- **有映射的 A 顶点**：直接 snap 到对应 B 顶点的位置。
- **无映射的 A 顶点**：沿循环边在两侧有映射顶点之间按源边弧长插值。

### 衰减扩散
从 A 按网格边上的最短路径确定影响范围，遇到 B 停止。用 KD-tree 查询半径内的源点，按欧氏距离衰减位移。

### 权重 / 法线平滑
1. 混合 A↔B 配对点的权重或法线。锁定的顶点组跳过权重混合。
2. 无映射顶点沿循环边插值。
3. BFS 向外扩散，每个顶点只处理一次，系数 = base / (ring + 1)。

---

## 依赖

- Blender 4.4 或更高版本
- 无第三方 Python 库依赖

---

## 项目结构

```
auto_align_edge_loops/
├── __init__.py     # 插件入口，bl_info 注册
├── core.py         # 核心算法
└── ui.py           # 面板、算子、属性组
```

---

## 致谢

此项目绝大部分代码由 DeepSeek 完成，本人提供算法思路。

---

## License

MIT
