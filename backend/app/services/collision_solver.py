from dataclasses import dataclass
from typing import List, Tuple, Dict, Optional
import logging

logger = logging.getLogger(__name__)

@dataclass
class TextBox:
    layer_id: int
    layer_name: str
    text: str
    x: int
    y: int
    width: int
    height: int
    font_size: float
    min_font_size: float = 8.0
    max_font_size: float = 72.0
    
    def to_bbox(self) -> Tuple[int, int, int, int]:
        return (self.x, self.y, self.width, self.height)
    
    def overlaps(self, other: 'TextBox') -> bool:
        """检测两个边界框是否重叠"""
        return not (
            self.x + self.width <= other.x or
            other.x + other.width <= self.x or
            self.y + self.height <= other.y or
            other.y + other.height <= self.y
        )
    
    def intersection_area(self, other: 'TextBox') -> int:
        """计算重叠面积"""
        if not self.overlaps(other):
            return 0
        x_left = max(self.x, other.x)
        y_top = max(self.y, other.y)
        x_right = min(self.x + self.width, other.x + other.width)
        y_bottom = min(self.y + self.height, other.y + other.height)
        return (x_right - x_left) * (y_bottom - y_top)


def detect_collisions(text_boxes: List[TextBox]) -> List[Tuple[int, int]]:
    """
    检测所有文本框之间的碰撞
    Returns: [(layer_id_a, layer_id_b), ...]
    """
    collisions = []
    for i in range(len(text_boxes)):
        for j in range(i + 1, len(text_boxes)):
            if text_boxes[i].overlaps(text_boxes[j]):
                collisions.append((text_boxes[i].layer_id, text_boxes[j].layer_id))
    return collisions


def shrink_font_to_fit(box: TextBox, all_boxes: List[TextBox]) -> float:
    """
    尝试缩小字号使文本框不与任何其他框重叠
    Returns: 最终字号（-1 表示无法解决）
    """
    current_size = box.font_size
    other_boxes = [b for b in all_boxes if b.layer_id != box.layer_id]
    
    # 估算：字号缩小一半，宽高约缩小为 70%
    # 更精确的做法是逐次渲染测量，但这里先用估算加速
    while current_size >= box.min_font_size:
        # 估算新尺寸：宽高与字号大致成正比
        scale = current_size / box.font_size
        new_width = int(box.width * scale)
        new_height = int(box.height * scale)
        
        # 保持中心点不变
        cx = box.x + box.width // 2
        cy = box.y + box.height // 2
        new_x = cx - new_width // 2
        new_y = cy - new_height // 2
        
        test_box = TextBox(
            layer_id=box.layer_id,
            layer_name=box.layer_name,
            text=box.text,
            x=new_x,
            y=new_y,
            width=new_width,
            height=new_height,
            font_size=current_size,
        )
        
        has_collision = any(test_box.overlaps(b) for b in other_boxes)
        if not has_collision:
            return current_size
        
        current_size -= 1.0
    
    return -1  # 无法通过缩小字号解决


def try_nudge(box: TextBox, all_boxes: List[TextBox], max_nudge: int = 20) -> Optional[Tuple[int, int]]:
    """
    尝试微移位置解决碰撞
    优先方向：保持垂直居中，左右微调
    Returns: (new_x, new_y) 或 None
    """
    other_boxes = [b for b in all_boxes if b.layer_id != box.layer_id]
    
    # 尝试方向向量：右、左、下、上
    directions = [(1, 0), (-1, 0), (0, 1), (0, -1)]
    
    for dx, dy in directions:
        for dist in range(2, max_nudge + 1, 2):
            test_box = TextBox(
                layer_id=box.layer_id,
                layer_name=box.layer_name,
                text=box.text,
                x=box.x + dx * dist,
                y=box.y + dy * dist,
                width=box.width,
                height=box.height,
                font_size=box.font_size,
            )
            
            has_collision = any(test_box.overlaps(b) for b in other_boxes)
            if not has_collision:
                return (test_box.x, test_box.y)
    
    return None


