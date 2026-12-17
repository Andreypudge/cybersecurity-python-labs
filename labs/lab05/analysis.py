"""Cleaning, grouping and statistics."""

import math
from dataclasses import dataclass
from typing import Any, NamedTuple

import numpy as np
import pandas as pd
from scipy import stats

ALLOWED_GROUPS = ("group-1", "group-2", "group-3", "group-4")
MISSING_Y = ("", "—")
MIN_PAIRS = 3
NUMBER = r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"
DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
TEXT_COLUMNS = ["record_id", "observed_at", "group", "x", "y"]
CLEAN_COLUMNS = ["source_file", "card_index", *TEXT_COLUMNS]


class AnalysisError(Exception):
    """Base analysis error."""


class CalculationError(AnalysisError):
    """Non-finite or inconsistent result."""


class NoCleanRowsError(AnalysisError):
    """No valid rows after cleaning."""


class UnknownVariantError(AnalysisError):
    """No settings for the variant."""


@dataclass(frozen=True)
class VariantSettings:
    number: int
    x_label: str
    y_label: str
    threshold: int


VARIANT_SETTINGS = {
    9: VariantSettings(9, "Кількість опадів, мм", "Швидкість вітру, м/с", 15),
}


def get_variant_settings(number: int) -> VariantSettings:
    """Settings of the given variant."""
    if number not in VARIANT_SETTINGS:
        raise UnknownVariantError(f"Для варіанта {number} немає налаштувань.")
    return VARIANT_SETTINGS[number]


class CleaningResult(NamedTuple):
    clean: pd.DataFrame
    rejected: pd.DataFrame
    quality: dict[str, int]


