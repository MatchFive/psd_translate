"""
PSD 文本引擎数据直接修改器

基于 psd-tools 底层 API，直接修改 PSD 文件中 TypeLayer 的文本内容，
保持文本可编辑性（Photoshop/GIMP 打开后仍可编辑）。

核心流程：
1. 用 psd_tools.psd.PSD 读取 PSD 二进制
2. 遍历 layer_and_mask_information.layer_info.layers
3. 找到 TypeToolObjectSetting（Tag.TYPE_TOOL_OBJECT_SETTING）
4. 修改 text_data（DescriptorBlock）中的 Key.Text（b'Txt '）值
5. 修改 EngineData 中的 Editor.Text 值
6. 用 PSD.write 保存新文件
"""

import io
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import logging

from psd_tools.psd import PSD
from psd_tools.psd.tagged_blocks import Tag, TypeToolObjectSetting, TaggedBlock
from psd_tools.psd.engine_data import String as EngineString
from psd_tools.psd.base import StringElement
from psd_tools.terminology import Key

logger = logging.getLogger(__name__)


def _find_type_tool_setting(layer_record) -> Optional[TypeToolObjectSetting]:
    """在 LayerRecord 的 tagged_blocks 中找到 TypeToolObjectSetting"""
    tagged_blocks = layer_record.tagged_blocks
    if Tag.TYPE_TOOL_OBJECT_SETTING in tagged_blocks:
        block = tagged_blocks[Tag.TYPE_TOOL_OBJECT_SETTING]
        if isinstance(block.data, TypeToolObjectSetting):
            return block.data
    return None


def _modify_descriptor_text(text_data, new_text: str) -> bool:
    """
    修改 DescriptorBlock 中的文本值
    text_data 是 DescriptorBlock，内部 items 是字典
    """
    try:
        text_key = Key.Text.value  # b'Txt '
        
        if text_key in text_data:
            value_element = text_data[text_key]
            # psd_tools 读取时，DescriptorBlock 中的 TEXT OSType 解析为 descriptor.String
            # 但 String 继承自 StringElement，两者都有 .value 属性
            if hasattr(value_element, 'value'):
                old_text = value_element.value
                value_element.value = new_text
                logger.info(f"Descriptor text modified: '{old_text}' -> '{new_text}'")
                return True
            else:
                logger.warning(f"Text value has no 'value' attribute: {type(value_element)}")
                return False
        else:
            logger.warning(f"Text key {text_key} not found in descriptor. Available keys: {list(text_data.keys())}")
            return False
    except Exception as e:
        logger.exception("Failed to modify descriptor text")
        return False


def _modify_engine_data_text(text_data, new_text: str) -> bool:
    """
    修改 EngineData 中的文本值
    EngineData 在 text_data[b'EngineData'] 中
    """
    try:
        engine_data_key = b'EngineData'
        if engine_data_key not in text_data:
            logger.warning("EngineData not found in text_data")
            return False
        
        raw_data = text_data[engine_data_key]
        # 真实 PSD 中，text_data[b'EngineData'] 是 RawData 对象，.value 是 EngineData
        # 测试/构造场景中可能直接是 EngineData
        if hasattr(raw_data, 'value') and not hasattr(raw_data, 'ostype'):
            # 已经是 EngineData（测试场景）
            engine_data = raw_data
        else:
            # RawData 包装（真实 PSD 场景）
            engine_data = raw_data.value
        
        # engine_data 是 psd_tools.psd.engine_data.Dict 类型
        # 结构: EngineDict -> Editor -> Text
        
        if 'EngineDict' not in engine_data:
            logger.warning("EngineDict not found in EngineData")
            return False
        
        engine_dict = engine_data['EngineDict']
        
        if 'Editor' not in engine_dict:
            logger.warning("Editor not found in EngineDict")
            return False
        
        editor = engine_dict['Editor']
        
        if 'Text' not in editor:
            logger.warning("Text not found in Editor")
            return False
        
        old_value = editor['Text']
        old_text = old_value.value if hasattr(old_value, 'value') else str(old_value)
        
        # 替换为新的 EngineString
        editor['Text'] = EngineString(new_text)
        logger.info(f"EngineData text modified: '{old_text}' -> '{new_text}'")
        return True
        
    except Exception as e:
        logger.exception("Failed to modify engine data text")
        return False


def _modify_style_run_size(text_data, new_size: float) -> bool:
    """
    修改 StyleRun 中的字号
    """
    try:
        # 在 EngineData 的 EngineDict -> StyleRun -> RunArray[0] -> StyleSheet -> StyleSheetData -> FontSize
        raw_data = text_data.get(b'EngineData')
        if not raw_data:
            return False
        
        # 处理 RawData 包装
        if hasattr(raw_data, 'value') and hasattr(raw_data, 'ostype'):
            engine_data = raw_data.value
        else:
            engine_data = raw_data
        
        engine_dict = engine_data.get('EngineDict')
        if not engine_dict:
            return False
        
        style_run = engine_dict.get('StyleRun')
        if not style_run:
            return False
        
        run_array = style_run.get('RunArray')
        if not run_array or len(run_array) == 0:
            return False
        
        first_run = run_array[0]
        style_sheet = first_run.get('StyleSheet')
        if not style_sheet:
            return False
        
        style_data = style_sheet.get('StyleSheetData')
        if not style_data:
            return False
        
        if 'FontSize' in style_data:
            old_size = style_data['FontSize'].value if hasattr(style_data['FontSize'], 'value') else style_data['FontSize']
            # 创建新的 Float 值
            from psd_tools.psd.engine_data import Float
            style_data['FontSize'] = Float(new_size)
            logger.info(f"FontSize modified: {old_size} -> {new_size}")
            return True
        
        return False
    except Exception as e:
        logger.exception("Failed to modify style run size")
        return False


