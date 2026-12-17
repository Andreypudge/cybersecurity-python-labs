"""Lab 05 tests."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from labs.lab05 import main as lab_main
from labs.lab05.analysis import (
    CalculationError,
    analyze,
    build_summary,
    clean_data,
    numpy_summary,
    pearson_result,
)
from labs.lab05.parsing import (
    RAW_COLUMNS,
    PageReadError,
    PageStructureError,
    load_raw_table,
    parse_page,
)

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "variant_09"


def card(
    record_id: str = "T-1",
    date: str = "2026-10-19",
    group: str = "group-1",
    x: str = "1",
    y: str | None = "10",
) -> str:
    """One card."""
    y_element = "" if y is None else f'<span class="y"> {y} </span>'
    return (
        f'<article class="measurement" data-id="{record_id}">'
        f"<h2>Observation <span>1</span></h2>"
        f'<time datetime="{date}">Date: {date}</time>'
        f'<span class="group"> {group} </span>'
        f'<span class="x"> {x} </span>{y_element}</article>'
    )


def page(*cards: str) -> str:
    """Page with cards and noise outside the container."""
    return (
        '<html><body><aside><span class="y">999999</span></aside>'
        f'<main id="measurements">{"".join(cards)}</main></body></html>'
    )


def raw_table(*cards: str, source_file: str = "page_1.html") -> pd.DataFrame:
    return pd.DataFrame(parse_page(page(*cards), source_file), columns=RAW_COLUMNS)


def test_parse_page_reads_card_and_skips_outside_element() -> None:
    records = parse_page(page(card(x="12,5", y="3,5")), "page_1.html")

    assert records == [
        {
            "source_file": "page_1.html",
            "card_index": 1,
            "record_id": "T-1",
            "observed_at": "2026-10-19",
            "group": "group-1",
            "x": "12,5",
            "y": "3,5",
        }
    ]
    assert all(record["y"] != "999999" for record in records)


def test_parse_page_missing_field_becomes_empty_string() -> None:
    records = parse_page(page(card(y=None)), "page_2.html")

    assert records[0]["y"] == ""
    assert records[0]["x"] == "1"


def test_parse_page_without_container_raises() -> None:
    with pytest.raises(PageStructureError):
        parse_page(
            "<html><body><article class='measurement'></article></body></html>", "p"
        )


def test_parse_page_without_cards_raises() -> None:
    with pytest.raises(PageStructureError):
        parse_page('<main id="measurements"><p>empty</p></main>', "p")


def test_load_raw_table_reports_missing_file(tmp_path: Path) -> None:
    with pytest.raises(PageReadError):
        load_raw_table(tmp_path)


def test_load_raw_table_reports_invalid_utf8(tmp_path: Path) -> None:
    (tmp_path / "page_1.html").write_bytes(b"\xff\xfe\x00bad")
    (tmp_path / "page_2.html").write_text(page(card()), encoding="utf-8")

    with pytest.raises(PageReadError):
        load_raw_table(tmp_path)


def test_decimal_comma_is_converted() -> None:
    result = clean_data(raw_table(card(x="2,5", y="7,25")))

    assert result.clean.loc[0, "x"] == pytest.approx(2.5)
    assert result.clean.loc[0, "y"] == pytest.approx(7.25)
    assert result.quality["rejected_count"] == 0


@pytest.mark.parametrize("missing", ["", "—"])
def test_missing_y_is_kept_and_not_filled(missing: str) -> None:
    result = clean_data(raw_table(card(y=missing)))

    assert result.quality["clean_count"] == 1
    assert result.quality["missing_y_count"] == 1
    assert pd.isna(result.clean.loc[0, "y"])


def test_zero_y_is_known_value() -> None:
    result = clean_data(raw_table(card(y="0")))

    assert result.clean.loc[0, "y"] == 0
    assert result.quality["missing_y_count"] == 0


def test_invalid_y_text_is_rejected_with_reason() -> None:
    result = clean_data(raw_table(card(record_id="A", y="abc"), card(record_id="B")))

    assert result.quality["rejected_count"] == 1
    assert list(result.rejected["record_id"]) == ["A"]
    assert result.rejected.loc[0, "reason"] != ""
    assert result.rejected.loc[0, "y"] == "abc"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"record_id": "  "},
        {"date": "2026-02-30"},
        {"date": "2026-1-5"},
        {"group": "group-5"},
        {"x": "-1"},
        {"x": "nan"},
        {"x": "inf"},
        {"x": ""},
        {"y": "-0,5"},
        {"y": "1e3"},
    ],
)
def test_invalid_rows_are_rejected(kwargs: dict[str, str]) -> None:
    result = clean_data(raw_table(card(**kwargs)))

    assert result.quality["rejected_count"] == 1
    assert result.quality["clean_count"] == 0
    assert result.rejected.loc[0, "reason"] != ""


def test_duplicate_keeps_first_valid_record_and_counts_repeat() -> None:
    first = raw_table(card(record_id="D", x="1", y="10"), source_file="page_1.html")
    second = raw_table(
        card(record_id="D", x="2", y="20"),
        card(record_id="E"),
        source_file="page_2.html",
    )
    result = clean_data(pd.concat([first, second], ignore_index=True))

    assert result.quality == {
        "raw_count": 3,
        "rejected_count": 0,
        "duplicate_count": 1,
        "clean_count": 2,
        "missing_y_count": 0,
    }
    kept = result.clean.set_index("record_id").loc["D"]
    assert kept["x"] == 1
    assert kept["y"] == 10
    assert kept["source_file"] == "page_1.html"
    assert kept["card_index"] == 1


def test_invalid_first_appearance_does_not_block_later_valid_duplicate() -> None:
    result = clean_data(
        raw_table(card(record_id="D", y="abc"), card(record_id="D", y="5"))
    )

    assert result.quality["rejected_count"] == 1
    assert result.quality["duplicate_count"] == 0
    assert result.clean.loc[0, "y"] == 5


def test_rejected_table_has_headers_when_empty() -> None:
    result = clean_data(raw_table(card()))

    assert result.rejected.empty
    assert "reason" in result.rejected.columns


@pytest.fixture
def control_clean() -> pd.DataFrame:
    cards = [
        card(record_id="C1", x="1", y="10"),
        card(record_id="C2", x="2", y=""),
        card(record_id="C3", x="3", y="30"),
    ]
    return clean_data(raw_table(*cards)).clean


def test_control_example_group_summary(control_clean: pd.DataFrame) -> None:
    summary = analyze(control_clean, threshold=30).group_summary

    assert len(summary) == 1
    row = summary.iloc[0]
    assert row["group"] == "group-1"
    assert row["rows"] == 3
    assert row["known_y"] == 2
    assert row["missing_y"] == 1
    assert row["mean_y"] == pytest.approx(20.0)
    assert row["median_y"] == pytest.approx(20.0)
    assert row["above_count"] == 1


def test_control_example_numpy_and_correlation(control_clean: pd.DataFrame) -> None:
    result = analyze(control_clean, threshold=30)

    assert result.numpy_summary == {
        "mean_y": pytest.approx(20.0),
        "std_y": pytest.approx(10.0),
    }
    assert result.correlation["overall"] == {
        "pairs": 2,
        "r": None,
        "status": "insufficient_data",
    }
    assert result.correlation["by_group"]["group-1"]["status"] == "insufficient_data"


def test_control_example_summary_json_structure(control_clean: pd.DataFrame) -> None:
    quality = {
        "raw_count": 3,
        "rejected_count": 0,
        "duplicate_count": 0,
        "clean_count": 3,
        "missing_y_count": 1,
    }
    summary = build_summary(1, 30, quality, analyze(control_clean, 30))
    text = json.dumps(summary, allow_nan=False)

    assert json.loads(text) == {
        "variant": 1,
        "threshold": 30,
        "quality": quality,
        "numpy_summary": {"mean_y": 20.0, "std_y": 10.0},
        "correlation": {
            "overall": {"pairs": 2, "r": None, "status": "insufficient_data"},
            "by_group": {
                "group-1": {"pairs": 2, "r": None, "status": "insufficient_data"}
            },
        },
    }


def test_threshold_boundary_is_inclusive(control_clean: pd.DataFrame) -> None:
    assert analyze(control_clean, 30).group_summary.loc[0, "above_count"] == 1
    assert analyze(control_clean, 31).group_summary.loc[0, "above_count"] == 0


def test_all_y_missing_gives_null_statistics() -> None:
    clean = clean_data(
        raw_table(card(record_id="A", y=""), card(record_id="B", y="—"))
    ).clean
    result = analyze(clean, 15)

    assert result.numpy_summary == {"mean_y": None, "std_y": None}
    assert pd.isna(result.group_summary.loc[0, "mean_y"])
    assert result.group_summary.loc[0, "above_count"] == 0
    assert result.correlation["overall"]["status"] == "insufficient_data"


def test_pearson_negative_perfect_line() -> None:
    result = pearson_result(pd.Series([1.0, 2.0, 3.0]), pd.Series([3.0, 2.0, 1.0]))

    assert result["status"] == "ok"
    assert result["pairs"] == 3
    assert result["r"] == pytest.approx(-1.0)


def test_pearson_constant_input() -> None:
    result = pearson_result(
        pd.Series([5.0, 5.0, 5.0, 5.0]), pd.Series([1.0, 2.0, 3.0, 4.0])
    )

    assert result == {"pairs": 4, "r": None, "status": "constant_input"}


def test_pearson_uses_only_complete_pairs() -> None:
    x = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    y = pd.Series([2.0, np.nan, 6.0, 8.0, 10.0])
    result = pearson_result(x, y)

    assert result["pairs"] == 4
    assert result["r"] == pytest.approx(1.0)


def test_pearson_insufficient_is_checked_before_constant() -> None:
    result = pearson_result(pd.Series([1.0, 1.0]), pd.Series([2.0, 3.0]))

    assert result["status"] == "insufficient_data"


def test_numpy_summary_rejects_infinite_values() -> None:
    frame = pd.DataFrame({"y": [1.0, float("inf")]})

    with pytest.raises(CalculationError):
        numpy_summary(frame)


def _write_input(directory: Path, first: str, second: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "page_1.html").write_text(first, encoding="utf-8")
    (directory / "page_2.html").write_text(second, encoding="utf-8")


def test_cli_success_writes_four_files(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    source = tmp_path / "in"
    _write_input(
        source,
        page(card(record_id="A", x="1", y="20"), card(record_id="B", x="2", y="10")),
        page(card(record_id="C", x="3", y="5"), card(record_id="A", x="9", y="9")),
    )
    target = tmp_path / "nested" / "out"

    code = lab_main.main(["--input-dir", str(source), "--output-dir", str(target)])

    assert code == 0
    assert sorted(path.name for path in target.iterdir()) == sorted(
        lab_main.OUTPUT_FILES
    )
    summary = json.loads((target / "summary.json").read_text(encoding="utf-8"))
    assert summary["quality"]["raw_count"] == 4
    assert summary["quality"]["duplicate_count"] == 1
    assert summary["correlation"]["overall"]["r"] == pytest.approx(-0.9819805, abs=1e-6)
    assert "Готово" in capsys.readouterr().out


def test_cli_missing_file_fails_without_output(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    source = tmp_path / "in"
    source.mkdir()
    (source / "page_1.html").write_text(page(card()), encoding="utf-8")
    target = tmp_path / "out"

    code = lab_main.main(["--input-dir", str(source), "--output-dir", str(target)])

    assert code != 0
    assert not target.exists()
    assert "Traceback" not in capsys.readouterr().err


def test_cli_bad_structure_fails(tmp_path: Path) -> None:
    source = tmp_path / "in"
    _write_input(source, page(card()), "<html><body>no container</body></html>")

    code = lab_main.main(
        ["--input-dir", str(source), "--output-dir", str(tmp_path / "out")]
    )

    assert code != 0
    assert not (tmp_path / "out").exists()


def test_cli_no_clean_rows_fails(tmp_path: Path) -> None:
    source = tmp_path / "in"
    bad = page(card(group="group-9"))
    _write_input(source, bad, bad)

    code = lab_main.main(
        ["--input-dir", str(source), "--output-dir", str(tmp_path / "out")]
    )

    assert code != 0
    assert not (tmp_path / "out").exists()


def test_cli_refuses_non_empty_output_dir(tmp_path: Path) -> None:
    source = tmp_path / "in"
    _write_input(source, page(card()), page(card(record_id="Z")))
    target = tmp_path / "out"
    target.mkdir()
    marker = target / "keep.txt"
    marker.write_text("old", encoding="utf-8")

    code = lab_main.main(["--input-dir", str(source), "--output-dir", str(target)])

    assert code != 0
    assert marker.read_text(encoding="utf-8") == "old"
    assert [path.name for path in target.iterdir()] == ["keep.txt"]


def test_cli_all_y_missing_still_succeeds(tmp_path: Path) -> None:
    source = tmp_path / "in"
    _write_input(
        source,
        page(card(record_id="A", y="")),
        page(card(record_id="B", y="—")),
    )
    target = tmp_path / "out"

    code = lab_main.main(["--input-dir", str(source), "--output-dir", str(target)])

    summary = json.loads((target / "summary.json").read_text(encoding="utf-8"))
    assert code == 0
    assert summary["numpy_summary"] == {"mean_y": None, "std_y": None}
    assert summary["correlation"]["overall"]["status"] == "insufficient_data"
    assert (
        (target / "rejected.csv").read_text(encoding="utf-8").startswith("source_file,")
    )


@pytest.mark.skipif(not DATA_DIR.is_dir(), reason="variant data is not unpacked")
def test_full_run_on_variant_data_matches_control_counts(tmp_path: Path) -> None:
    target = tmp_path / "run"

    code = lab_main.main(["--input-dir", str(DATA_DIR), "--output-dir", str(target)])

    assert code == 0
    summary = json.loads((target / "summary.json").read_text(encoding="utf-8"))
    assert summary["quality"] == {
        "raw_count": 40,
        "rejected_count": 4,
        "duplicate_count": 2,
        "clean_count": 34,
        "missing_y_count": 2,
    }
    overall = summary["correlation"]["overall"]
    assert overall["pairs"] == 32
    by_group = summary["correlation"]["by_group"]
    assert by_group["group-4"]["status"] == "constant_input"
    assert by_group["group-4"]["r"] is None
    summary_csv = pd.read_csv(target / "group_summary.csv")
    assert list(summary_csv["rows"]) == [9, 9, 8, 8]
    assert list(summary_csv["known_y"]) == [8, 8, 8, 8]
    assert summary["threshold"] == 15
