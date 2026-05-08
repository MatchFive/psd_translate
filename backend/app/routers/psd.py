from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Dict, Any
import logging

from app.services.psd_parser import parse_psd

router = APIRouter(prefix="/psd", tags=["PSD"])
logger = logging.getLogger(__name__)


class ParseResponse(BaseModel):
    file: str
    width: int
    height: int
    mode: str
    texts: List[Dict[str, Any]]
    rasterized_candidates: List[Dict[str, Any]]
    text_count: int
    rasterized_count: int


@router.post("/parse/{filename}")
async def parse_psd_file(filename: str):
    """解析已上传的 PSD 文件"""
    from pathlib import Path
    upload_dir = Path(__file__).resolve().parent.parent.parent.parent / "uploads"
    file_path = upload_dir / filename
    
    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"文件不存在: {filename}")
    
    try:
        result = parse_psd(file_path)
        return ParseResponse(
            file=result["file"],
            width=result["width"],
            height=result["height"],
            mode=result["mode"],
            texts=result["texts"],
            rasterized_candidates=result["rasterized_candidates"],
            text_count=result["text_count"],
            rasterized_count=result["rasterized_count"],
        )
    except Exception as e:
        logger.exception("PSD 解析失败")
        raise HTTPException(status_code=500, detail=f"解析失败: {str(e)}")


@router.get("/layers/{filename}")
async def get_layers(filename: str):
    """获取 PSD 完整图层树"""
    from pathlib import Path
    upload_dir = Path(__file__).resolve().parent.parent.parent.parent / "uploads"
    file_path = upload_dir / filename
    
    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"文件不存在: {filename}")
    
    try:
        result = parse_psd(file_path)
        return {"layers": result["layers"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"解析失败: {str(e)}")
