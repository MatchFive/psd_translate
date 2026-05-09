import io
import base64
from fastapi import APIRouter, HTTPException, Body
from pydantic import BaseModel
from typing import List, Dict, Any, Optional, Tuple
from pathlib import Path
import logging

from PIL import Image, ImageDraw
from psd_tools import PSDImage

from app.services.psd_parser import parse_psd, TextInfo, TextStyle, get_layer_bbox
from app.services.translate_service import get_sheet, match_texts
from app.services.psd_writer import modify_layer_text, batch_modify_texts
from app.services.text_renderer import render_text_on_layer, clear_text_region
from app.services.collision_solver import TextBox, solve_collisions

router = APIRouter(prefix="/replace", tags=["Replace"])
logger = logging.getLogger(__name__)

UPLOAD_DIR = Path(__file__).resolve().parent.parent.parent.parent / "uploads"
EXPORT_DIR = Path(__file__).resolve().parent.parent.parent.parent / "exports"
EXPORT_DIR.mkdir(exist_ok=True)


class ReplaceRequest(BaseModel):
    psd_filename: str
    project_id: str  # 对照表项目ID
    strategy: str = "overlay"  # overlay | rasterize
    preserve_style: bool = True
    auto_shrink: bool = True
    min_font_size: float = 8.0


class ReplaceResult(BaseModel):
    project_id: str
    psd_filename: str
    total_layers: int
    replaced_layers: int
    failed_layers: List[Dict[str, str]]
    collision_adjustments: Dict[int, Dict]
    exported_files: List[str]


def _find_layer_by_id(psd: PSDImage, layer_id: int):
    """递归查找图层"""
    for layer in psd:
        if layer.layer_id == layer_id:
            return layer
        if hasattr(layer, '__iter__'):
            for child in layer:
                if child.layer_id == layer_id:
                    return child
                result = _find_layer_by_id_recursive(child, layer_id)
                if result:
                    return result
    return None

def _find_layer_by_id_recursive(layer, layer_id: int):
    if layer.layer_id == layer_id:
        return layer
    if hasattr(layer, '__iter__'):
        for child in layer:
            result = _find_layer_by_id_recursive(child, layer_id)
            if result:
                return result
    return None


