# dev-plan-001-psd_translate.md — PSD 工程化翻译工具规划

## 背景与目标

为游戏 UI 图标/素材的 PSD 源文件提供自动化翻译服务。用户上传 PSD 工程文件 + 翻译文本对照表（Excel/CSV），系统自动识别文本、替换译文、保持原样式（字体、描边、颜色），并处理图层对齐防止相邻图标文本重叠。

**核心目标**：
1. 解析 PSD 图层结构，识别所有含文本的图层
2. 通过对照表批量替换文本内容
3. 保持翻译前后字体、描边、颜色等样式不变
4. 自动检测文本长度变化，调整位置避免图层间重叠
5. 输出：逐图层 PNG 素材（透明背景），或尽力保存 PSD

**场景**：游戏 UI 图标上的短文本（如 "Start" → "开始"），文本与图标可能同层（栅格化）或分属不同图层。

## 功能范围

### P0（必须完成）

1. **PSD 文件上传与图层解析**
   - 支持 `.psd` / `.psb`
   - `psd-tools` 解析图层树、图层属性、文本图层引擎数据
   - 区分：可编辑文本图层（Type Layer）vs 栅格化文本（像素）

2. **翻译对照表导入**
   - Excel (.xlsx) / CSV 导入
   - 必需列：原文（key）、译文（value）
   - 自动匹配 PSD 中的文本 → 回填译文

3. **文本识别与提取**
   - 文本图层：直接从 PSD 引擎数据提取文本、字体、字号、颜色、描边、位置
   - 栅格化文本：OCR 识别（百练多模态 / 本地 PaddleOCR / Qianfan-OCR）定位文本区域
   - 输出统一结构：图层ID、文本内容、位置(x,y,w,h)、样式(font,size,color,stroke,effects)

4. **智能文本替换**
   - **可编辑文本图层**：用 `psd-tools` / `pytoshop` 尝试修改文本引擎数据并保存
   - **栅格化文本**：
     a. OCR 定位文本像素区域
     b. 图像修复（inpainting）清除原文（百练 qwen-image-edit-plus）
     c. Pillow 按原样式渲染新文本（字体、字号、颜色、描边）
     d. 合成回原图层位置

5. **图层对齐与防重叠**
   - 译文替换后检测文本边界框变化
   - 若文本变长超出原区域，自动缩小字号（保持最小可读尺寸）
   - 检测相邻图层边界框碰撞
   - 必要时向空区域微移（x/y 偏移），优先保持垂直居中

6. **批量导出**
   - 逐图层导出 PNG（透明背景），文件名：`{图层名}_translated.png`
   - 全画布合并导出 PNG/JPG
   - 尽力保存 PSD（文本图层保留可编辑性，栅格化文本变为图片层）

### P1（后续迭代）

7. **字体智能匹配与回退**
   - 原字体缺失时，从本地字体库匹配最接近字体
   - 记录字体映射关系，批量替换

8. **术语库与翻译记忆**
   - 项目级常用词表自动预填充
   - 已翻译过的文本自动匹配

9. **预览与人工校对**
   - 前端 Canvas 预览翻译前后对比
   - 支持单图层手动调整位置/字号/换行
   - 实时碰撞检测红线提示

10. **PSD 完整保存**
    - 若 `psd-tools` 写入能力不足以保存复杂 PSD， fallback 到 COM 方案

## 技术方案

### 核心决策：优先非 COM 方案

| 方案 | 适用场景 | 能力 | 限制 |
|------|----------|------|------|
| **psd-tools 直接修改** | 文本图层 | 可编辑文本替换，样式保留 | 写入支持有限，复杂图层可能损坏 |
| **Pillow 栅格化渲染** | 栅格化文本 / psd-tools 写入失败 | 完全控制渲染，可还原描边/颜色 | 丢失文本图层可编辑性 |
| **百练 inpainting** | 栅格化文本清除 | AI 修复背景 | 有 API 成本，需透明 PNG 处理 |
| **COM (Photoshop)** | 上述方案均失败 | 100% 还原 | 需要 Windows + Photoshop，部署重 |

**执行顺序**：
1. 优先尝试 `psd-tools` 修改文本图层
2. 失败或栅格化时 → Pillow 渲染 + inpainting 清除
3. 仍失败 → 标记为"需人工/COM 处理"

