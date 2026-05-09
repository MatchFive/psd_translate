from dataclasses import dataclass, field
from typing import Dict, List, Optional
from pathlib import Path
import csv
import json

@dataclass
class TranslationSheet:
    project_id: str
    mappings: Dict[str, str] = field(default_factory=dict)  # 原文 -> 译文
    unmatched: List[str] = field(default_factory=list)      # 未匹配到的原文
    
    def get_translation(self, original: str) -> Optional[str]:
        return self.mappings.get(original.strip())
    
    def add_mapping(self, original: str, translated: str):
        self.mappings[original.strip()] = translated.strip()
    
    def to_dict(self) -> dict:
        return {
            "project_id": self.project_id,
            "mappings": self.mappings,
            "unmatched": self.unmatched,
            "total": len(self.mappings),
        }

# 内存存储，后续可替换为 SQLite
_sheet_store: Dict[str, TranslationSheet] = {}


def load_sheet_from_csv(project_id: str, file_path: Path, source_col: str = "原文", target_col: str = "译文") -> TranslationSheet:
    """从 CSV 加载翻译对照表，自动检测编码（UTF-8 / GBK / GB2312 / GB18030）"""
    sheet = TranslationSheet(project_id=project_id)
    
    encodings = ["utf-8-sig", "utf-8", "gbk", "gb2312", "gb18030"]
    f = None
    last_err = None
    for enc in encodings:
        try:
            f = open(file_path, "r", encoding=enc, newline="")
            # 尝试读取第一行验证编码是否正确
            f.readline()
            f.seek(0)
            break
        except (UnicodeDecodeError, UnicodeError) as e:
            last_err = e
            if f:
                f.close()
            continue
    else:
        raise last_err or UnicodeDecodeError(f"无法解码文件: {file_path}")
    
    with f:
        reader = csv.DictReader(f)
        for row in reader:
            src = row.get(source_col, "").strip()
            tgt = row.get(target_col, "").strip()
            if src and tgt:
                sheet.add_mapping(src, tgt)
    
    _sheet_store[project_id] = sheet
    return sheet


def load_sheet_from_excel(project_id: str, file_path: Path, source_col: str = "原文", target_col: str = "译文") -> TranslationSheet:
    """从 Excel 加载翻译对照表（需要 openpyxl）"""
    try:
        import openpyxl
    except ImportError:
        raise ImportError("请先安装 openpyxl: pip install openpyxl")
    
    sheet = TranslationSheet(project_id=project_id)
    wb = openpyxl.load_workbook(file_path)
    ws = wb.active
    
    # 找列头
    headers = [cell.value for cell in ws[1]]
    try:
        src_idx = headers.index(source_col)
        tgt_idx = headers.index(target_col)
    except ValueError:
        # 默认第1列原文，第2列译文
        src_idx, tgt_idx = 0, 1
    
    for row in ws.iter_rows(min_row=2, values_only=True):
        src = str(row[src_idx] or "").strip()
        tgt = str(row[tgt_idx] or "").strip()
        if src and tgt:
            sheet.add_mapping(src, tgt)
    
    _sheet_store[project_id] = sheet
    return sheet


def get_sheet(project_id: str) -> Optional[TranslationSheet]:
    return _sheet_store.get(project_id)


def match_texts(project_id: str, texts: List[str]) -> Dict[str, str]:
    """
    用对照表匹配文本列表，返回 {原文: 译文}
    未匹配的原文记录在 sheet.unmatched 中
    """
    sheet = _sheet_store.get(project_id)
    if not sheet:
        raise ValueError(f"项目 {project_id} 没有加载对照表")
    
    results = {}
    unmatched = []
    
    for text in texts:
        text = text.strip()
        translation = sheet.get_translation(text)
        if translation:
            results[text] = translation
        else:
            unmatched.append(text)
    
    sheet.unmatched = unmatched
    return results


def save_sheet(project_id: str, file_path: Path):
    """保存对照表到 JSON（持久化）"""
    sheet = _sheet_store.get(project_id)
    if not sheet:
        return
    
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(sheet.mappings, f, ensure_ascii=False, indent=2)


def load_sheet_from_json(project_id: str, file_path: Path) -> TranslationSheet:
    """从 JSON 加载对照表"""
    sheet = TranslationSheet(project_id=project_id)
    
    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)
        for k, v in data.items():
            sheet.add_mapping(k, v)
    
    _sheet_store[project_id] = sheet
    return sheet