@router.post("/psd", response_model=ReplaceResult)
async def replace_texts_psd(req: ReplaceRequest):
    """
    优先方案：直接修改 PSD 内部文本引擎数据，保持文本可编辑性
    
    流程：
    1. 解析 PSD，提取文本图层
    2. 对照表匹配
    3. 用 psd_writer 逐图层修改文本和字号
    4. 保存新 PSD
    5. 用 psd-tools 导出 PNG 预览
    """
    psd_path = UPLOAD_DIR / req.psd_filename
    if not psd_path.exists():
        raise HTTPException(status_code=404, detail=f"PSD 文件不存在: {req.psd_filename}")
    
    # 1. 解析 PSD（获取文本图层信息）
    try:
        parsed = parse_psd(psd_path)
    except Exception as e:
        logger.exception("PSD 解析失败")
        raise HTTPException(status_code=500, detail=f"PSD 解析失败: {str(e)}")
    
    texts: List[TextInfo] = []
    for t_dict in parsed["texts"]:
        style_dict = t_dict["style"]
        style = TextStyle(
            font=style_dict.get("font", "Arial"),
            size=style_dict.get("size", 12.0),
            color=tuple(style_dict.get("color", [0,0,0,255])),
            bold=style_dict.get("bold", False),
            italic=style_dict.get("italic", False),
            stroke_color=tuple(style_dict.get("stroke_color")) if style_dict.get("stroke_color") else None,
            stroke_size=style_dict.get("stroke_size", 0.0),
            effects_raw=style_dict.get("effects_raw", {}),
        )
        texts.append(TextInfo(
            layer_id=t_dict["layer_id"],
            layer_name=t_dict["layer_name"],
            text=t_dict["text"],
            is_type_layer=t_dict["is_type_layer"],
            bbox=tuple(t_dict["bbox"]),
            style=style,
            parent_path=t_dict.get("parent_path", ""),
        ))
    
    if not texts:
        raise HTTPException(status_code=400, detail="PSD 中未找到可编辑文本图层")
    
    # 2. 对照表匹配
    sheet = get_sheet(req.project_id)
    if not sheet:
        raise HTTPException(status_code=400, detail=f"项目 {req.project_id} 未加载对照表，请先上传")
    
    original_texts = [t.text for t in texts]
    matched = match_texts(req.project_id, original_texts)
    
    # 3. 批量修改 PSD
    translations = {}
    failed_layers = []
    
    for text_info in texts:
        translated = matched.get(text_info.text)
        if not translated:
            logger.info(f"图层 {text_info.layer_name}: 原文 '{text_info.text}' 未匹配到译文，跳过")
            continue
        
        # 计算字号调整比例
        size_ratio = 1.0
        if req.auto_shrink and len(translated) > len(text_info.text):
            ratio = len(text_info.text) / len(translated)
            size_ratio = max(req.min_font_size / text_info.style.size, ratio * 1.1)
        
        translations[text_info.layer_id] = translated
    
    # 输出路径
    output_psd_path = EXPORT_DIR / f"{req.project_id}_{req.psd_filename}"
    
    try:
        results = batch_modify_texts(
            str(psd_path),
            str(output_psd_path),
            translations,
            auto_adjust_size=req.auto_shrink,
        )
    except Exception as e:
        logger.exception("PSD 直接修改失败")
        raise HTTPException(status_code=500, detail=f"PSD 修改失败: {str(e)}")
    
    replaced_count = sum(1 for r in results if r.get("success"))
    failed_layers = [{"layer": r.get("layer_id"), "reason": r.get("message")} for r in results if not r.get("success")]
    
    # 4. 导出 PNG 预览
    exported_files = []
    try:
        from psd_tools import PSDImage
        psd_img = PSDImage.open(output_psd_path)
        
        # 全画布导出
        full_img = psd_img.topil()
        if full_img:
            canvas_path = EXPORT_DIR / f"{req.project_id}_canvas_translated.png"
            full_img.save(canvas_path, "PNG")
            exported_files.append(str(canvas_path.name))
        
        # 逐图层导出
        for layer in psd_img:
            layer_img = layer.topil()
            if layer_img:
                safe_name = "".join(c for c in layer.name if c.isalnum() or c in "_-").strip() or f"layer_{layer.layer_id}"
                layer_path = EXPORT_DIR / f"{req.project_id}_{safe_name}_translated.png"
                layer_img.save(layer_path, "PNG")
                exported_files.append(str(layer_path.name))
        
        psd_img.close()
    except Exception as e:
        logger.exception("PNG 导出失败")
        failed_layers.append({"layer": "export", "reason": str(e)})
    
    return ReplaceResult(
        project_id=req.project_id,
        psd_filename=req.psd_filename,
        total_layers=len(texts),
        replaced_layers=replaced_count,
        failed_layers=failed_layers,
        collision_adjustments={},  # PSD 直接修改不涉及碰撞检测
        exported_files=exported_files,
    )


