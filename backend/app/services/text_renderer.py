from PIL import Image, ImageDraw
from typing import Tuple, Optional, List
import logging
import cairo
import numpy as np

logger = logging.getLogger(__name__)

# 系统字体回退路径
_FONT_FALLBACKS = [
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",  # 文泉驿
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]


def _find_font_file(font_name: str) -> Optional[str]:
    """按名称查找字体文件路径"""
    candidates = [
        font_name,
        font_name.replace(" ", ""),
        font_name.replace(" ", "-"),
        font_name.lower(),
    ]
    
    for name in candidates:
        for path in [
            f"/usr/share/fonts/truetype/{name}.ttf",
            f"/usr/share/fonts/truetype/{name}.ttc",
            f"/usr/share/fonts/opentype/{name}.otf",
            f"/usr/local/share/fonts/{name}.ttf",
        ]:
            import os
            if os.path.exists(path):
                return path
    
    for path in _FONT_FALLBACKS:
        import os
        if os.path.exists(path):
            return path
    
    return None


def _cairo_surface_to_pil(surface: cairo.ImageSurface) -> Image.Image:
    """将 Cairo ARGB32 surface 转为 PIL RGBA Image"""
    width = surface.get_width()
    height = surface.get_height()
    arr = np.frombuffer(surface.get_data(), np.uint8).copy()
    arr = arr.reshape((height, width, 4))
    # ARGB -> RGBA
    arr = arr[:, :, [2, 1, 0, 3]]
    return Image.fromarray(arr, 'RGBA')


def _cairo_color(rgba: Tuple[int, int, int, int]) -> Tuple[float, float, float, float]:
    """将 0-255 RGBA 转为 Cairo 0.0-1.0"""
    return tuple(c / 255.0 for c in rgba)


