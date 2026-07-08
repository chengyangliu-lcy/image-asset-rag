from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from app.models import ParsedAsset
from app.parsers.base import AssetParser
from app.utils import compact_join, find_image_file, safe_id


class SchematicCardParser(AssetParser):
    asset_type = "schematic"

    def can_parse(self, directory: Path) -> bool:
        for path in directory.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if data.get("schema_version") == "module_rag_card.v1" or data.get("module_id"):
                return True
        return False

    def parse(self, directory: Path) -> ParsedAsset:
        metadata_file = self._find_metadata(directory)
        data = json.loads(metadata_file.read_text(encoding="utf-8"))
        module_id = safe_id(data.get("module_id") or directory.name)
        image = find_image_file(directory)
        if image is None:
            raise ValueError(f"No image file found in {directory}")

        engineering = data.get("engineering_description") or {}
        raw = data.get("raw_facts") or {}
        components = raw.get("components_list") or []
        component_terms = self._component_terms(components)
        netlist = raw.get("netlist") or {}

        title = engineering.get("function_summary") or module_id
        summary = engineering.get("function_detail") or compact_join(raw.get("visible_notes", []), "；")
        category = engineering.get("category") or "schematic"
        keywords = self._dedupe(
            list(engineering.get("retrieval_keywords") or [])
            + list(raw.get("source_text") or [])
            + component_terms
        )[:120]

        embedding_text = compact_join(
            [
                f"模块编号：{module_id}",
                f"标题：{title}",
                f"分类：{category}",
                f"功能摘要：{summary}",
                "应用场景：" + "；".join(engineering.get("application_scenarios") or []),
                "设计约束：" + "；".join(engineering.get("design_constraints") or []),
                "布局说明：" + "；".join(engineering.get("layout_notes") or []),
                "主要网络：" + self._net_terms(netlist),
                "主要器件：" + "；".join(component_terms[:80]),
                "检索关键词：" + "；".join(keywords[:120]),
            ]
        )

        return ParsedAsset(
            asset_type=self.asset_type,
            source_id=module_id,
            page_no=1,
            title=str(title),
            summary=str(summary),
            category=str(category),
            keywords=keywords,
            tags=["schematic", "module_rag_card.v1"],
            embedding_text=embedding_text,
            image_file=image,
            metadata_file=metadata_file,
            source_path=directory,
            metadata_json=data,
        )

    def _find_metadata(self, directory: Path) -> Path:
        candidates = sorted(directory.glob("*.json"))
        for path in candidates:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if data.get("schema_version") == "module_rag_card.v1" or data.get("module_id"):
                return path
        raise ValueError(f"No schematic card json found in {directory}")

    def _component_terms(self, components: list[dict[str, Any]]) -> list[str]:
        counter: Counter[str] = Counter()
        for item in components:
            for key in ("comment", "design_item_id"):
                value = item.get(key)
                if value:
                    counter[str(value)] += 1
        return [f"{name} x{count}" if count > 1 else name for name, count in counter.most_common()]

    def _net_terms(self, netlist: dict[str, Any]) -> str:
        terms: list[str] = []
        for key in ("named_nets", "net_labels", "power_ports"):
            value = netlist.get(key)
            if isinstance(value, dict):
                terms.extend(map(str, value.keys()))
            elif isinstance(value, list):
                terms.extend(map(str, value))
        return "；".join(self._dedupe(terms)[:100])

    def _dedupe(self, values: list[str]) -> list[str]:
        seen = set()
        result = []
        for value in values:
            text = str(value).strip()
            if not text or text in seen:
                continue
            seen.add(text)
            result.append(text)
        return result

