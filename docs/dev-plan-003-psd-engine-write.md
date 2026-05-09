# dev-plan-003-psd-engine-write.md — PSD TypeLayer 引擎数据直接修改

## 背景

Pillow/Cairo 渲染效果再好也是栅格化输出，丢失文本可编辑性。真正的解决方案是**直接修改 PSD 文件内部 TypeLayer 的文本引擎数据**，保存后 Photoshop/GIMP 打开文本仍可编辑。

## 目标

1. **解析 PSD 二进制 Tagged Blocks**：找到 TypeLayer 的 `TySh` (TypeTool) / `Txt2` (Type2Tool) 块
2. **解析 Action Descriptor (Descriptor) 结构**：Adobe 的键值对序列化格式
3. **修改文本内容**：找到 `EngineDict` 中的 `Editor.Text` → `Text` 字段，替换为新译文
4. **调整样式**：如译文变长，同步调整 `StyleRun` 中的字号
5. **保存 PSD**：重新计算长度、padding，写回二进制
6. **验证**：psd-tools 打开新 PSD 确认文本已变更

## 技术挑战

### PSD TypeLayer 数据结构
```
LayerRecord
  ├── name: Pascal string
  ├── channels: channel info
  └── tagged_blocks:
      ├── luni: Unicode layer name
      ├── lyid: Layer ID
      ├── TySh: TypeTool Settings (关键！)
      │   └── data:
      │       └── Descriptor (Action Descriptor)
      │           ├── "Txt " (Text): "Hello World"
      │           ├── "EngineData": 二进制 plist
      │           └── ...
      └── ...
```

### Action Descriptor 格式
Adobe 的私有序列化格式，键为 4 字节 ASCII（如 `"Txt "`），值类型包括：
- `TEXT` (0x54787420): 字符串
- `enum` (0x456e6d20): 枚举
- `UntF` (0x556e7446): 浮点
- `VlLs` (0x566c4c73): 列表
- `ObAr` (0x4f624172): 对象数组
- `long` (0x6c6f6e67): 整数
- `bool` (0x626f6f6c): 布尔
- `tdta` (0x74647461): 原始数据

### EngineData 附加数据
`TySh` 中有个 `EngineData` 字段，包含 plist 格式的额外数据（字体列表、样式等），这部分是二进制 plist，需要用 `biplist` 或 `plistlib` 解析。

## 实现策略

### 方案选择
由于手动实现完整的 Action Descriptor 解析/序列化工程量巨大，采用**混合策略**：

1. **psd-tools 读取**：利用其已有的解析能力获取 engine_dict（字典格式）
2. **pytoshop 定位**：用 pytoshop 找到原始 TySh 块的二进制位置
3. **字符串替换**：在原始二进制中定位 `Txt` 键的偏移，直接修改文本字符串
4. **EngineData 修改**：解析 EngineData plist，修改文本和样式
5. **pytoshop 保存**：重新组装 TaggedBlock，保存新 PSD

### 关键洞察
psd-tools 已经能完美解析 engine_dict，说明它内部已经实现了 Action Descriptor 解析器。问题是它是只读的。

**更聪明的做法**：
- psd-tools 的 engine_dict 可以作为"目标数据结构"的指导
- 直接操作 pytoshop 的 `LayerRecord.tagged_blocks` 中的原始 `GenericTaggedBlock`
- 找到 code=`b'TySh'` 的 block
- 修改其 data 字段

## 文件变更

| 文件 | 说明 |
|------|------|
| `app/services/psd_binary_editor.py` | PSD 二进制编辑器：TySh 定位、文本修改、保存 |
| `app/services/action_descriptor.py` | Action Descriptor 解析/序列化（最小子集） |
| `app/services/engine_data.py` | EngineData plist 解析/修改 |
| `app/services/psd_writer.py` | 上层服务：修改 PSD 文本并保存 |
| `app/routers/replace.py` | 更新：优先 pytoshop 直接修改，fallback 到 Cairo |

## 验收标准

- [ ] pytoshop 修改 TypeLayer 文本后，GIMP/Photoshop 打开文本可编辑
- [ ] 字体/描边/颜色/效果 100% 保留
- [ ] 译文变长时自动缩小字号，无碰撞
- [ ] 保存后的 PSD 文件能被 psd-tools 正常解析
- [ ] 导出 PNG 预览与 PSD 内容一致

## 开发顺序

### Day 1: 调研 & 原型
1. 用 pytoshop 读取 PSD，打印所有 tagged block 的 code
2. 找到 TySh 块，分析其数据结构
3. 尝试修改 data 中的文本字符串
4. 保存并验证 psd-tools 能否打开

### Day 2: Action Descriptor 解析器
5. 实现最小子集的 Action Descriptor 解析器
6. 能解析 `Txt` (文本)、`FntN` (字体)、`Sz` (字号) 等关键字段
7. 能序列化回二进制

### Day 3: EngineData 修改
8. 解析 EngineData plist
9. 修改文本和样式
10. 重新序列化

### Day 4: 整合 & 测试
11. psd_writer.py 上层服务
12. replace.py 更新流程
13. 端到端测试

---
**状态**：✅ 核心实现完成，单元测试通过（4/4），待端到端真实 PSD 验证
**创建**：2026-05-08
**更新**：2026-05-08
**负责人**：OpenClaw Agent
