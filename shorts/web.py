"""The web page and the few addresses it uses."""

import logging
import tempfile
import uuid
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .captions import split_words
from .render import AUDIO_FORMATS, THEMES, RenderError, render_video

MAX_TEXT = 600
MAX_AUDIO = 20_000_000
PAGE = Path(__file__).parent / "static" / "index.html"


@dataclass
class Job:
    folder: Path
    progress: int = 0
    status: str = "working"
    error: str = ""

    @property
    def video(self) -> Path:
        return self.folder / "video.mp4"


jobs: dict[str, Job] = {}
# Rendering loads the processor heavily, so videos are made one at a time.
worker = ThreadPoolExecutor(max_workers=1)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    with tempfile.TemporaryDirectory(prefix="shorts-", ignore_cleanup_errors=True) as folder:
        app.state.folder = Path(folder)
        yield
        jobs.clear()


app = FastAPI(title="Shorts Maker", lifespan=lifespan)


def run(job: Job, text: str, theme: str, audio: Path | None) -> None:
    def on_progress(share: float) -> None:
        job.progress = int(share * 100)

    try:
        render_video(text, THEMES[theme], job.video, audio, on_progress)
        job.status = "ready"
    except RenderError as error:
        job.status, job.error = "failed", str(error)
    except Exception:
        logging.exception("Rendering failed")
        job.status, job.error = "failed", "Сталася помилка під час створення відео"


def find_job(job_id: str) -> Job:
    if job_id not in jobs:
        raise HTTPException(404, "Відео не знайдено")
    return jobs[job_id]


@app.get("/", include_in_schema=False)
def page() -> FileResponse:
    return FileResponse(PAGE)


@app.get("/themes")
def themes() -> dict:
    return THEMES


@app.post("/videos", status_code=202)
def create_video(
    text: Annotated[str, Form()],
    theme: Annotated[str, Form()] = "sunset",
    audio: UploadFile | None = None,
) -> dict[str, str]:
    if len(text) > MAX_TEXT:
        raise HTTPException(400, f"Текст довший за {MAX_TEXT} символів")
    if not split_words(text):
        raise HTTPException(400, "Напишіть хоча б одне слово")
    if theme not in THEMES:
        raise HTTPException(400, "Такого стилю немає")

    suffix, sound = "", b""
    if audio:
        suffix = Path(audio.filename or "").suffix.lower()
        if suffix not in AUDIO_FORMATS:
            raise HTTPException(400, "Підходить лише звук MP3, WAV, M4A або OGG")
        sound = audio.file.read(MAX_AUDIO + 1)
        if len(sound) > MAX_AUDIO:
            raise HTTPException(400, "Звуковий файл більший за 20 МБ")

    job_id = uuid.uuid4().hex
    job = Job(app.state.folder / job_id)
    job.folder.mkdir()
    audio_path = None
    if audio:
        audio_path = job.folder / f"audio{suffix}"
        audio_path.write_bytes(sound)
    jobs[job_id] = job
    worker.submit(run, job, text, theme, audio_path)
    return {"id": job_id}


@app.get("/videos/{job_id}")
def video_status(job_id: str) -> dict:
    job = find_job(job_id)
    return {"status": job.status, "progress": job.progress, "error": job.error}


@app.get("/videos/{job_id}/file")
def video_file(job_id: str) -> FileResponse:
    job = find_job(job_id)
    if job.status != "ready":
        raise HTTPException(409, "Відео ще не готове")
    return FileResponse(job.video, media_type="video/mp4", content_disposition_type="inline")