def modify_layer_text(
    psd_path: str,
    output_path: str,
    layer_id: int,
    new_text: str,
    auto_adjust_size: bool = True,
    size_ratio: float = 1.0,
) -> Dict:
    """
    修改 PSD 中指定图层的文本
    
    Args:
        psd_path: 原始 PSD 文件路径
        output_path: 输出 PSD 文件路径
        layer_id: 目标图层 ID
        new_text: 新文本
        auto_adjust_size: 是否自动调整字号（译文变长时缩小）
        size_ratio: 字号调整比例（如译文变长 2 倍，字号缩小到 0.7）
    
    Returns:
        {
            "success": bool,
            "layer_found": bool,
            "text_modified": bool,
            "engine_data_modified": bool,
            "size_adjusted": bool,
            "message": str,
        }
    """
    result = {
        "success": False,
        "layer_found": False,
        "text_modified": False,
        "engine_data_modified": False,
        "size_adjusted": False,
        "message": "",
    }
    
    try:
        # 1. 读取 PSD
        with open(psd_path, 'rb') as f:
            psd = PSD.read(f)
        
        # 2. 遍历图层
        target_layer = None
        for layer in psd.layer_and_mask_information.layer_info.layers:
            if layer.layer_id == layer_id:
                target_layer = layer
                result["layer_found"] = True
                break
        
        if not target_layer:
            result["message"] = f"Layer {layer_id} not found"
            return result
        
        # 3. 找到 TypeToolObjectSetting
        setting = _find_type_tool_setting(target_layer)
        if not setting:
            result["message"] = f"Layer {layer_id} is not a TypeLayer"
            return result
        
        text_data = setting.text_data
        
        # 4. 修改 Descriptor 中的文本
        result["text_modified"] = _modify_descriptor_text(text_data, new_text)
        
        # 5. 修改 EngineData 中的文本
        result["engine_data_modified"] = _modify_engine_data_text(text_data, new_text)
        
        # 6. 自动调整字号
        if auto_adjust_size and size_ratio < 1.0:
            result["size_adjusted"] = _modify_style_run_size(text_data, size_ratio)
        
        # 7. 保存
        with open(output_path, 'wb') as f:
            psd.write(f)
        
        result["success"] = True
        result["message"] = f"Layer {layer_id} text modified successfully"
        
    except Exception as e:
        logger.exception("PSD modification failed")
        result["message"] = str(e)
    
    return result


def batch_modify_texts(
    psd_path: str,
    output_path: str,
    translations: Dict[int, str],  # layer_id -> new_text
    auto_adjust_size: bool = True,
) -> List[Dict]:
    """
    批量修改多个图层的文本
    
    Args:
        psd_path: 原始 PSD 文件路径
        output_path: 输出 PSD 文件路径
        translations: {layer_id: new_text} 映射
        auto_adjust_size: 是否自动调整字号
    
    Returns:
        每个图层的修改结果列表
    """
    results = []
    
    try:
        with open(psd_path, 'rb') as f:
            psd = PSD.read(f)
        
        for layer_id, new_text in translations.items():
            # 找到图层
            target_layer = None
            for layer in psd.layer_and_mask_information.layer_info.layers:
                if layer.layer_id == layer_id:
                    target_layer = layer
                    break
            
            if not target_layer:
                results.append({
                    "layer_id": layer_id,
                    "success": False,
                    "message": f"Layer {layer_id} not found",
                })
                continue
            
            setting = _find_type_tool_setting(target_layer)
            if not setting:
                results.append({
                    "layer_id": layer_id,
                    "success": False,
                    "message": f"Layer {layer_id} is not a TypeLayer",
                })
                continue
            
            text_data = setting.text_data
            
            # 计算字号调整比例
            size_ratio = 1.0
            if auto_adjust_size:
                # 简单估算：译文长度 / 原文长度
                old_text = ""
                text_key = Key.Text.value
                if text_key in text_data:
                    val = text_data[text_key]
                    if hasattr(val, 'value'):
                        old_text = val.value
                
                if old_text and len(new_text) > len(old_text):
                    ratio = len(old_text) / len(new_text)
                    size_ratio = max(0.5, ratio * 1.1)  # 最小 50% 字号
            
            text_modified = _modify_descriptor_text(text_data, new_text)
            engine_modified = _modify_engine_data_text(text_data, new_text)
            size_adjusted = False
            if size_ratio < 1.0:
                size_adjusted = _modify_style_run_size(text_data, size_ratio)
            
            results.append({
                "layer_id": layer_id,
                "success": text_modified or engine_modified,
                "text_modified": text_modified,
                "engine_data_modified": engine_modified,
                "size_adjusted": size_adjusted,
                "message": "Modified" if (text_modified or engine_modified) else "Failed",
            })
        
        # 保存
        with open(output_path, 'wb') as f:
            psd.write(f)
    
    except Exception as e:
        logger.exception("Batch modification failed")
        results.append({
            "layer_id": -1,
            "success": False,
            "message": str(e),
        })
    
    return results
