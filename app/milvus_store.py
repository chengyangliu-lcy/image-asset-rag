from __future__ import annotations

import json
from typing import Any

from pymilvus import DataType, MilvusClient

from app.config import settings
from app.models import ImageAsset
from app.utils import truncate_utf8


SCALAR_FIELDS = [
    "asset_id",
    "asset_type",
    "source_id",
    "page_no",
    "title",
    "summary",
    "category",
    "keywords",
    "tags",
    "embedding_text",
    "image_path",
    "image_url",
    "metadata_path",
    "source_path",
    "content_hash",
    "image_hash",
    "metadata_hash",
    "is_latest",
    "created_at",
    "updated_at",
    "sch_path",
    "sch_url",
    "sch_hash",
    "source_filename",
    "topology_status",
    "component_count",
    "net_count",
    "connection_count",
    "retrieval_context",
]

OUTPUT_FIELDS = [
    "asset_id",
    "asset_type",
    "source_id",
    "page_no",
    "title",
    "summary",
    "category",
    "image_url",
    "metadata_path",
    "sch_url",
    "source_filename",
    "topology_status",
    "component_count",
    "net_count",
    "connection_count",
    "retrieval_context",
]


class MilvusStore:
    def __init__(self) -> None:
        self.collection_name = settings.collection_name
        self.client = MilvusClient(uri=f"http://{settings.milvus_host}:{settings.milvus_port}")

    def create_collection(self, drop_if_exists: bool = False) -> None:
        if drop_if_exists and self.client.has_collection(self.collection_name):
            self.client.drop_collection(self.collection_name)
        if self.client.has_collection(self.collection_name):
            return

        schema = MilvusClient.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("asset_id", DataType.VARCHAR, max_length=256, is_primary=True)
        schema.add_field("asset_type", DataType.VARCHAR, max_length=64)
        schema.add_field("source_id", DataType.VARCHAR, max_length=256)
        schema.add_field("page_no", DataType.INT64)
        schema.add_field("title", DataType.VARCHAR, max_length=512)
        schema.add_field("summary", DataType.VARCHAR, max_length=4096)
        schema.add_field("category", DataType.VARCHAR, max_length=256)
        schema.add_field("keywords", DataType.VARCHAR, max_length=8192)
        schema.add_field("tags", DataType.VARCHAR, max_length=2048)
        schema.add_field("embedding_text", DataType.VARCHAR, max_length=32768)
        schema.add_field("image_path", DataType.VARCHAR, max_length=1024)
        schema.add_field("image_url", DataType.VARCHAR, max_length=1024)
        schema.add_field("metadata_path", DataType.VARCHAR, max_length=1024)
        schema.add_field("source_path", DataType.VARCHAR, max_length=1024)
        schema.add_field("content_hash", DataType.VARCHAR, max_length=64)
        schema.add_field("image_hash", DataType.VARCHAR, max_length=64)
        schema.add_field("metadata_hash", DataType.VARCHAR, max_length=64)
        schema.add_field("is_latest", DataType.BOOL)
        schema.add_field("created_at", DataType.VARCHAR, max_length=40)
        schema.add_field("updated_at", DataType.VARCHAR, max_length=40)
        schema.add_field("sch_path", DataType.VARCHAR, max_length=1024)
        schema.add_field("sch_url", DataType.VARCHAR, max_length=2048)
        schema.add_field("sch_hash", DataType.VARCHAR, max_length=64)
        schema.add_field("source_filename", DataType.VARCHAR, max_length=512)
        schema.add_field("topology_status", DataType.VARCHAR, max_length=32)
        schema.add_field("component_count", DataType.INT64)
        schema.add_field("net_count", DataType.INT64)
        schema.add_field("connection_count", DataType.INT64)
        schema.add_field("retrieval_context", DataType.VARCHAR, max_length=8192)
        schema.add_field("embedding", DataType.FLOAT_VECTOR, dim=settings.embedding_dim)

        self.client.create_collection(
            collection_name=self.collection_name,
            schema=schema,
            index_params=self._index_params(),
        )

    def _index_params(self):
        index_params = self.client.prepare_index_params()
        index_type = settings.index_type.upper()
        if index_type == "FLAT":
            params: dict[str, Any] = {}
        elif index_type == "HNSW":
            params = {"M": 16, "efConstruction": 200}
        else:
            index_type = "IVF_FLAT"
            params = {"nlist": 128}

        index_params.add_index(
            field_name="embedding",
            index_type=index_type,
            metric_type=settings.metric_type,
            params=params,
        )
        return index_params

    def load(self) -> None:
        self.create_collection()
        self.client.load_collection(self.collection_name)

    def insert_asset(
        self,
        asset: ImageAsset,
        embedding: list[float],
        delete_previous: bool = True,
    ) -> None:
        self.create_collection()
        if delete_previous:
            self._delete_previous_latest(asset)
        row = self._row(asset, embedding)
        self.client.insert(collection_name=self.collection_name, data=[row])
        self.client.flush(collection_name=self.collection_name)

    def asset_exists(self, asset_id: str) -> bool:
        self.create_collection()
        try:
            self.client.load_collection(self.collection_name)
            rows = self.client.query(
                collection_name=self.collection_name,
                filter=f'asset_id == "{asset_id}"',
                output_fields=["asset_id"],
                limit=1,
            )
            return bool(rows)
        except Exception:
            return False

    def delete_asset_versions(self, asset_type: str, source_id: str, page_no: int) -> None:
        self.create_collection()
        expr = (
            f'asset_type == "{asset_type}" and '
            f'source_id == "{source_id}" and '
            f"page_no == {int(page_no)}"
        )
        self.client.load_collection(self.collection_name)
        self.client.delete(collection_name=self.collection_name, filter=expr)
        self.client.flush(collection_name=self.collection_name)

    def _delete_previous_latest(self, asset: ImageAsset) -> None:
        expr = (
            f'asset_type == "{asset.asset_type}" and '
            f'source_id == "{asset.source_id}" and '
            f"page_no == {asset.page_no} and "
            f'asset_id != "{asset.asset_id}" and '
            "is_latest == true"
        )
        try:
            self.client.load_collection(self.collection_name)
            self.client.delete(collection_name=self.collection_name, filter=expr)
        except Exception:
            pass

    def _row(self, asset: ImageAsset, embedding: list[float]) -> dict[str, Any]:
        return {
            "asset_id": truncate_utf8(asset.asset_id, 256),
            "asset_type": truncate_utf8(asset.asset_type, 64),
            "source_id": truncate_utf8(asset.source_id, 256),
            "page_no": int(asset.page_no),
            "title": truncate_utf8(asset.title, 512),
            "summary": truncate_utf8(asset.summary, 4096),
            "category": truncate_utf8(asset.category, 256),
            "keywords": truncate_utf8(json.dumps(asset.keywords, ensure_ascii=False), 8192),
            "tags": truncate_utf8(json.dumps(asset.tags, ensure_ascii=False), 2048),
            "embedding_text": truncate_utf8(asset.embedding_text, 32768),
            "image_path": truncate_utf8(asset.image_path, 1024),
            "image_url": truncate_utf8(asset.image_url, 1024),
            "metadata_path": truncate_utf8(asset.metadata_path, 1024),
            "source_path": truncate_utf8(asset.source_path, 1024),
            "content_hash": asset.content_hash,
            "image_hash": asset.image_hash,
            "metadata_hash": asset.metadata_hash,
            "is_latest": bool(asset.is_latest),
            "created_at": asset.created_at,
            "updated_at": asset.updated_at,
            "sch_path": truncate_utf8(asset.sch_path, 1024),
            "sch_url": truncate_utf8(asset.sch_url, 2048),
            "sch_hash": asset.sch_hash,
            "source_filename": truncate_utf8(asset.source_filename, 512),
            "topology_status": truncate_utf8(asset.topology_status, 32),
            "component_count": int(asset.component_count),
            "net_count": int(asset.net_count),
            "connection_count": int(asset.connection_count),
            "retrieval_context": truncate_utf8(asset.retrieval_context, 8192),
            "embedding": embedding,
        }

    def search(
        self,
        query_embedding: list[float],
        top_k: int = 5,
        asset_type: str | None = None,
        latest_only: bool = True,
        score_threshold: float | None = None,
    ) -> list[dict[str, Any]]:
        self.create_collection()
        self.client.load_collection(self.collection_name)
        exprs = []
        if latest_only:
            exprs.append("is_latest == true")
        if asset_type:
            exprs.append(f'asset_type == "{asset_type}"')
        expr = " and ".join(exprs)

        results = self.client.search(
            collection_name=self.collection_name,
            data=[query_embedding],
            anns_field="embedding",
            search_params={"metric_type": settings.metric_type, "params": {}},
            limit=top_k,
            filter=expr,
            output_fields=OUTPUT_FIELDS,
        )

        output = []
        for hit in results[0]:
            entity = hit.get("entity", {})
            item = {"score": float(hit.get("distance", 0.0))}
            if score_threshold is not None and item["score"] < score_threshold:
                continue
            for field in OUTPUT_FIELDS:
                item[field] = entity.get(field)
            output.append(item)
        return output

    def fetch_latest_assets(
        self,
        keys: list[tuple[str, str, int]],
    ) -> list[dict[str, Any]]:
        if not keys:
            return []
        self.create_collection()
        self.client.load_collection(self.collection_name)
        source_ids = sorted({source_id for _, source_id, _ in keys})
        encoded_ids = ", ".join(json.dumps(value) for value in source_ids)
        rows = self.client.query(
            collection_name=self.collection_name,
            filter=f"is_latest == true and source_id in [{encoded_ids}]",
            output_fields=OUTPUT_FIELDS,
            limit=max(len(keys) * 2, 1),
        )
        expected = set(keys)
        return [
            row
            for row in rows
            if (
                str(row.get("asset_type") or ""),
                str(row.get("source_id") or ""),
                int(row.get("page_no") or 1),
            )
            in expected
        ]

    def stats(self) -> dict[str, Any]:
        self.create_collection()
        stats = self.client.get_collection_stats(self.collection_name)
        return {
            "collection_name": self.collection_name,
            "num_entities": int(stats.get("row_count", 0)),
            "embedding_dim": settings.embedding_dim,
        }
