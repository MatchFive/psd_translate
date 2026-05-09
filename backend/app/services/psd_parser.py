from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any, Tuple
from pathlib import Path
from psd_tools import PSDImage
from psd_tools.api.layers import Layer, TypeLayer, PixelLayer, Group
import logging

logger = logging.getLogger(__name__)

@dataclass
class TextStyle:
    font: str = "Arial"
    size: float = 12.0
    color: Tuple[int, int, int, int] = (0, 0, 0, 255)  # RGBA
    bold: bool = False
    italic: bool = False
    # 描边信息（尽力提取）
    stroke_color: Optional[Tuple[int, int, int, int]] = None
    stroke_size: float = 0.0
    # 效果：外发光、投影等（psd-tools 有限支持，记录原始数据供后续处理）
    effects_raw: Dict[str, Any] = field(default_factory=dict)

@dataclass
class TextInfo:
    layer_id: int
    layer_name: str
    text: str
    is_type_layer: bool  # True = 可编辑文本图层, False = 栅格化需 OCR
    bbox: Tuple[int, int, int, int]  # (x, y, w, h)
    style: TextStyle
    parent_path: str = ""  # 图层组路径，如 "UI/Icons"
    ocr_confidence: Optional[float] = None  # OCR 置信度，仅栅格化时有效

@dataclass
class LayerInfo:
    layer_id: int
    layer_name: str
    visible: bool
    bbox: Tuple[int, int, int, int]
    is_group: bool
    parent_path: str = ""
    children: List['LayerInfo'] = field(default_factory=list)


def extract_text_style(text_layer: TypeLayer) -> TextStyle:
    """从 psd-tools TypeLayer 提取样式信息"""
    style = TextStyle()
    
    try:
        # psd-tools 的 engine_dict 包含字体和样式
        engine_dict = text_layer.engine_dict
        if engine_dict:
            # 字体信息
            font_set = engine_dict.get('FontSet', [])
            if font_set:
                style.font = font_set[0].get('Name', 'Arial')
            
            # 文本样式
            stylesheet = engine_dict.get('StyleRun', {}).get('RunArray', [])
            if stylesheet:
                run = stylesheet[0]
                style.size = run.get('StyleSheet', {}).get('StyleSheetData', {}).get('FontSize', 12.0)
                style.bold = run.get('StyleSheet', {}).get('StyleSheetData', {}).get('FauxBold', False)
                style.italic = run.get('StyleSheet', {}).get('StyleSheetData', {}).get('FauxItalic', False)
    except Exception as e:
        logger.warning(f"提取文本样式失败: {e}")
    
    # 提取颜色（从图层效果或资源块）
    try:
        resource_blocks = text_layer.tagged_blocks
        for block in resource_blocks:
            if hasattr(block, 'data') and 'color' in str(block.key).lower():
                pass
    except Exception:
        pass
    
    # 提取图层效果（描边等）
    try:
        effects = text_layer.effects
        if effects:
            style.effects_raw = {}
            for effect in effects:
                style.effects_raw[str(effect.__class__.__name__)] = str(effect)
            
            # 尝试提取描边
            for effect in effects:
                effect_name = effect.__class__.__name__
                if 'Stroke' in effect_name:
                    try:
                        style.stroke_size = float(getattr(effect, 'size', 0))
                    except Exception:
                        pass
    except Exception as e:
        logger.warning(f"提取图层效果失败: {e}")
    
    return style


def get_layer_bbox(layer: Layer) -> Tuple[int, int, int, int]:
    """获取图层边界框 (x, y, width, height)"""
    try:
        bbox = layer.bbox
        if bbox:
            return (int(bbox[0]), int(bbox[1]), int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1]))
    except Exception:
        pass
    return (0, 0, 0, 0)


