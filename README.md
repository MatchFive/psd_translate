# psd_translate

PSD 工程化翻译工具 —— 为游戏 UI 图标/素材的 Photoshop 源文件提供自动化翻译服务。

## 功能

- **PSD 解析**：遍历图层树，提取可编辑文本图层（TypeLayer）的文本、字体、字号、颜色、描边
- **对照表导入**：CSV / Excel 翻译对照表，原文→译文自动匹配
- **智能替换**：导出图层 → 清除原文本区域 → Pillow 按原样式渲染译文 → 合成
- **碰撞对齐**：自动检测文本长度变化，缩小字号/微移位置，防止相邻图层重叠
- **批量导出**：逐图层 PNG（透明背景）+ 全画布合并 PNG

## 技术栈

- **FastAPI** 后端 + **Vue3** 前端
- **psd-tools** 解析 PSD 图层树
- **Pillow** 文本渲染（字体/描边/颜色还原）
- **非 COM 方案**：完全避免 Windows + Photoshop COM 依赖

## 快速开始

### 后端

```bash
cd backend
pip install -r requirements.txt --break-system-packages
python -m app.main
# API 运行在 http://localhost:8088
```

### 前端

```bash
cd frontend
npm install
npm run dev
# 开发服务器运行在 http://localhost:5173
```

## API 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/upload` | 文件上传 |
| POST | `/psd/parse/{filename}` | PSD 解析，提取文本图层 |
| GET | `/psd/layers/{filename}` | 获取完整图层树 |
| POST | `/translate/sheet/csv` | CSV 对照表上传 |
| POST | `/translate/sheet/excel` | Excel 对照表上传 |
| GET | `/translate/sheet/{project_id}` | 查看对照表 |
| GET | `/translate/match/{project_id}/{psd_filename}` | 预览匹配结果 |
| POST | `/replace/` | 执行替换 & 导出 |
| POST | `/replace/preview` | 预览单图层替换效果 |

## 工作流

```
上传 PSD → 解析图层 → 上传对照表 → 匹配文本 → 替换 & 导出
              ↓              ↓              ↓              ↓
         提取文本图层     CSV/Excel      原文→译文      逐图层 PNG
         + 样式信息       原文/译文列     自动填充       全画布 PNG
```

## 项目结构

```
psd_translate/
├── backend/
│   ├── app/
│   │   ├── main.py               # FastAPI 入口
│   │   ├── routers/
│   │   │   ├── psd.py            # PSD 解析 API
│   │   │   ├── translate.py      # 对照表管理
│   │   │   └── replace.py        # 替换 + 导出
│   │   └── services/
│   │       ├── psd_parser.py     # PSD 解析核心
│   │       ├── translate_service.py  # 对照表 CRUD
│   │       ├── text_renderer.py    # Pillow 文本渲染
│   │       └── collision_solver.py # 碰撞检测
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── views/EditorView.vue   # 主工作台
│       └── api/index.ts           # API 封装
├── docs/
│   └── dev-plan-001-psd_translate.md
└── README.md
```

## 路线图

| 阶段 | 内容 | 状态 |
|------|------|------|
| 1 | 基础骨架 | ✅ |
| 2 | PSD 解析 + 文本提取 | ✅ |
| 3 | 对照表管理 + 匹配 | ✅ |
| 4 | 文本替换 | ✅ 双方案：PSD 直接修改 / Cairo 渲染 |
| 5 | 碰撞对齐 + 导出 PNG | ✅ |
| 6 | 前端工作台 | ✅ |
| 7 | 单元测试 | ✅ 4/4 通过 |
| 8 | **端到端真实 PSD 验证** | ⏳ 待测试 |
| 9 | 栅格化文本 OCR（P1） | 待开发 |
| 10 | 字体智能匹配（P1） | 待开发 |

## 当前状态

**代码提交**：3 次 commit，全部在本地 master
- `caad755` PSD 引擎直接修改 + 单元测试
- `f606a64` Cairo 文本渲染升级
- `86fc33b` 项目骨架初始化

**API 端点**（14 个）
| 端点 | 说明 |
|------|------|
| POST /upload | 文件上传 |
| POST /psd/parse/{filename} | PSD 解析 |
| POST /translate/sheet/csv | 对照表导入 |
| GET /translate/match/{project_id}/{psd_filename} | 匹配预览 |
| **POST /replace/psd** | **直接修改 PSD（推荐）** |
| POST /replace/ | Cairo 渲染导出 |

**技术方案确认**
- **首选**：`psd-tools` 底层 API 直接修改 TypeLayer 引擎数据，文本保持可编辑
- **Fallback**：`pycairo` 高质量文本渲染，导出 PNG
- **P1 补充**：栅格化文本用 OCR + 百练 AI 图生图

**下一步**
提供真实 PSD 文件做端到端验证，确认 Photoshop/GIMP 打开后文本可编辑。
