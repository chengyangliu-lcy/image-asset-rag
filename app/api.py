from __future__ import annotations

from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import settings
from app.embedder import Embedder
from app.ingest import ingest_directory
from app.milvus_store import MilvusStore


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(5, ge=1, le=100)
    asset_type: Optional[str] = None
    latest_only: bool = True
    score_threshold: Optional[float] = None


class IngestPathRequest(BaseModel):
    input_dir: str
    dry_run: bool = False


app = FastAPI(title="Image Asset RAG", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

settings.ensure_dirs()
app.mount(settings.asset_url_prefix, StaticFiles(directory=str(settings.asset_root)), name="assets")

_embedder: Embedder | None = None
_store: MilvusStore | None = None


def embedder() -> Embedder:
    global _embedder
    if _embedder is None:
        _embedder = Embedder()
    return _embedder


def store() -> MilvusStore:
    global _store
    if _store is None:
        _store = MilvusStore()
        _store.create_collection()
    return _store


@app.get("/health")
def health() -> dict:
    try:
        stats = store().stats()
        return {"status": "ok", "milvus": stats}
    except Exception as exc:
        return {"status": "degraded", "error": f"{type(exc).__name__}: {exc}"}


@app.get("/stats")
def stats() -> dict:
    return store().stats()


@app.post("/search")
def search(request: SearchRequest) -> dict:
    vector = embedder().encode_one(request.query)
    if vector is None:
        raise HTTPException(status_code=400, detail="Query embedding failed")
    results = store().search(
        query_embedding=vector,
        top_k=request.top_k,
        asset_type=request.asset_type,
        latest_only=request.latest_only,
        score_threshold=request.score_threshold,
    )
    return {"results": results}


@app.post("/ingest/path")
def ingest_path(request: IngestPathRequest) -> dict:
    path = Path(request.input_dir)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Input path not found: {path}")
    return ingest_directory(path, dry_run=request.dry_run)


def main() -> None:
    uvicorn.run("app.api:app", host=settings.api_host, port=settings.api_port, reload=False)


if __name__ == "__main__":
    main()
