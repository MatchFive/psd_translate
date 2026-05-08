from PIL import Image, ImageDraw, ImageFont
from typing import Tuple, Optional, List
import logging
import os

logger = logging.getLogger(__name__)

# 系统字体回退路径
_FONT_FALLBACKS = [
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",  # 文泉驿
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]


def find_font(font_name: str, size: float) -> ImageFont.FreeTypeFont:
    """
    按名称查找字体，找不到时回退到系统可用字体
    """
    candidates = [
        font_name,
        font_name.replace(" ", ""),
        font_name.replace(" ", "-"),
        font_name.lower(),
    ]
    
    # 尝试各种路径
    for name in candidates:
        try:
            return ImageFont.truetype(name, int(size))
        except Exception:
            pass
        
        # 常见系统路径
        for path in [
            f"/usr/share/fonts/truetype/{name}.ttf",
            f"/usr/share/fonts/truetype/{name}.ttc",
            f"/usr/share/fonts/opentype/{name}.otf",
            f"/usr/local/share/fonts/{name}.ttf",
        ]:
            try:
                return ImageFont.truetype(path, int(size))
            except Exception:
                pass
    
    # 回退到系统默认
    for path in _FONT_FALLBACKS:
        try:
            return ImageFont.truetype(path, int(size))
        except Exception:
            pass
    
    # 最终回退
    logger.warning(f"字体 '{font_name}' 未找到，使用默认字体")
    return ImageFont.load_default()


def hex_to_rgba(hex_color: str) -> Tuple[int, int, int, int]:
    """将十六进制颜色转为 RGBA"""
    hex_color = hex_color.lstrip("#")
    if len(hex_color) == 6:
        return (
            int(hex_color[0:2], 16),
            int(hex_color[2:4], 16),
            int(hex_color[4:6], 16),
            255,
        )
    elif len(hex_color) == 8:
        return (
            int(hex_color[0:2], 16),
            int(hex_color[2:4], 16),
            int(hex_color[4:6], 16),
            int(hex_color[6:8], 16),
        )
    return (0, 0, 0, 255)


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
    渲染文本为透明 PNG
    
    Args:
        text: 要渲染的文本
        font_name: 字体名称
        font_size: 字号
        color: 文本颜色 RGBA
        stroke_color: 描边颜色
        stroke_width: 描边宽度
        bg_color: 背景色（None=透明）
        width: 固定宽度（None=自动）
        height: 固定高度（None=自动）
        align: 对齐方式 left/center/right
    
    Returns:
        PIL Image (RGBA)
    """
    font = find_font(font_name, font_size)
    
    # 计算文本尺寸
    dummy = Image.new("RGBA", (1, 1))
    draw = ImageDraw.Draw(dummy)
    
    # 多行文本处理
    lines = text.split("\n")
    max_line_width = 0
    total_height = 0
    line_heights = []
    
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font, stroke_width=int(stroke_width))
        lw = bbox[2] - bbox[0]
        lh = bbox[3] - bbox[1]
        max_line_width = max(max_line_width, lw)
        line_heights.append(lh)
        total_height += lh
    
    # 加 padding
    padding = max(4, int(stroke_width * 2) + 2)
    img_width = width or (max_line_width + padding * 2)
    img_height = height or (total_height + padding * 2)
    
    # 创建画布
    img = Image.new("RGBA", (img_width, img_height), bg_color or (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    
    # 计算起始 Y（垂直居中）
    start_y = (img_height - total_height) // 2
    
    # 逐行绘制
    current_y = start_y
    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=font, stroke_width=int(stroke_width))
        line_width = bbox[2] - bbox[0]
        
        # 水平对齐
        if align == "center":
            start_x = (img_width - line_width) // 2
        elif align == "right":
            start_x = img_width - line_width - padding
        else:
            start_x = padding
        
        # 绘制描边
        if stroke_width > 0 and stroke_color:
            draw.text(
                (start_x, current_y),
                line,
                font=font,
                fill=stroke_color,
                stroke_width=int(stroke_width),
                stroke_fill=stroke_color,
            )
        
        # 绘制文本
        draw.text(
            (start_x, current_y),
            line,
            font=font,
            fill=color,
        )
        
        current_y += line_heights[i]
    
    return img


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
    
    Args:
        layer_image: 原图层图片（RGBA）
        text: 新文本
        bbox: 文本区域 (x, y, w, h)
        preserve_background: True=尝试保留原背景，仅替换文本区域
                           False=透明背景渲染后合成
    
    Returns:
        合成后的图层图片
    """
    x, y, w, h = bbox
    
    if preserve_background:
        # 在原图层指定区域重新渲染文本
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
        
        # 将文本贴到原图层
        result = layer_image.copy()
        result.paste(text_img, (x, y), text_img)
        return result
    else:
        # 透明背景渲染，直接返回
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
    
    Returns:
        (image, final_font_size)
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
            
            # 检查是否溢出
            dummy = Image.new("RGBA", (1, 1))
            draw = ImageDraw.Draw(dummy)
            font = find_font(font_name, size)
            bbox = draw.textbbox((0, 0), text, font=font, stroke_width=int(stroke_width))
            text_w = bbox[2] - bbox[0]
            text_h = bbox[3] - bbox[1]
            
            if text_w <= max_width and text_h <= max_height:
                return img, size
        except Exception as e:
            logger.warning(f"字号 {size} 渲染失败: {e}")
        
        size -= 1.0
    
    # 最小字号也装不下，截断或换行处理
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
