from fastapi import APIRouter, UploadFile, File, HTTPException, Form
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
from pathlib import Path
import logging

from app.services.translate_service import (
    load_sheet_from_csv, load_sheet_from_excel, get_sheet, match_texts,
    load_sheet_from_json, save_sheet
)
from app.services.psd_parser import parse_psd

router = APIRouter(prefix="/translate", tags=["Translate"])
logger = logging.getLogger(__name__)

UPLOAD_DIR = Path(__file__).resolve().parent.parent.parent.parent / "uploads"


class SheetUploadResponse(BaseModel):
    project_id: str
    total_mappings: int
    sample: List[Dict[str, str]]


class MatchResponse(BaseModel):
    project_id: str
    psd_filename: str
    total_texts: int
    matched: int
    unmatched: int
    mappings: List[Dict[str, str]]
    unmatched_texts: List[str]


@router.post("/sheet/csv", response_model=SheetUploadResponse)
async def upload_csv(
    project_id: str = Form(...),
    file: UploadFile = File(...),
    source_col: str = Form("原文"),
    target_col: str = Form("译文"),
):
    """上传 CSV 翻译对照表"""
    file_path = UPLOAD_DIR / file.filename
    with open(file_path, "wb") as f:
        f.write(await file.read())
    
    try:
        sheet = load_sheet_from_csv(project_id, file_path, source_col, target_col)
        sample = [{"原文": k, "译文": v} for k, v in list(sheet.mappings.items())[:5]]
        return SheetUploadResponse(
            project_id=project_id,
            total_mappings=len(sheet.mappings),
            sample=sample,
        )
    except Exception as e:
        logger.exception("CSV 加载失败")
        raise HTTPException(status_code=500, detail=f"CSV 加载失败: {str(e)}")


@router.post("/sheet/excel", response_model=SheetUploadResponse)
async def upload_excel(
    project_id: str = Form(...),
    file: UploadFile = File(...),
    source_col: str = Form("原文"),
    target_col: str = Form("译文"),
):
    """上传 Excel 翻译对照表"""
    file_path = UPLOAD_DIR / file.filename
    with open(file_path, "wb") as f:
        f.write(await file.read())
    
    try:
        sheet = load_sheet_from_excel(project_id, file_path, source_col, target_col)
        sample = [{"原文": k, "译文": v} for k, v in list(sheet.mappings.items())[:5]]
        return SheetUploadResponse(
            project_id=project_id,
            total_mappings=len(sheet.mappings),
            sample=sample,
        )
    except ImportError as e:
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        logger.exception("Excel 加载失败")
        raise HTTPException(status_code=500, detail=f"Excel 加载失败: {str(e)}")


@router.get("/sheet/{project_id}")
async def get_translation_sheet(project_id: str, limit: int = 100):
    """查看已加载的对照表"""
    sheet = get_sheet(project_id)
    if not sheet:
        raise HTTPException(status_code=404, detail=f"项目 {project_id} 没有加载对照表")
    
    items = [{"原文": k, "译文": v} for k, v in list(sheet.mappings.items())[:limit]]
    return {
        "project_id": project_id,
        "total": len(sheet.mappings),
        "items": items,
        "unmatched_count": len(sheet.unmatched),
    }


@router.get("/match/{project_id}/{psd_filename}", response_model=MatchResponse)
async def preview_match(project_id: str, psd_filename: str):
    """预览对照表与 PSD 文本的匹配结果"""
    psd_path = UPLOAD_DIR / psd_filename
    if not psd_path.exists():
        raise HTTPException(status_code=404, detail=f"PSD 文件不存在: {psd_filename}")
    
    sheet = get_sheet(project_id)
    if not sheet:
        raise HTTPException(status_code=404, detail=f"项目 {project_id} 没有加载对照表")
    
    try:
        parsed = parse_psd(psd_path)
        texts = [t["text"] for t in parsed.get("texts", [])]
        
        matched = match_texts(project_id, texts)
        unmatched = [t for t in texts if t not in matched]
        
        mappings = [{"原文": k, "译文": v} for k, v in matched.items()]
        
        return MatchResponse(
            project_id=project_id,
            psd_filename=psd_filename,
            total_texts=len(texts),
            matched=len(matched),
            unmatched=len(unmatched),
            mappings=mappings,
            unmatched_texts=unmatched,
        )
    except Exception as e:
        logger.exception("匹配预览失败")
        raise HTTPException(status_code=500, detail=f"匹配预览失败: {str(e)}")


@router.post("/sheet/json/{project_id}")
async def upload_json_sheet(project_id: str, file: UploadFile = File(...)):
    """从 JSON 文件加载对照表"""
    file_path = UPLOAD_DIR / file.filename
    with open(file_path, "wb") as f:
        f.write(await file.read())
    
    try:
        sheet = load_sheet_from_json(project_id, file_path)
        return {"project_id": project_id, "total": len(sheet.mappings)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"JSON 加载失败: {str(e)}")
