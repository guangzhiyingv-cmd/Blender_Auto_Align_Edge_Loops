# Auto Align Edge Loops

一个 Blender 插件，用于在编辑模式下自动对齐两条循环边（Edge Loop），并附带衰减移动、权重平滑、法线平滑和后续处理功能。

最初为了解决角色模型"换头"时脖子循环边需要手动桥接和雕刻的问题。

## 演示视频

[![B站演示视频](https://i0.hdslb.com/bfs/archive/6807457797ee69fbb93d08f3268e529eacfc8769.jpg@672w_378h_1c.avif)](https://www.bilibili.com/video/BV1pQMJ6UEy1)

---

## 功能概览

### Reduce Loop A（独立功能）
选中两条循环边后，将顶点数较多的那条（A）中多余顶点溶解掉，使其顶点数与较少的（B）一致，并自动重连边和面。

> ⚠️ 当前版本溶解顶点后 UV 可能会出现错误，需要手动修复。

### Align Edge Loops（主流程）
将循环边 A 吸附到循环边 B 上，四个可选步骤依次执行：

| 步骤 | 说明 |
|------|------|
| **Position Falloff** | BFS 向外扩散，按距离衰减移动 A 附近的顶点，形成平滑的位置过渡 |
| **Weight Smoothing** | A↔B 映射顶点权重取平均 → 无映射顶点沿循环边插值 → BFS 向外扩散 |
| **Normal Smoothing** | 同上逻辑处理法线，写入 Custom Split Normals |
| **Post-Process** | 三角化 → Smooth Vectors |

每步都可独立开启/关闭，参数可调。

---

## 安装

1. 将 `auto_align_edge_loops` 文件夹复制到 Blender 的 addons 目录：

   ```
   %APPDATA%\Blender Foundation\Blender\4.x\scripts\addons\
   ```

   或直接通过 Blender 的**压缩包安装**（Edit → Preferences → Add-ons → Install…）。

2. 打开 Blender → **Edit → Preferences → Add-ons**。
3. 搜索 **"Auto Align Edge Loops"**，勾选启用。

---

## 使用方法

### 前置条件
- 在 **Edit Mode** 下。
- 选中一个网格物体上的**两条循环边**（顶点数不同的两条边，可通过 Alt+单击 或手动选择）。

### Reduce Loop A（缩减顶点数）
1. 按 `N` 打开侧栏，切到 **Edge Loop** 标签页。
2. 点 **Reduce Loop A** 按钮。
3. 两条循环边的顶点数变为一致。

### Align Edge Loops（对齐吸附）
1. 在同一个面板中配置参数。
2. 点 **Align Edge Loops** 按钮，支持 `Ctrl+Z` 撤销。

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
| Weight Falloff | 接缝处 Blend 系数（0~1），向外逐圈递减 |
| Weight Rings | BFS 扩散圈数 |
| **Normal Smoothing** | |
| Smooth Normals | 启用法线平滑 |
| Normal Falloff | 接缝处 Blend 系数 |
| Normal Rings | BFS 扩散圈数 |
| **Post-Process** | |
| Post-Process | 启用后续处理 |

---

## 算法说明

### 映射（B → A）
遍历循环边 B 的每个顶点，在 A 上找到最近的顶点建立一一映射。

### 位移计算
- **有映射的 A 顶点**：直接 snap 到对应 B 顶点的位置。
- **无映射的 A 顶点**：沿循环边在两侧有映射顶点之间均匀插值。

### 衰减扩散
从 A 顶点出发做 BFS flood-fill，对半径内的顶点按实际欧氏距离乘以衰减系数计算位移。

### 权重 / 法线平滑
1. A↔B 映射顶点取平均。
2. 无映射顶点沿循环边插值。
3. BFS 向外扩散，每个顶点只处理一次，系数 = base / (ring + 1)。

---

## 依赖

- Blender 4.4（实测可运行）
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