def render_text(
    text: str,
    font_name: str = "Arial",
    font_size: float = 12.0,
    color: Tuple[int, int, int, int] = (0, 0, 0, 255),
    stroke_color: Optional[Tuple[int, int, int, int]] = None,
    stroke_width: float = 0.0,
    bg_color: Optional[Tuple[int, int, int, int]] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
    align: str = "center",
) -> Image.Image:
    """
    使用 Cairo 渲染文本为透明 PNG
    
    相比 Pillow：
    - 更好的抗锯齿（亚像素）
    - 更精确的字距
    - 描边通过 text_path + stroke 实现，质量更高
    """
    font_path = _find_font_file(font_name)
    if font_path:
        try:
            face = cairo.FontFace.create_for_toy(
                cairo.TOY_FONT_TYPE_OT,
                cairo.FONT_SLANT_NORMAL,
                cairo.FONT_WEIGHT_NORMAL
            )
        except Exception:
            face = None
    else:
        face = None
    
    # 先用临时 surface 测量文本尺寸
    temp_surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1)
    temp_ctx = cairo.Context(temp_surface)
    temp_ctx.set_font_size(font_size)
    
    if font_path:
        try:
            temp_ctx.select_font_face(font_name, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        except Exception:
            pass
    
    # 测量
    lines = text.split("\n")
    max_line_width = 0
    total_height = 0
    line_extents = []
    
    for line in lines:
        extents = temp_ctx.text_extents(line)
        line_w = extents.x_advance
        line_h = extents.height
        max_line_width = max(max_line_width, line_w)
        line_extents.append((line_w, line_h))
        total_height += line_h
    
    # padding
    padding = max(4, int(stroke_width * 2) + 2)
    img_width = width or int(max_line_width + padding * 2)
    img_height = height or int(total_height + padding * 2)
    
    # 创建 Cairo surface
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, img_width, img_height)
    ctx = cairo.Context(surface)
    
    # 背景
    if bg_color:
        ctx.set_source_rgba(*_cairo_color(bg_color))
        ctx.paint()
    else:
        ctx.set_operator(cairo.OPERATOR_CLEAR)
        ctx.paint()
        ctx.set_operator(cairo.OPERATOR_OVER)
    
    # 字体设置
    ctx.set_font_size(font_size)
    if font_path:
        try:
            ctx.select_font_face(font_name, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        except Exception:
            pass
    
    # 逐行绘制
    start_y = (img_height - total_height) // 2
    current_y = start_y
    
    for i, line in enumerate(lines):
        line_w, line_h = line_extents[i]
        
        if align == "center":
            start_x = (img_width - line_w) // 2
        elif align == "right":
            start_x = img_width - line_w - padding
        else:
            start_x = padding
        
        # 绘制描边
        if stroke_width > 0 and stroke_color:
            ctx.move_to(start_x, current_y + font_size * 0.8)
            ctx.text_path(line)
            ctx.set_source_rgba(*_cairo_color(stroke_color))
            ctx.set_line_width(stroke_width)
            ctx.set_line_join(cairo.LINE_JOIN_ROUND)
            ctx.stroke_preserve()
        
        # 绘制填充
        ctx.set_source_rgba(*_cairo_color(color))
        if stroke_width > 0 and stroke_color:
            ctx.fill()
        else:
            ctx.move_to(start_x, current_y + font_size * 0.8)
            ctx.show_text(line)
        
        current_y += line_h
    
    return _cairo_surface_to_pil(surface)


def render_text_on_layer(
    layer_image: Image.Image,
    text: str,
    bbox: Tuple[int, int, int, int],
    font_name: str = "Arial",
    font_size: float = 12.0,
    color: Tuple[int, int, int, int] = (0, 0, 0, 255),
    stroke_color: Optional[Tuple[int, int, int, int]] = None,
    stroke_width: float = 0.0,
    preserve_background: bool = True,
) -> Image.Image:
    """
    在现有图层上渲染文本（替换旧文本）
    """
    x, y, w, h = bbox
    
    if preserve_background:
        text_img = render_text(
            text=text,
            font_name=font_name,
            font_size=font_size,
            color=color,
            stroke_color=stroke_color,
            stroke_width=stroke_width,
            width=w,
            height=h,
            align="center",
        )
        result = layer_image.copy()
        result.paste(text_img, (x, y), text_img)
        return result
    else:
        return render_text(
            text=text,
            font_name=font_name,
            font_size=font_size,
            color=color,
            stroke_color=stroke_color,
            stroke_width=stroke_width,
            width=w,
            height=h,
            align="center",
        )


def auto_fit_text(
    text: str,
    font_name: str,
    max_width: int,
    max_height: int,
    initial_size: float = 24.0,
    min_size: float = 8.0,
    color: Tuple[int, int, int, int] = (0, 0, 0, 255),
    stroke_color: Optional[Tuple[int, int, int, int]] = None,
    stroke_width: float = 0.0,
) -> Tuple[Image.Image, float]:
    """
    自动调整字号使文本适应指定区域
    """
    size = initial_size
    
    while size >= min_size:
        try:
            img = render_text(
                text=text,
                font_name=font_name,
                font_size=size,
                color=color,
                stroke_color=stroke_color,
                stroke_width=stroke_width,
                width=max_width,
                height=max_height,
                align="center",
            )
            
            # 用 Cairo 测量是否溢出
            temp_surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1)
            temp_ctx = cairo.Context(temp_surface)
            temp_ctx.set_font_size(size)
            try:
                temp_ctx.select_font_face(font_name, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            except Exception:
                pass
            
            extents = temp_ctx.text_extents(text)
            text_w = extents.x_advance
            text_h = extents.height
            
            if text_w <= max_width and text_h <= max_height:
                return img, size
        except Exception as e:
            logger.warning(f"字号 {size} 渲染失败: {e}")
        
        size -= 1.0
    
    logger.warning(f"文本 '{text}' 无法在 {max_width}x{max_height} 内显示，使用最小字号")
    img = render_text(
        text=text,
        font_name=font_name,
        font_size=min_size,
        color=color,
        stroke_color=stroke_color,
        stroke_width=stroke_width,
        width=max_width,
        height=max_height,
        align="center",
    )
    return img, min_size


def clear_text_region(img: Image.Image, bbox: Tuple[int, int, int, int], padding: int = 2) -> Image.Image:
    """
    清除文本区域：用周围像素的平均色填充文本 bbox 区域
    """
    x, y, w, h = bbox
    img_w, img_h = img.size
    
    x1 = max(0, x - padding)
    y1 = max(0, y - padding)
    x2 = min(img_w, x + w + padding)
    y2 = min(img_h, y + h + padding)
    
    if x2 <= x1 or y2 <= y1:
        return img
    
    result = img.copy()
    
    sample_pixels = []
    
    if y1 > 0:
        for px in range(x1, x2):
            sample_pixels.append(img.getpixel((px, y1 - 1)))
    if y2 < img_h:
        for px in range(x1, x2):
            sample_pixels.append(img.getpixel((px, y2)))
    if x1 > 0:
        for py in range(y1, y2):
            sample_pixels.append(img.getpixel((x1 - 1, py)))
    if x2 < img_w:
        for py in range(y1, y2):
            sample_pixels.append(img.getpixel((x2, py)))
    
    if sample_pixels:
        r = sum(p[0] for p in sample_pixels) // len(sample_pixels)
        g = sum(p[1] for p in sample_pixels) // len(sample_pixels)
        b = sum(p[2] for p in sample_pixels) // len(sample_pixels)
        a = sum(p[3] for p in sample_pixels) // len(sample_pixels) if len(sample_pixels[0]) > 3 else 255
    else:
        r, g, b, a = 0, 0, 0, 0
    
    draw = ImageDraw.Draw(result)
    draw.rectangle([x1, y1, x2 - 1, y2 - 1], fill=(r, g, b, a))
    
    return result
