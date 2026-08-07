"""jzjazz GeoTIFF Viewer — FastAPI application."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from geotiff_service import pixel_to_geo, read_geotiff_metadata, render_preview

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
UPLOAD_DIR = ROOT / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

# In-memory session registry: session_id -> file path
SESSIONS: dict[str, Path] = {}

app = FastAPI(
    title="jzjazz GeoTIFF Viewer",
    description="打开 GeoTIFF，读取地理信息头文件，浏览影像",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _get_path(session_id: str) -> Path:
    path = SESSIONS.get(session_id)
    if path is None or not path.exists():
        raise HTTPException(status_code=404, detail="会话不存在或文件已失效，请重新打开影像")
    return path


@app.get("/api/health")
def health():
    return {"ok": True, "app": "jzjazz GeoTIFF Viewer"}


@app.post("/api/open")
async def open_geotiff(file: UploadFile = File(...)):
    name = file.filename or "upload.tif"
    lower = name.lower()
    if not lower.endswith((".tif", ".tiff", ".geotiff")):
        raise HTTPException(status_code=400, detail="请上传 .tif / .tiff / .geotiff 文件")

    session_id = uuid.uuid4().hex
    dest = UPLOAD_DIR / f"{session_id}_{Path(name).name}"
    try:
        with dest.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        meta = read_geotiff_metadata(dest)
    except Exception as exc:
        if dest.exists():
            dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"无法读取 GeoTIFF: {exc}") from exc

    SESSIONS[session_id] = dest
    return {"session_id": session_id, "metadata": meta}


@app.get("/api/sample")
def open_sample():
    sample = ROOT / "samples" / "sample.tif"
    if not sample.exists():
        raise HTTPException(status_code=404, detail="示例影像不存在，请先生成 samples/sample.tif")
    session_id = uuid.uuid4().hex
    dest = UPLOAD_DIR / f"{session_id}_sample.tif"
    shutil.copy2(sample, dest)
    try:
        meta = read_geotiff_metadata(dest)
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"无法读取示例影像: {exc}") from exc
    SESSIONS[session_id] = dest
    return {"session_id": session_id, "metadata": meta}


@app.get("/api/{session_id}/metadata")
def get_metadata(session_id: str):
    return read_geotiff_metadata(_get_path(session_id))


@app.get("/api/{session_id}/preview")
def get_preview(
    session_id: str,
    max_size: int = Query(2048, ge=256, le=4096),
    bands: str | None = Query(None, description="逗号分隔波段号，如 1,2,3"),
):
    path = _get_path(session_id)
    band_list = None
    if bands:
        try:
            band_list = [int(x.strip()) for x in bands.split(",") if x.strip()]
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="波段参数无效") from exc
    try:
        png = render_preview(path, max_size=max_size, bands=band_list)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"预览生成失败: {exc}") from exc
    return Response(content=png, media_type="image/png")


@app.get("/api/{session_id}/geo")
def get_geo(
    session_id: str,
    col: float = Query(...),
    row: float = Query(...),
):
    try:
        return pixel_to_geo(_get_path(session_id), col, row)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/{session_id}")
def close_session(session_id: str):
    path = SESSIONS.pop(session_id, None)
    if path and path.exists():
        path.unlink(missing_ok=True)
    return {"closed": True}


# Static frontend last so API routes take precedence
if FRONTEND.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND), html=True), name="frontend")


def create_app() -> FastAPI:
    return app
