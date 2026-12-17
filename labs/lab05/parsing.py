"""HTML to raw records."""

from pathlib import Path
from typing import Any

import pandas as pd
from bs4 import BeautifulSoup, Tag

CONTAINER_SELECTOR = "main#measurements"
CARD_SELECTOR = "main#measurements article.measurement"
PAGE_FILES = ("page_1.html", "page_2.html")
RAW_COLUMNS = [
    "source_file",
    "card_index",
    "record_id",
    "observed_at",
    "group",
    "x",
    "y",
]


class ParsingError(Exception):
    """Input reading or parsing failed."""


class PageReadError(ParsingError):
    """File is missing, unreadable or not UTF-8."""


class PageStructureError(ParsingError):
    """Container or cards not found."""


def _text(card: Tag, selector: str) -> str:
    element = card.select_one(selector)
    return element.get_text(" ", strip=True) if element else ""


def _attr(element: Tag | None, name: str) -> str:
    value = element.get(name) if element else None
    return value.strip() if isinstance(value, str) else ""


def parse_page(html: str, source_file: str) -> list[dict[str, Any]]:
    """Extract raw records from one page; fields are read per card."""
    soup = BeautifulSoup(html, "html.parser")
    if soup.select_one(CONTAINER_SELECTOR) is None:
        raise PageStructureError(
            f"{source_file}: контейнер '{CONTAINER_SELECTOR}' не знайдено."
        )
    cards = soup.select(CARD_SELECTOR)
    if not cards:
        raise PageStructureError(f"{source_file}: у контейнері немає карток.")
    return [
        {
            "source_file": source_file,
            "card_index": index,
            "record_id": _attr(card, "data-id"),
            "observed_at": _attr(card.select_one("time"), "datetime"),
            "group": _text(card, ".group"),
            "x": _text(card, ".x"),
            "y": _text(card, ".y"),
        }
        for index, card in enumerate(cards, start=1)
    ]


def read_page(path: Path) -> str:
    """Read one UTF-8 file."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise PageReadError(f"Файл не знайдено: {path}") from exc
    except UnicodeDecodeError as exc:
        raise PageReadError(f"Файл не є коректним UTF-8: {path}") from exc
    except OSError as exc:
        raise PageReadError(f"Не вдалося прочитати {path}: {exc.strerror}") from exc


def load_raw_table(input_dir: Path | str) -> pd.DataFrame:
    """Parse both pages into one raw table."""
    records: list[dict[str, Any]] = []
    for name in PAGE_FILES:
        records.extend(parse_page(read_page(Path(input_dir) / name), name))
    return pd.DataFrame(records, columns=RAW_COLUMNS)
