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
        source_file = self._find_source_file(directory)
        derived_facts = self._build_derived_facts(data, components, netlist)
        data["derived_facts"] = derived_facts

        title = engineering.get("function_summary") or module_id
        summary = engineering.get("function_detail") or compact_join(raw.get("visible_notes", []), "；")
        category = engineering.get("category") or "schematic"
        source_terms = self._useful_terms(raw.get("source_text") or [])
        keywords = self._dedupe(
            list(engineering.get("retrieval_keywords") or [])
            + source_terms
            + component_terms
        )[:80]
        retrieval_context = self._retrieval_context(
            module_id, title, category, engineering, component_terms, netlist, derived_facts
        )

        embedding_text = compact_join(
            [
                f"模块编号：{module_id}",
                f"标题：{title}",
                f"分类：{category}",
                retrieval_context,
                "补充检索词：" + "；".join(keywords),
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
            source_file=source_file,
            retrieval_context=retrieval_context,
        )

    def _retrieval_context(
        self,
        module_id: str,
        title: Any,
        category: Any,
        engineering: dict[str, Any],
        component_terms: list[str],
        netlist: dict[str, Any],
        derived_facts: dict[str, Any],
    ) -> str:
        scenarios = self._useful_terms(engineering.get("application_scenarios") or [])
        constraints = self._useful_terms(engineering.get("design_constraints") or [])
        nets = self._net_values(netlist)
        connectivity = derived_facts["connectivity"]
        return compact_join(
            [
                f"模块：{module_id}",
                f"功能：{title}",
                f"分类：{category}",
                "工程说明：" + str(engineering.get("function_detail") or "")[:700],
                "应用场景：" + "；".join(scenarios[:6]),
                "关键器件：" + "；".join(component_terms[:24]),
                "关键网络：" + "；".join(nets[:32]),
                "设计约束：" + "；".join(constraints[:4]),
                (
                    f"拓扑：{derived_facts['topology_status']}；"
                    f"元件 {len(derived_facts['component_placements'])} 个；网络 {len(nets)} 个；"
                    f"脚级连接 {len(connectivity.get('connections') or [])} 条"
                ),
            ]
        )

    def _useful_terms(self, values: list[Any]) -> list[str]:
        result = []
        for value in values:
            text = str(value).strip()
            if not text or len(text) > 300:
                continue
            if "\\" in text or "/" in text and "://" not in text:
                continue
            if text.isdigit():
                continue
            result.append(text)
        return self._dedupe(result)

    def _find_source_file(self, directory: Path) -> Path:
        candidates = sorted(
            path for path in directory.iterdir()
            if path.is_file() and path.suffix.lower() == ".sch"
        )
        if not candidates:
            raise ValueError(f"No SCH source file found in {directory}")
        return candidates[0]

    def _build_derived_facts(
        self,
        data: dict[str, Any],
        components: list[dict[str, Any]],
        netlist: dict[str, Any],
    ) -> dict[str, Any]:
        placements = [
            {
                key: item.get(key)
                for key in ("designator", "design_item_id", "comment", "x", "y", "orientation")
                if item.get(key) is not None
            }
            for item in components
        ]
        raw = data.get("raw_facts") or {}
        existing = raw.get("connectivity") or {}
        pins = existing.get("pins") or []
        connections = existing.get("connections") or []
        nets = existing.get("nets") or self._net_values(netlist)
        topology_status = "complete" if pins and connections else "partial"
        scripts = raw.get("scripts") or {}
        counts = scripts.get("script_call_counts") or {}
        return {
            "component_placements": placements,
            "connectivity": {"pins": pins, "nets": nets, "connections": connections},
            "script_summary_data": counts,
            "placement_summary": self._placement_summary(placements),
            "connectivity_summary": self._connectivity_summary(nets, connections),
            "script_summary": (
                f"脚本语言：{scripts.get('script_language', 'unknown')}；"
                f"器件调用：{counts.get('components', 0)}；"
                f"标签/端口：{counts.get('labels_and_ports', 0)}；"
                f"连线调用：{counts.get('wiring', 0)}"
            ),
            "topology_status": topology_status,
            "needs_human_review": topology_status != "complete",
        }

    def _net_values(self, netlist: dict[str, Any]) -> list[str]:
        values: list[str] = []
        for key in ("named_nets", "net_labels", "power_ports"):
            value = netlist.get(key) or []
            if isinstance(value, dict):
                values.extend(map(str, value.keys()))
            elif isinstance(value, list):
                values.extend(map(str, value))
        return self._dedupe(values)

    def _placement_summary(self, placements: list[dict[str, Any]]) -> str:
        if not placements:
            return "未提取元件布局信息"
        xs = [item["x"] for item in placements if isinstance(item.get("x"), (int, float))]
        ys = [item["y"] for item in placements if isinstance(item.get("y"), (int, float))]
        orientations = Counter(
            str(item.get("orientation"))
            for item in placements
            if item.get("orientation") is not None
        )
        bounds = (
            f"坐标范围 X={min(xs)}..{max(xs)}, Y={min(ys)}..{max(ys)}"
            if xs and ys else "无完整坐标范围"
        )
        return f"共 {len(placements)} 个元件；{bounds}；方向分布：{dict(orientations)}"

    def _connectivity_summary(self, nets: list[str], connections: list[Any]) -> str:
        network_text = "；".join(nets[:100]) or "无网络标签"
        if connections:
            return f"{len(connections)} 条脚级连接；网络：{network_text}"
        return f"未提取脚级连接，仅有 {len(nets)} 个网络/网标：{network_text}"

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
            for key in ("designator", "comment", "design_item_id"):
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
