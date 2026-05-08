# dev-plan-002-pytoshop-rewrite.md — PSD 文本引擎直接修改方案

## 背景

Pillow 文本渲染效果差（抗锯齿、描边、字距不一致），改用 `pytoshop` 直接修改 PSD 内部文本引擎数据。

## 目标

- **可编辑文本图层（TypeLayer）**：pytoshop 直接修改 PSD 内部数据，文本保持可编辑性，字体/描边/效果 100% 保留
- **栅格化文本**：fallback 到百练 AI 图生图（P1）
- **碰撞检测**：仍然需要，译文变长后需调整字号/位置
- **导出**：pytoshop 保存新 PSD + psd-tools 导出 PNG 预览

## 技术方案

### pytoshop 能力
- 纯 Python PSD 读写
- 修改 TypeLayer 的 `engine_dict`：文本内容、字体名、字号、颜色
- 保存为新 PSD 文件
- **限制**：不支持所有 Photoshop 特性，但 TypeLayer 修改足够稳定

### 修改流程
```
1. pytoshop 读取 PSD 文件
2. 遍历图层，定位 TypeLayer
3. 修改 engine_dict['Text'] = 新译文
4. 如果译文变长，同步调整 engine_dict['StyleRun'] 字号
5. pytoshop 保存为新 PSD
6. psd-tools 打开新 PSD，导出 PNG 预览
```

### 碰撞检测适配
- 修改后重新用 psd-tools 解析，获取新文本 bbox
- 碰撞检测 → 循环：缩小字号 → 重新 pytoshop 修改 → 重新检测

## 文件变更

| 文件 | 变更 |
|------|------|
| `requirements.txt` | + pytoshop |
| `app/services/psd_writer.py` | 新增：pytoshop 文本修改服务 |
| `app/routers/replace.py` | 重写：pytoshop 修改 → 保存 PSD → 导出 PNG |
| `app/services/text_renderer.py` | 保留但降级为 fallback |
| `app/services/collision_solver.py` | 适配 pytoshop 修改后的尺寸检测 |

## 验收

- [ ] pytoshop 修改 TypeLayer 文本后，GIMP/Photoshop 打开文本可编辑
- [ ] 字体/描边/颜色/效果 100% 保留
- [ ] 译文变长时自动缩小字号，无碰撞
- [ ] 导出 PNG 预览与 PSD 内容一致

---
**状态**：规划中
**创建**：2026-05-08
