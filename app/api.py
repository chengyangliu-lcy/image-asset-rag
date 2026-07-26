from __future__ import annotations

from pathlib import Path
import re
from typing import Optional
from urllib.parse import quote, urlsplit

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import settings
from app.embedder import Embedder
from app.ingest import ingest_directory
from app.milvus_store import MilvusStore
from app.retrieval import HybridRetriever


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(5, ge=1, le=100)
    asset_type: Optional[str] = None
    latest_only: bool = True
    score_threshold: Optional[float] = None
    retrieval_mode: Optional[str] = None
    debug: bool = False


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
_retriever: HybridRetriever | None = None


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


def retriever() -> HybridRetriever:
    global _retriever
    if _retriever is None:
        _retriever = HybridRetriever(embedder(), store())
    return _retriever


def public_base_url_from_request(request: Request) -> str:
    host = request.headers.get("host")
    if not host:
        return settings.public_base_url.rstrip("/")
    return f"{request.url.scheme}://{host}".rstrip("/")


def rewrite_result_image_urls(results: list[dict], public_base_url: str) -> list[dict]:
    base = public_base_url.rstrip("/")
    prefix = "/" + settings.asset_url_prefix.strip("/")
    for item in results:
        image_url = item.get("image_url")
        asset_type = item.get("asset_type")
        source_id = item.get("source_id")
        if not image_url or not asset_type or not source_id:
            continue
        filename = Path(urlsplit(str(image_url)).path).name
        if not filename:
            continue
        item["image_url"] = f"{base}{prefix}/{asset_type}/{source_id}/{filename}"
        context = item.get("retrieval_context")
        if context:
            import re
            item["retrieval_context"] = re.sub(
                r"图片预览链接：[^\n]*",
                f"图片预览链接：{item['image_url']}",
                str(context),
            )
    return results


def rewrite_result_sch_urls(results: list[dict], public_base_url: str) -> list[dict]:
    base = public_base_url.rstrip("/")
    prefix = "/" + settings.download_url_prefix.strip("/")
    for item in results:
        if not item.get("sch_url") or not item.get("source_filename"):
            continue
        asset_type = item.get("asset_type")
        source_id = item.get("source_id")
        if not asset_type or not source_id:
            continue
        item["sch_url"] = (
            f"{base}{prefix}/{asset_type}/{source_id}/"
            f"{quote(str(item['source_filename']), safe='')}"
        )
        context = item.get("retrieval_context")
        if context:
            item["retrieval_context"] = re.sub(
                r"原理图下载链接：[^\n]*",
                f"原理图下载链接：{item['sch_url']}",
                str(context),
            )
    return results


@app.get("/downloads/{asset_type}/{source_id}/{filename:path}")
def download_source_file(asset_type: str, source_id: str, filename: str) -> FileResponse:
    root = settings.asset_root.resolve()
    candidate = (root / asset_type / source_id / filename).resolve()
    if candidate.suffix.lower() != ".sch" or root not in candidate.parents or not candidate.is_file():
        raise HTTPException(status_code=404, detail="SCH file not found")
    return FileResponse(
        candidate,
        media_type="application/octet-stream",
        filename=candidate.name,
    )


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
def search(request: SearchRequest, http_request: Request) -> dict:
    mode = (request.retrieval_mode or settings.retrieval_mode).strip().lower()
    diagnostics = None
    query_confidence = 0.0
    if mode == "hybrid":
        try:
            results, diagnostics = retriever().search(
                request.query,
                top_k=request.top_k,
                asset_type=request.asset_type,
                latest_only=request.latest_only,
                score_threshold=request.score_threshold,
                debug=request.debug,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        query_confidence = float((diagnostics or {}).get("query_confidence") or 0.0)
    elif mode == "dense":
        vector = embedder().encode_query(request.query)
        if vector is None:
            raise HTTPException(status_code=400, detail="Query embedding failed")
        results = store().search(
            query_embedding=vector,
            top_k=request.top_k,
            asset_type=request.asset_type,
            latest_only=request.latest_only,
            score_threshold=None,
        )
        query_confidence = (
            float(results[0].get("score") or 0.0) if results else 0.0
        )
        if (
            request.score_threshold is not None
            and query_confidence < request.score_threshold
        ):
            results = []
        if request.debug:
            diagnostics = {
                "mode": "dense",
                "candidate_k": request.top_k,
                "query_confidence": query_confidence,
            }
    else:
        raise HTTPException(
            status_code=400,
            detail="retrieval_mode must be 'dense' or 'hybrid'",
        )
    public_base_url = public_base_url_from_request(http_request)
    rewrite_result_image_urls(results, public_base_url)
    rewrite_result_sch_urls(results, public_base_url)
    for item in results:
        item.pop("metadata_path", None)
        item.pop("source_filename", None)
    response = {
        "results": results,
        "query_confidence": query_confidence,
    }
    if request.debug:
        response["diagnostics"] = diagnostics
    return response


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
