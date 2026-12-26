"""Overtime rows of the team stats, on a real five-overtime game as it was parsed before the fix."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import polars as pl

from ncaa_mfb_data_build.builders import build_game_dataset

FIXTURE = Path(__file__).parent / "fixtures" / "team_stats_overtime_6403210.json"
OVERTIMES = ["1stOT", "2ndOT", "3rdOT", "4thOT", "5thOT"]
QUARTERS = ["1st Quarter", "2nd Quarter", "3rd Quarter", "4th Quarter"]


def _build(root: Path, payload: dict) -> pl.DataFrame:
    (root / "mfb/json").mkdir(parents=True)
    (root / "mfb/schedules/parquet").mkdir(parents=True)
    pl.DataFrame({"contest_id": ["6403210"]}).write_parquet(root / "mfb/schedules/parquet/2026.parquet")
    with gzip.open(root / "mfb/json/6403210.json.gz", "wt", encoding="utf-8") as fh:
        json.dump(payload, fh)
    return build_game_dataset("team_stats", 2025, root)


def test_overtime_rows_go_back_under_their_stat(tmp_path: Path) -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert {r["stat"] for r in payload["team_stats"]} >= set(OVERTIMES)  # the fault, as stored
    df = _build(tmp_path / "before", payload)
    assert df.height == len(payload["team_stats"])
    assert not df["stat"].str.contains("OT$").any()
    assert df.select("category", "stat", "period").is_unique().all()
    rushes = df.filter(pl.col("stat") == "Rush Attempts")
    assert rushes["period"].to_list() == ["total", *QUARTERS, *OVERTIMES]
    split = rushes.filter(pl.col("period") != "total").select(pl.col("away_value", "home_value").cast(pl.Int64))
    assert split.sum().row(0) == (48, 30)
    assert rushes.select("away_value", "home_value").row(0) == ("48", "30")

    # rows from the fixed parser come through unchanged
    fixed = df.drop("espn_game_id").to_dicts()
    assert _build(tmp_path / "after", {"contest_id": "6403210", "team_stats": fixed}).equals(df)
