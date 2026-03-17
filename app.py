from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
import yt_dlp
import tempfile
import re
from pathlib import Path

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DOWNLOAD_DIR = Path(tempfile.gettempdir()) / "ytvault"
DOWNLOAD_DIR.mkdir(exist_ok=True)


def sanitize_url(url: str) -> str:
    url = url.strip()
    if not re.match(r'^https?://(www\.)?(youtube\.com|youtu\.be)', url):
        raise ValueError("Solo se aceptan URLs de YouTube.")
    return url


def format_filesize(b):
    if not b:
        return "~"
    for u in ['B', 'KB', 'MB', 'GB']:
        if b < 1024:
            return f"{b:.1f} {u}"
        b /= 1024
    return f"{b:.1f} GB"


@app.get("/")
def root():
    return {"status": "ok", "service": "YT Vault API"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/info")
async def get_info(request: dict):
    try:
        url = sanitize_url(request.get("url", ""))
    except ValueError as e:
        return JSONResponse(status_code=400, content={"detail": str(e)})

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:
        return JSONResponse(status_code=400, content={"detail": str(e)})

    target_heights = [144, 240, 360, 480, 720, 1080, 1440, 2160]
    seen = set()
    formats = []

    for fmt in info.get("formats", []):
        h = fmt.get("height")
        if h and h in target_heights and h not in seen and fmt.get("vcodec", "none") != "none":
            seen.add(h)
            formats.append({
                "format_id": fmt["format_id"],
                "height": h,
                "ext": fmt.get("ext", "mp4"),
                "filesize": format_filesize(fmt.get("filesize") or fmt.get("filesize_approx")),
            })

    formats.sort(key=lambda x: x["height"], reverse=True)

    return {
        "id": info.get("id"),
        "title": info.get("title"),
        "duration": info.get("duration"),
        "thumbnail": info.get("thumbnail"),
        "formats": formats,
    }


@app.post("/download")
async def download_video(request: dict):
    try:
        url = sanitize_url(request.get("url", ""))
    except ValueError as e:
        return JSONResponse(status_code=400, content={"detail": str(e)})

    format_id = request.get("format_id", "").strip()
    if not re.match(r'^[a-zA-Z0-9_\-+]+$', format_id):
        return JSONResponse(status_code=400, content={"detail": "format_id inválido."})

    tmp_dir = DOWNLOAD_DIR / format_id[:8]
    tmp_dir.mkdir(exist_ok=True)

    ydl_opts = {
        "format": f"{format_id}+bestaudio/best",
        "outtmpl": str(tmp_dir / "%(title)s.%(ext)s"),
        "merge_output_format": "mp4",
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
    except Exception as e:
        return JSONResponse(status_code=400, content={"detail": str(e)})

    files = list(tmp_dir.glob("*.mp4")) or list(tmp_dir.glob("*"))
    if not files:
        return JSONResponse(status_code=500, content={"detail": "No se encontró el archivo."})

    filepath = files[0]
    return FileResponse(
        path=str(filepath),
        media_type="video/mp4",
        filename=filepath.name,
        headers={"Content-Disposition": f'attachment; filename="{filepath.name}"'}
    )
