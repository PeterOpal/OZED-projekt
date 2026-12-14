from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.config import BASE_DIR, settings
from app.db import init_db
from app.logging import setup_logging
from app.routers import documents, health, questions, spaces, summaries, web

@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    yield

app = FastAPI(title="OZED", version="0.1.0", lifespan=lifespan)

app.include_router(health.router)
app.include_router(spaces.router)
app.include_router(documents.router)
app.include_router(summaries.router)
app.include_router(questions.router)
app.include_router(web.router)

app.mount("/static", StaticFiles(directory=BASE_DIR / "app" / "static"), name="static")


@app.get("/", include_in_schema=False)
def index():
    return RedirectResponse("/ui")