@router.post("/", response_model=ReplaceResult)
async def replace_texts(req: ReplaceRequest):
    """
    核心替换流程：
    1. 解析 PSD，提取文本图层
    2. 对照表匹配
    3. 逐图层渲染译文（Pillow 覆盖）
    4. 碰撞检测与自动调整
    5. 合成导出 PNG
    """
    psd_path = UPLOAD_DIR / req.psd_filename
    if not psd_path.exists():
        raise HTTPException(status_code=404, detail=f"PSD 文件不存在: {req.psd_filename}")
    
    # 1. 解析 PSD
    try:
        parsed = parse_psd(psd_path)
    except Exception as e:
        logger.exception("PSD 解析失败")
        raise HTTPException(status_code=500, detail=f"PSD 解析失败: {str(e)}")
    
    texts: List[TextInfo] = []
    for t_dict in parsed["texts"]:
        style_dict = t_dict["style"]
        style = TextStyle(
            font=style_dict.get("font", "Arial"),
            size=style_dict.get("size", 12.0),
            color=tuple(style_dict.get("color", [0,0,0,255])),
            bold=style_dict.get("bold", False),
            italic=style_dict.get("italic", False),
            stroke_color=tuple(style_dict.get("stroke_color")) if style_dict.get("stroke_color") else None,
            stroke_size=style_dict.get("stroke_size", 0.0),
            effects_raw=style_dict.get("effects_raw", {}),
        )
        texts.append(TextInfo(
            layer_id=t_dict["layer_id"],
            layer_name=t_dict["layer_name"],
            text=t_dict["text"],
            is_type_layer=t_dict["is_type_layer"],
            bbox=tuple(t_dict["bbox"]),
            style=style,
            parent_path=t_dict.get("parent_path", ""),
        ))
    
    if not texts:
        raise HTTPException(status_code=400, detail="PSD 中未找到可编辑文本图层")
    
    # 2. 对照表匹配
    sheet = get_sheet(req.project_id)
    if not sheet:
        raise HTTPException(status_code=400, detail=f"项目 {req.project_id} 未加载对照表，请先上传")
    
    original_texts = [t.text for t in texts]
    matched = match_texts(req.project_id, original_texts)
    
    # 3. 打开 PSD，逐图层处理
    psd = PSDImage.open(psd_path)
    
    # 建立 layer_id -> PIL Image 映射
    layer_images: Dict[int, Image.Image] = {}
    
    # 收集所有图层的图片（包括非文本图层）
    def collect_layers(layer):
        try:
            if hasattr(layer, 'topil') and not isinstance(layer, type(psd)):
                img = layer.topil()
                if img:
                    # 确保 RGBA
                    if img.mode != 'RGBA':
                        img = img.convert('RGBA')
                    layer_images[layer.layer_id] = img
        except Exception as e:
            logger.warning(f"导出图层 {layer.name} 失败: {e}")
        
        if hasattr(layer, '__iter__'):
            for child in layer:
                collect_layers(child)
    
    for layer in psd:
        collect_layers(layer)
    
    # 4. 对每个文本图层渲染译文
    replaced_count = 0
    failed_layers = []
    text_boxes = []
    
    for text_info in texts:
        translated = matched.get(text_info.text)
        if not translated:
            logger.info(f"图层 {text_info.layer_name}: 原文 '{text_info.text}' 未匹配到译文，跳过")
            continue
        
        layer_id = text_info.layer_id
        layer_img = layer_images.get(layer_id)
        
        if not layer_img:
            failed_layers.append({
                "layer": text_info.layer_name,
                "reason": "无法导出图层图片"
            })
            continue
        
        try:
            x, y, w, h = text_info.bbox
            
            # 先清除原文本区域（用周围颜色填充）
            layer_img = clear_text_region(layer_img, (x, y, w, h))
            
            # 检查译文是否比原文长
            # 简化：如果译文字符数 > 原文字符数 * 1.5，考虑缩小字号
            text_len_ratio = len(translated) / max(len(text_info.text), 1)
            font_size = text_info.style.size
            
            if req.auto_shrink and text_len_ratio > 1.3:
                # 估算需要的字号
                suggested_size = max(req.min_font_size, font_size / text_len_ratio * 1.1)
                font_size = suggested_size
            
            # 渲染新文本到图层
            new_img = render_text_on_layer(
                layer_image=layer_img,
                text=translated,
                bbox=(x, y, w, h),
                font_name=text_info.style.font,
                font_size=font_size,
                color=text_info.style.color,
                stroke_color=text_info.style.stroke_color,
                stroke_width=text_info.style.stroke_size,
                preserve_background=True,
            )
            
            layer_images[layer_id] = new_img
            replaced_count += 1
            
            # 计算新边界框用于碰撞检测
            # 重新测量译文实际渲染尺寸
            from app.services.text_renderer import find_font
            from PIL import ImageDraw
            font = find_font(text_info.style.font, font_size)
            draw = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
            stroke_w = int(text_info.style.stroke_size)
            bbox_actual = draw.textbbox((0, 0), translated, font=font, stroke_width=stroke_w)
            actual_w = bbox_actual[2] - bbox_actual[0] + 4
            actual_h = bbox_actual[3] - bbox_actual[1] + 4
            
            # 边界框居中于原位置
            cx = x + w // 2
            cy = y + h // 2
            text_boxes.append(TextBox(
                layer_id=layer_id,
                layer_name=text_info.layer_name,
                text=translated,
                x=cx - actual_w // 2,
                y=cy - actual_h // 2,
                width=actual_w,
                height=actual_h,
                font_size=font_size,
                min_font_size=req.min_font_size,
            ))
            
        except Exception as e:
            logger.exception(f"替换图层 {text_info.layer_name} 失败")
            failed_layers.append({
                "layer": text_info.layer_name,
                "reason": str(e)
            })
    
    # 5. 碰撞检测与调整
    collision_results = {}
    if text_boxes and len(text_boxes) > 1:
        collision_results = solve_collisions(text_boxes)
        
        # 应用碰撞调整：如果有位置/字号变化，重新渲染
        for layer_id, adjustment in collision_results.items():
            if not adjustment.get("resolved") or adjustment.get("method") in ("none",):
                continue
            
            # 找到对应的 text_info
            text_info = next((t for t in texts if t.layer_id == layer_id), None)
            if not text_info:
                continue
            
            translated = matched.get(text_info.text)
            if not translated:
                continue
            
            layer_img = layer_images.get(layer_id)
            if not layer_img:
                continue
            
            try:
                new_font_size = adjustment.get("new_font_size", text_info.style.size)
                new_x = adjustment.get("new_x", text_info.bbox[0])
                new_y = adjustment.get("new_y", text_info.bbox[1])
                new_w = adjustment.get("new_width", text_info.bbox[2])
                new_h = adjustment.get("new_height", text_info.bbox[3])
                
                # 如果只有位置调整，重新在原图层上渲染
                new_img = render_text_on_layer(
                    layer_image=layer_img,
                    text=translated,
                    bbox=(new_x, new_y, new_w, new_h),
                    font_name=text_info.style.font,
                    font_size=new_font_size,
                    color=text_info.style.color,
                    stroke_color=text_info.style.stroke_color,
                    stroke_width=text_info.style.stroke_size,
                    preserve_background=True,
                )
                layer_images[layer_id] = new_img
            except Exception as e:
                logger.warning(f"碰撞调整后重新渲染失败 {text_info.layer_name}: {e}")
    
    # 6. 合成并导出
    exported_files = []
    
    # 方式1：逐图层导出 PNG（透明背景）
    for layer_id, img in layer_images.items():
        # 找到图层名称
        layer_name = "unknown"
        for text_info in texts:
            if text_info.layer_id == layer_id:
                layer_name = text_info.layer_name
                break
        
        safe_name = "".join(c for c in layer_name if c.isalnum() or c in "_-").strip()
        if not safe_name:
            safe_name = f"layer_{layer_id}"
        
        out_path = EXPORT_DIR / f"{req.project_id}_{safe_name}_translated.png"
        img.save(out_path, "PNG")
        exported_files.append(str(out_path.name))
    
    # 方式2：全画布合并导出
    try:
        full_canvas = Image.new("RGBA", (psd.width, psd.height), (0, 0, 0, 0))
        
        # 按原 PSD 顺序合成（需要保持图层顺序）
        # 简单方案：从底层到顶层合成
        def composite_layer(layer, canvas):
            try:
                layer_id = layer.layer_id
                if layer_id in layer_images:
                    img = layer_images[layer_id]
                else:
                    # 未修改的图层，重新导出
                    img = layer.topil()
                    if img and img.mode != 'RGBA':
                        img = img.convert('RGBA')
                
                if img:
                    bbox = get_layer_bbox(layer)
                    if bbox[2] > 0 and bbox[3] > 0:
                        canvas.paste(img, (bbox[0], bbox[1]), img)
            except Exception as e:
                logger.warning(f"合成图层 {layer.name} 失败: {e}")
            
            if hasattr(layer, '__iter__'):
                for child in layer:
                    composite_layer(child, canvas)
        
        for layer in psd:
            composite_layer(layer, full_canvas)
        
        canvas_path = EXPORT_DIR / f"{req.project_id}_canvas_translated.png"
        full_canvas.save(canvas_path, "PNG")
        exported_files.append(str(canvas_path.name))
    except Exception as e:
        logger.exception("全画布合成失败")
        failed_layers.append({"layer": "canvas", "reason": f"全画布合成失败: {str(e)}"})
    
    psd.close()
    
    return ReplaceResult(
        project_id=req.project_id,
        psd_filename=req.psd_filename,
        total_layers=len(texts),
        replaced_layers=replaced_count,
        failed_layers=failed_layers,
        collision_adjustments=collision_results,
        exported_files=exported_files,
    )