### 后端
- **框架**：FastAPI
- **PSD 解析**：`psd-tools==1.10`（读取）、`pytoshop`（备选写入）
- **OCR**：`paddleocr`（本地，免费）或百练多模态（云端）
- **图像处理**：Pillow + NumPy + OpenCV（碰撞检测、边界框计算）
- **AI 修复**：阿里百练 `qwen-image-edit-plus`（清除原文）
- **文本渲染**：Pillow（字体、描边、阴影还原）
- **数据**：SQLite（项目/对照表/翻译记录）
- **文件**：`uploads/{project_id}/`

### 前端
- **框架**：Vue 3 + Vite + TypeScript + Element Plus
- **预览**：Canvas 2D 渲染图层（带选中高亮、碰撞红框）
- **工作流**：上传 PSD → 上传对照表 → 自动匹配 → 预览校对 → 批量导出

### 项目结构
```
psd_translate/
├── docs/
│   └── dev-plan-001-psd_translate.md
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── routers/
│   │   │   ├── upload.py          # PSD / 对照表上传
│   │   │   ├── psd.py             # PSD 解析 + 文本提取
│   │   │   ├── translate.py       # 对照表管理 + 匹配
│   │   │   ├── replace.py         # 文本替换核心（psd-tools / Pillow）
│   │   │   ├── align.py           # 图层对齐 + 碰撞检测
│   │   │   └── export.py          # PNG / PSD 导出
│   │   ├── services/
│   │   │   ├── psd_parser.py      # psd-tools 封装，提取图层+文本+样式
│   │   │   ├── ocr_service.py     # OCR 识别栅格化文本
│   │   │   ├── text_renderer.py   # Pillow 文本渲染（字体/描边/颜色）
│   │   │   ├── inpaint_service.py # 百练 API 图像修复
│   │   │   ├── collision_solver.py# 碰撞检测 + 自动对齐
│   │   │   └── export_service.py  # 图层合成 + 批量导出
│   │   └── models.py
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── views/
│   │   │   └── EditorView.vue     # 主工作台
│   │   ├── components/
│   │   │   ├── PsdUploader.vue    # PSD 上传
│   │   │   ├── SheetUploader.vue  # 对照表上传
│   │   │   ├── LayerPreview.vue   # 图层 Canvas 预览
│   │   │   ├── TranslateList.vue    # 翻译列表 + 编辑
│   │   │   └── CollisionOverlay.vue# 碰撞红框叠加
│   │   └── api/
│   └── package.json
├── tests/
└── README.md
```

## 文件变更清单

| 阶段 | 文件 | 说明 |
|------|------|------|
| 1 | `docs/dev-plan-001-psd_translate.md` | 本规划文档 |
| 2 | `backend/app/services/psd_parser.py` | PSD 解析核心：图层树 + 文本提取 + 样式识别 |
| 3 | `backend/app/services/ocr_service.py` | OCR 服务：栅格化文本识别 |
| 4 | `backend/app/services/text_renderer.py` | Pillow 文本渲染：字体/描边/颜色还原 |
| 5 | `backend/app/services/collision_solver.py` | 碰撞检测 + 自动对齐 |
| 6 | `backend/app/routers/psd.py` | PSD 解析 API |
| 7 | `backend/app/routers/translate.py` | 对照表导入 + 匹配 API |
| 8 | `backend/app/routers/replace.py` | 文本替换 API |
| 9 | `backend/app/routers/align.py` | 对齐 + 碰撞调整 API |
| 10 | `backend/app/routers/export.py` | 导出 API |
| 11 | `frontend/src/views/EditorView.vue` | 主工作台 |
| 12 | `frontend/src/components/PsdUploader.vue` | PSD 上传 |
| 13 | `frontend/src/components/SheetUploader.vue` | 对照表上传 |
| 14 | `frontend/src/components/LayerPreview.vue` | 图层预览 |
| 15 | `frontend/src/components/TranslateList.vue` | 翻译列表 |

## 验收标准

