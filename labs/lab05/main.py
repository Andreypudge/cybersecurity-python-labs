"""Entry point: HTML pages to an analytical report."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from labs.lab05.analysis import (
    AnalysisError,
    NoCleanRowsError,
    UnknownVariantError,
    analyze,
    build_conclusion,
    build_summary,
    clean_data,
    get_variant_settings,
)
from labs.lab05.parsing import ParsingError, load_raw_table
from shared.student import VARIANT_NUMBER

OUTPUT_FILES = ("clean.csv", "rejected.csv", "group_summary.csv", "summary.json")


class OutputDirectoryError(Exception):
    """Output directory cannot be used without overwriting."""


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m labs.lab05.main",
        description="Parse two HTML pages and build an analytical report.",
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        required=True,
        help="Dir with page_1.html, page_2.html.",
    )
    parser.add_argument(
        "--output-dir", type=Path, required=True, help="New or empty results dir."
    )
    return parser


def check_output_dir(output_dir: Path) -> None:
    """Reject a non-directory path or a non-empty directory."""
    if output_dir.exists() and not output_dir.is_dir():
        raise OutputDirectoryError(f"Шлях не є каталогом: {output_dir}")
    if output_dir.is_dir() and any(output_dir.iterdir()):
        raise OutputDirectoryError(
            f"Каталог результатів не порожній, файли не перезаписано: {output_dir}"
        )


def render_outputs(
    clean: pd.DataFrame,
    rejected: pd.DataFrame,
    group_summary: pd.DataFrame,
    summary: dict,
) -> dict[str, str]:
    """Render all output files as text before writing."""
    clean = clean.assign(observed_at=clean["observed_at"].dt.strftime("%Y-%m-%d"))
    return {
        "clean.csv": clean.to_csv(index=False, lineterminator="\n"),
        "rejected.csv": rejected.to_csv(index=False, lineterminator="\n"),
        "group_summary.csv": group_summary.to_csv(index=False, lineterminator="\n"),
        "summary.json": json.dumps(
            summary, ensure_ascii=False, indent=2, allow_nan=False
        )
        + "\n",
    }


def write_outputs(output_dir: Path, contents: dict[str, str]) -> None:
    """Create the directory and write UTF-8 files."""
    check_output_dir(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, text in contents.items():
        (output_dir / name).write_text(text, encoding="utf-8", newline="")


def _fail(message: str, code: int = 1) -> int:
    print(f"Помилка: {message}", file=sys.stderr)
    return code


def run(input_dir: Path, output_dir: Path) -> int:
    """Run the pipeline and return an exit code."""
    try:
        settings = get_variant_settings(VARIANT_NUMBER)
    except UnknownVariantError as exc:
        return _fail(str(exc), 2)

    try:
        check_output_dir(output_dir)
        cleaning = clean_data(load_raw_table(input_dir))
        if cleaning.clean.empty:
            raise NoCleanRowsError("Після очищення не залишилось придатних рядків.")
        result = analyze(cleaning.clean, settings.threshold)
        summary = build_summary(
            settings.number, settings.threshold, cleaning.quality, result
        )
        contents = render_outputs(
            cleaning.clean, cleaning.rejected, result.group_summary, summary
        )
    except OutputDirectoryError as exc:
        return _fail(str(exc))
    except (ParsingError, AnalysisError) as exc:
        return _fail(f"{exc} Вихідні файли не створено.")
    except ValueError as exc:
        return _fail(
            f"Некоректні дані або результат: {exc}. Вихідні файли не створено."
        )

    try:
        write_outputs(output_dir, contents)
    except OutputDirectoryError as exc:
        return _fail(str(exc))
    except OSError as exc:
        return _fail(
            f"Не вдалося записати результати до {output_dir} ({exc.strerror}). "
            "Результат неповний."
        )

    q = cleaning.quality
    print(
        f"Готово. Результати записано до {output_dir}: {', '.join(OUTPUT_FILES)}.\n"
        f"Записів: {q['raw_count']}, відхилено: {q['rejected_count']}, "
        f"дублікатів: {q['duplicate_count']}, чистих: {q['clean_count']}, "
        f"пропусків y: {q['missing_y_count']}.\n\n"
        "Висновок:\n"
        + build_conclusion(settings, result.group_summary, result.correlation)
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and run."""
    args = _build_parser().parse_args(argv)
    return run(args.input_dir, args.output_dir)


if __name__ == "__main__":
    sys.exit(main())