def _walk_layers(layer: Layer, parent_path: str = "") -> Tuple[List[TextInfo], List[LayerInfo]]:
    """递归遍历图层树，提取文本信息和图层结构"""
    texts: List[TextInfo] = []
    layers: List[LayerInfo] = []
    
    current_path = f"{parent_path}/{layer.name}" if parent_path else layer.name
    bbox = get_layer_bbox(layer)
    
    layer_info = LayerInfo(
        layer_id=layer.layer_id,
        layer_name=layer.name,
        visible=layer.visible,
        bbox=bbox,
        is_group=layer.is_group,
        parent_path=parent_path,
    )
    
    # 检查是否是文本图层
    if isinstance(layer, TypeLayer):
        try:
            text_content = layer.text
            if text_content and text_content.strip():
                style = extract_text_style(layer)
                text_info = TextInfo(
                    layer_id=layer.layer_id,
                    layer_name=layer.name,
                    text=text_content.strip(),
                    is_type_layer=True,
                    bbox=bbox,
                    style=style,
                    parent_path=parent_path,
                )
                texts.append(text_info)
        except Exception as e:
            logger.warning(f"提取文本图层内容失败 {layer.name}: {e}")
    
    # 递归处理子图层
    if isinstance(layer, Group):
        for child in layer:
            child_texts, child_layers = _walk_layers(child, current_path)
            texts.extend(child_texts)
            layer_info.children.extend(child_layers)
    
    layers.append(layer_info)
    return texts, layers


def parse_psd(file_path: str | Path) -> Dict[str, Any]:
    """
    解析 PSD 文件，返回完整信息
    
    Returns:
        {
            "file": str,
            "width": int,
            "height": int,
            "layers": List[LayerInfo],
            "texts": List[TextInfo],
            "rasterized_candidates": List[LayerInfo],
        }
    """
    file_path = Path(file_path)
    if not file_path.exists():
        raise FileNotFoundError(f"PSD 文件不存在: {file_path}")
    
    try:
        psd = PSDImage.open(file_path)
        all_texts: List[TextInfo] = []
        all_layers: List[LayerInfo] = []
        rasterized_candidates: List[LayerInfo] = []

        # PSDImage 顶层就是图层列表
        for layer in psd:
            texts, layers = _walk_layers(layer)
            all_texts.extend(texts)
            all_layers.extend(layers)

        # 找出可能含栅格化文本的图层（非文本图层的 PixelLayer）
        for layer_info in all_layers:
            if not layer_info.is_group:
                is_known_text = any(t.layer_id == layer_info.layer_id for t in all_texts)
                if not is_known_text:
                    rasterized_candidates.append(layer_info)

        result = {
            "file": str(file_path),
            "width": psd.width,
            "height": psd.height,
            "mode": str(psd.color_mode),
            "layers": [layer_info_to_dict(l) for l in all_layers],
            "texts": [text_info_to_dict(t) for t in all_texts],
            "rasterized_candidates": [layer_info_to_dict(l) for l in rasterized_candidates],
            "text_count": len(all_texts),
            "rasterized_count": len(rasterized_candidates),
        }
        return result
    except Exception as e:
        logger.exception(f"解析 PSD 文件失败: {file_path}")
        raise


def layer_info_to_dict(li: LayerInfo) -> Dict[str, Any]:
    return {
        "id": li.layer_id,
        "name": li.layer_name,
        "visible": li.visible,
        "bbox": li.bbox,
        "is_group": li.is_group,
        "parent_path": li.parent_path,
        "children": [layer_info_to_dict(c) for c in li.children],
    }


def text_info_to_dict(ti: TextInfo) -> Dict[str, Any]:
    return {
        "layer_id": ti.layer_id,
        "layer_name": ti.layer_name,
        "text": ti.text,
        "is_type_layer": ti.is_type_layer,
        "bbox": ti.bbox,
        "style": {
            "font": ti.style.font,
            "size": ti.style.size,
            "color": ti.style.color,
            "bold": ti.style.bold,
            "italic": ti.style.italic,
            "stroke_color": ti.style.stroke_color,
            "stroke_size": ti.style.stroke_size,
            "effects_raw": ti.style.effects_raw,
        },
        "parent_path": ti.parent_path,
        "ocr_confidence": ti.ocr_confidence,
    }