def solve_collisions(text_boxes: List[TextBox]) -> Dict[int, Dict]:
    """
    主求解器：自动解决所有碰撞
    
    Returns:
        {
            layer_id: {
                "resolved": bool,
                "new_font_size": float,
                "new_x": int,
                "new_y": int,
                "method": "shrink" | "nudge" | "unresolved",
                "reason": str,
            }
        }
    """
    results = {}
    boxes = list(text_boxes)  # 复制
    
    # 迭代解决，直到无碰撞或无法继续
    max_iterations = len(boxes) * 3
    for iteration in range(max_iterations):
        collisions = detect_collisions(boxes)
        if not collisions:
            break
        
        # 选择参与碰撞最多的框先处理
        collision_count = {}
        for a, b in collisions:
            collision_count[a] = collision_count.get(a, 0) + 1
            collision_count[b] = collision_count.get(b, 0) + 1
        
        target_id = max(collision_count.keys(), key=lambda k: collision_count[k])
        target_box = next(b for b in boxes if b.layer_id == target_id)
        
        # 策略1：缩小字号
        new_size = shrink_font_to_fit(target_box, boxes)
        if new_size > 0:
            scale = new_size / target_box.font_size
            new_width = int(target_box.width * scale)
            new_height = int(target_box.height * scale)
            cx = target_box.x + target_box.width // 2
            cy = target_box.y + target_box.height // 2
            
            # 更新
            for i, b in enumerate(boxes):
                if b.layer_id == target_id:
                    boxes[i] = TextBox(
                        layer_id=b.layer_id,
                        layer_name=b.layer_name,
                        text=b.text,
                        x=cx - new_width // 2,
                        y=cy - new_height // 2,
                        width=new_width,
                        height=new_height,
                        font_size=new_size,
                    )
                    results[target_id] = {
                        "resolved": True,
                        "new_font_size": new_size,
                        "new_x": cx - new_width // 2,
                        "new_y": cy - new_height // 2,
                        "method": "shrink",
                        "reason": f"字号从 {target_box.font_size} 缩小到 {new_size}",
                    }
                    break
            continue
        
        # 策略2：微移位置
        new_pos = try_nudge(target_box, boxes)
        if new_pos:
            nx, ny = new_pos
            for i, b in enumerate(boxes):
                if b.layer_id == target_id:
                    boxes[i] = TextBox(
                        layer_id=b.layer_id,
                        layer_name=b.layer_name,
                        text=b.text,
                        x=nx,
                        y=ny,
                        width=b.width,
                        height=b.height,
                        font_size=b.font_size,
                    )
                    results[target_id] = {
                        "resolved": True,
                        "new_font_size": b.font_size,
                        "new_x": nx,
                        "new_y": ny,
                        "method": "nudge",
                        "reason": f"位置微调 ({target_box.x},{target_box.y}) -> ({nx},{ny})",
                    }
                    break
            continue
        
        # 策略3：无法解决
        results[target_id] = {
            "resolved": False,
            "new_font_size": target_box.font_size,
            "new_x": target_box.x,
            "new_y": target_box.y,
            "method": "unresolved",
            "reason": "缩小字号到最小值且无法通过微移解决",
        }
        logger.warning(f"图层 {target_box.layer_name} (id={target_id}) 碰撞无法自动解决")
        
        # 从列表中移除，避免死循环
        boxes = [b for b in boxes if b.layer_id != target_id]
    
    # 记录未碰撞的框（无变化）
    for box in text_boxes:
        if box.layer_id not in results:
            results[box.layer_id] = {
                "resolved": True,
                "new_font_size": box.font_size,
                "new_x": box.x,
                "new_y": box.y,
                "method": "none",
                "reason": "无碰撞",
            }
    
    return results