def _parse_numeric(column: pd.Series) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Return values, negative mask and invalid mask for numeric text."""
    text = column.str.strip().str.replace(",", ".", regex=False)
    plain = text.str.fullmatch(NUMBER).astype(bool)
    negative = (text.str.startswith("-") & text.str[1:].str.fullmatch(NUMBER)).astype(
        bool
    )
    values = pd.to_numeric(text.where(plain), errors="coerce").astype(float)
    ok = plain & np.isfinite(values)
    return values.where(ok), negative, ~ok & ~negative


def _flag(reason: pd.Series, condition: pd.Series, message: str) -> pd.Series:
    return reason.mask((reason == "") & condition, message)


def clean_data(raw: pd.DataFrame) -> CleaningResult:
    """Validate rows, reject bad ones, drop duplicate record_id (first wins)."""
    frame = raw.copy()
    for column in TEXT_COLUMNS:
        frame[column] = frame[column].fillna("").astype(str).str.strip()

    date_ok = frame["observed_at"].str.fullmatch(DATE).astype(bool)
    observed = pd.to_datetime(
        frame["observed_at"].where(date_ok), format="%Y-%m-%d", errors="coerce"
    )
    x, x_negative, x_invalid = _parse_numeric(frame["x"])
    y, y_negative, y_invalid = _parse_numeric(frame["y"])
    y_missing = frame["y"].isin(MISSING_Y)

    reason = pd.Series("", index=frame.index, dtype="object")
    for condition, message in [
        (frame["record_id"] == "", "порожній record_id"),
        (observed.isna(), "observed_at не є коректною датою YYYY-MM-DD"),
        (
            ~frame["group"].isin(ALLOWED_GROUPS),
            "group не належить до group-1 – group-4",
        ),
        (x_negative, "від'ємне значення x"),
        (x_invalid, "x відсутній або не є числом"),
        (~y_missing & y_negative, "від'ємне значення y"),
        (~y_missing & y_invalid, "y не є коректним числом"),
    ]:
        reason = _flag(reason, condition, message)

    bad = reason != ""
    rejected = raw.loc[bad].assign(reason=reason[bad]).reset_index(drop=True)

    valid = frame.loc[~bad].assign(
        observed_at=observed[~bad], x=x[~bad], y=y[~bad].where(~y_missing[~bad])
    )
    valid["card_index"] = valid["card_index"].astype(int)
    clean = valid.drop_duplicates(subset="record_id", keep="first")[CLEAN_COLUMNS]
    clean = clean.reset_index(drop=True)

    quality = {
        "raw_count": len(raw),
        "rejected_count": len(rejected),
        "duplicate_count": len(valid) - len(clean),
        "clean_count": len(clean),
        "missing_y_count": int(clean["y"].isna().sum()),
    }
    lost = (
        quality["rejected_count"] + quality["duplicate_count"] + quality["clean_count"]
    )
    if quality["raw_count"] != lost:
        raise CalculationError("Порушено raw = rejected + duplicate + clean.")
    return CleaningResult(clean, rejected, quality)


def build_group_summary(clean: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """Per-group counts, mean, median and rows with y >= threshold."""
    grouped = clean.groupby("group", sort=True)["y"]
    summary = pd.DataFrame(
        {
            "rows": grouped.size(),
            "known_y": grouped.count(),
            "mean_y": grouped.mean(),
            "median_y": grouped.median(),
            "above_count": (clean["y"] >= threshold)
            .groupby(clean["group"])
            .sum()
            .astype(int),
        }
    )
    summary["missing_y"] = summary["rows"] - summary["known_y"]
    columns = ["rows", "known_y", "missing_y", "mean_y", "median_y", "above_count"]
    return summary[columns].sort_index().reset_index()


def numpy_summary(clean: pd.DataFrame) -> dict[str, float | None]:
    """Mean and std (ddof=0) of known y."""
    values = clean["y"].dropna().to_numpy(dtype=float)
    if values.size == 0:
        return {"mean_y": None, "std_y": None}
    if not np.isfinite(values).all():
        raise CalculationError("Масив y містить нескінченні або невизначені значення.")
    mean, std = float(np.mean(values)), float(np.std(values, ddof=0))
    if not (math.isfinite(mean) and math.isfinite(std)):
        raise CalculationError("Середнє або стандартне відхилення не є скінченним.")
    return {"mean_y": mean, "std_y": std}


def pearson_result(x: pd.Series, y: pd.Series) -> dict[str, Any]:
    """Pearson r over complete pairs with a status."""
    mask = x.notna() & y.notna()
    xs, ys = x[mask].to_numpy(dtype=float), y[mask].to_numpy(dtype=float)
    pairs = int(mask.sum())
    if pairs < MIN_PAIRS:
        return {"pairs": pairs, "r": None, "status": "insufficient_data"}
    if np.all(xs == xs[0]) or np.all(ys == ys[0]):
        return {"pairs": pairs, "r": None, "status": "constant_input"}
    r = float(stats.pearsonr(xs, ys).statistic)
    if not math.isfinite(r):
        raise CalculationError("Коефіцієнт кореляції не є скінченним.")
    return {"pairs": pairs, "r": r, "status": "ok"}


class AnalysisResult(NamedTuple):
    group_summary: pd.DataFrame
    numpy_summary: dict[str, float | None]
    correlation: dict[str, Any]


def analyze(clean: pd.DataFrame, threshold: float) -> AnalysisResult:
    """Group summary, NumPy statistics and correlations."""
    correlation = {
        "overall": pearson_result(clean["x"], clean["y"]),
        "by_group": {
            str(name): pearson_result(part["x"], part["y"])
            for name, part in clean.groupby("group", sort=True)
        },
    }
    return AnalysisResult(
        build_group_summary(clean, threshold), numpy_summary(clean), correlation
    )


def build_summary(
    variant: int, threshold: float, quality: dict[str, int], result: AnalysisResult
) -> dict[str, Any]:
    """Structure of summary.json."""
    return {
        "variant": variant,
        "threshold": threshold,
        "quality": quality,
        "numpy_summary": result.numpy_summary,
        "correlation": result.correlation,
    }


def _describe_r(r: float) -> str:
    level = "сильний" if abs(r) >= 0.7 else "помірний" if abs(r) >= 0.3 else "слабкий"
    sign = "від'ємний" if r < 0 else "додатний"
    return f"{level} {sign}"


def build_conclusion(
    settings: VariantSettings, group_summary: pd.DataFrame, correlation: dict[str, Any]
) -> str:
    """Short Ukrainian conclusion for task 4."""
    t = settings.threshold
    best = int(group_summary["above_count"].max()) if len(group_summary) else 0
    if best == 0:
        lines = [f"Жодна група не має записів із y >= {t}."]
    else:
        names = ", ".join(
            group_summary.loc[group_summary["above_count"] == best, "group"]
        )
        lines = [
            f"Найбільше записів із y >= {t} ({settings.y_label}) — {names}: по {best}.",
            (
                f"Відібрано добові спостереження зі швидкістю вітру щонайменше {t} м/с. "
                "Це не доводить штормових умов чи небезпеки: потрібні додаткові дані."
            ),
        ]

    overall = correlation["overall"]
    if overall["status"] == "ok":
        lines.append(
            f"Загальний r = {overall['r']:.3f} ({overall['pairs']} пар): "
            f"{_describe_r(overall['r'])} лінійний зв'язок між x ({settings.x_label}) "
            f"та y ({settings.y_label}); це опис синтетичних даних, а не доказ причини."
        )
    else:
        lines.append(f"Загальна кореляція не визначена: {overall['status']}.")

    groups = correlation["by_group"].items()
    for name, item in groups:
        if item["status"] == "ok":
            lines.append(
                f"Для {name}: r = {item['r']:.3f} ({item['pairs']} пар) — "
                f"{_describe_r(item['r'])} зв'язок; порівняйте із загальним значенням."
            )
            break
    constant = [name for name, item in groups if item["status"] == "constant_input"]
    if constant:
        lines.append(
            f"{', '.join(constant)}: constant_input — x не змінюється, тому r не визначений."
        )
    return "\n".join(lines)
