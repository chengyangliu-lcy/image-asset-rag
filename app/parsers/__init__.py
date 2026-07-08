from __future__ import annotations

from pathlib import Path

from app.models import ParsedAsset
from app.parsers.generic_image import GenericImageParser
from app.parsers.schematic_card import SchematicCardParser


PARSERS = [SchematicCardParser(), GenericImageParser()]


def parse_asset_directory(directory: Path) -> ParsedAsset:
    for parser in PARSERS:
        if parser.can_parse(directory):
            return parser.parse(directory)
    raise ValueError(f"No parser matched {directory}")