@router.post("/preview")
async def preview_replacement(req: ReplaceRequest):
    """
    预览模式：只返回第一个文本图层的替换预览（Base64 PNG），不保存
    """
    psd_path = UPLOAD_DIR / req.psd_filename
    if not psd_path.exists():
        raise HTTPException(status_code=404, detail=f"PSD 文件不存在: {req.psd_filename}")
    
    parsed = parse_psd(psd_path)
    texts = parsed.get("texts", [])
    if not texts:
        raise HTTPException(status_code=400, detail="未找到文本图层")
    
    sheet = get_sheet(req.project_id)
    if not sheet:
        raise HTTPException(status_code=400, detail="未加载对照表")
    
    matched = match_texts(req.project_id, [t["text"] for t in texts])
    
    # 取第一个有匹配译文的文本图层做预览
    for t_dict in texts:
        translated = matched.get(t_dict["text"])
        if not translated:
            continue
        
        try:
            psd = PSDImage.open(psd_path)
            # 找到对应图层
            target_layer = None
            for layer in psd:
                if layer.layer_id == t_dict["layer_id"]:
                    target_layer = layer
                    break
                # 递归搜索
                def find_layer(l):
                    if id(l) == t_dict["layer_id"]:
                        return l
                    if hasattr(l, '__iter__'):
                        for c in l:
                            r = find_layer(c)
                            if r:
                                return r
                    return None
                if not target_layer:
                    target_layer = find_layer(layer)
            
            if target_layer and hasattr(target_layer, 'topil'):
                img = target_layer.topil()
                if img:
                    if img.mode != 'RGBA':
                        img = img.convert('RGBA')
                    
                    style = t_dict["style"]
                    x, y, w, h = t_dict["bbox"]
                    
                    new_img = render_text_on_layer(
                        layer_image=img,
                        text=translated,
                        bbox=(x, y, w, h),
                        font_name=style.get("font", "Arial"),
                        font_size=style.get("size", 12.0),
                        color=tuple(style.get("color", [0,0,0,255])),
                        stroke_color=tuple(style["stroke_color"]) if style.get("stroke_color") else None,
                        stroke_width=style.get("stroke_size", 0.0),
                        preserve_background=True,
                    )
                    
                    # Base64 编码
                    buf = io.BytesIO()
                    new_img.save(buf, format="PNG")
                    b64 = base64.b64encode(buf.getvalue()).decode()
                    
                    psd.close()
                    return {
                        "layer_name": t_dict["layer_name"],
                        "original": t_dict["text"],
                        "translated": translated,
                        "preview_base64": f"data:image/png;base64,{b64}",
                    }
            
            psd.close()
        except Exception as e:
            logger.exception("预览生成失败")
            raise HTTPException(status_code=500, detail=f"预览生成失败: {str(e)}")
    
    raise HTTPException(status_code=400, detail="没有匹配到可预览的文本图层")
