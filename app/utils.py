from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tiff", ".webp"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def json_dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def safe_id(value: str) -> str:
    value = value.strip().replace("\\", "/").split("/")[-1]
    value = re.sub(r"[^0-9A-Za-z_.:\-\u4e00-\u9fff]+", "-", value)
    return value.strip("-") or "unknown"


def compact_join(parts: Iterable[Any], sep: str = "\n") -> str:
    texts: list[str] = []
    for part in parts:
        if part is None:
            continue
        if isinstance(part, (list, tuple, set)):
            for item in part:
                if item is not None and str(item).strip():
                    texts.append(str(item).strip())
        elif str(part).strip():
            texts.append(str(part).strip())
    return sep.join(texts)


def find_image_file(directory: Path, preferred: str | None = None) -> Path | None:
    if preferred:
        candidate = directory / preferred
        if candidate.exists() and candidate.suffix.lower() in IMAGE_EXTENSIONS:
            return candidate

    preferred_names = ["image", "p001", "page001", "asset"]
    images = [p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS]
    for stem in preferred_names:
        for image in images:
            if image.stem.lower() == stem:
                return image
    return sorted(images)[0] if images else None


def truncate_utf8(value: Any, max_bytes: int) -> str:
    if value is None:
        return ""
    text = str(value)
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    return encoded[:max_bytes].decode("utf-8", errors="ignore")