### 功能验收
- [ ] 正确解析含 20+ 图层的 PSD，识别所有文本（文本图层 + 栅格化）准确率 ≥ 90%
- [ ] Excel/CSV 对照表导入后自动匹配 ≥ 95% 文本
- [ ] 可编辑文本图层替换后样式（字体、字号、颜色、描边）100% 保留
- [ ] 栅格化文本替换后视觉差异 ≤ 10%（人工可接受）
- [ ] 文本变长后自动调整，相邻图层无重叠
- [ ] 逐图层 PNG 导出透明背景，尺寸正确

### 性能验收
- [ ] 10MB PSD 解析时间 ≤ 5s
- [ ] 单图层栅格化替换（含 inpainting）≤ 20s
- [ ] 20 图层批量导出 ≤ 60s

### 稳定验收
- [ ] psd-tools 写入失败时自动降级到 Pillow 栅格化，不崩溃
- [ ] 字体缺失时使用系统默认字体并提示，不崩溃

## 风险与注意

1. **psd-tools 写入能力有限**：复杂 PSD（智能对象、调整图层、蒙版）写入后可能损坏。
   - **应对**：写入前备份原文件；写入失败时自动降级为"导出 PNG 序列"模式。

2. **栅格化文本 OCR 准确率**：UI 图标上的文字可能有艺术变形、描边、渐变，OCR 可能识别不准。
   - **应对**：前端提供人工校对界面，OCR 结果作为预填充，用户可修正。

3. **字体缺失**：用户 PSD 使用的设计师字体本地不存在。
   - **应对**：提取字体名，渲染时尝试匹配；缺失时 fallback 到系统黑体，前端标注。

4. **描边/阴影效果还原**：Pillow 的描边效果与 Photoshop 文本引擎有差异。
   - **应对**：简化描边为单色描边（最常用），复杂效果（渐变描边、外发光）尽力还原，无法还原时降级为纯色近似。

5. **中文文本长度变化**：中文通常比英文短（如 "Settings" → "设置"），但也可能更长（如 "HP" → "生命值"）。
   - **应对**：自动缩小字号至最小阈值（如 10px），仍超限时换行或截断提示。

## 开发顺序

### 阶段 1：基础骨架 ✅ 已完成
- 前后端工程初始化，上传接口，构建通过

### 阶段 2：PSD 解析 + 文本提取（当前）
1. `psd_parser.py`：用 `psd-tools` 遍历图层树
2. 提取可编辑文本图层：文本内容、字体、字号、颜色、描边、位置 bbox
3. 对无文本引擎数据的图层：标记为"需 OCR"
4. `psd.py` API：`POST /parse` 返回图层列表 + 文本候选

### 阶段 3：OCR 栅格化文本识别
5. `ocr_service.py`：集成 PaddleOCR（本地）或百练多模态
6. 对标记图层进行 OCR，返回文本 + 位置 bbox
7. 合并结果：完整文本图层清单

### 阶段 4：对照表管理 + 匹配
8. `translate.py`：Excel/CSV 导入，原文→译文映射
9. 自动匹配：文本候选 vs 对照表，填充译文
10. 前端：翻译列表展示，支持人工修正

### 阶段 5：文本替换
11. **可编辑文本图层**：尝试 `psd-tools` / `pytoshop` 修改文本引擎数据
12. **栅格化文本**：
    a. `inpaint_service.py`：百练 API 修复清除原文区域
    b. `text_renderer.py`：Pillow 按原样式渲染译文
    c. 合成回原图层

### 阶段 6：图层对齐 + 碰撞检测
13. `collision_solver.py`：计算所有文本边界框
14. 检测碰撞，自动调整（缩小字号 → 微移位置）
15. 前端：红线预览碰撞区域

### 阶段 7：导出
16. `export_service.py`：逐图层合成透明 PNG
17. 全画布合并导出
18. 尽力保存 PSD（文本图层保留，栅格化变图片层）

### 阶段 8：前端工作台 + 收尾
19. EditorView 整合：上传 → 解析 → 匹配 → 预览 → 导出
20. README + 部署文档

---

**状态**：阶段 1 ✅ | 阶段 2 进行中  
**创建**：2026-05-08  
**更新**：2026-05-08（按用户反馈调整方案为工程化批量替换）  
**负责人**：OpenClaw Agent
