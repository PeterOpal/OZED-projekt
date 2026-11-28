from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import settings
from app.db import init_db
from app.routers import documents, health


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    yield


app = FastAPI(title="OZED", version="0.1.0", lifespan=lifespan)

app.include_router(health.router)
app.include_router(documents.router)
