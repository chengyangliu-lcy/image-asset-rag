from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from app.models import ParsedAsset


class AssetParser(ABC):
    asset_type: str

    @abstractmethod
    def can_parse(self, directory: Path) -> bool:
        raise NotImplementedError

    @abstractmethod
    def parse(self, directory: Path) -> ParsedAsset:
        raise NotImplementedError

