"""``player_crosswalk`` on two real teams of the 2025 season: one ESPN lists and one it does not."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import polars as pl
import pytest

from ncaa_mfb_data_build import builders, ingest
from ncaa_mfb_data_build.cli import main

FIX = Path(__file__).parent / "fixtures"
SEASON, AY = 2025, 2026


def _raw(tmp_path: Path) -> Path:
    raw = tmp_path / "raw"
    for name, dest in (
        ("rosters_2teams_2026.parquet", f"rosters/parquet/{AY}.parquet"),
        ("xwalk_2teams_2026.json", f"xwalk/espn_athlete_id/{AY}.json"),
    ):
        (raw / "mfb" / dest).parent.mkdir(parents=True)
        shutil.copy(FIX / name, raw / "mfb" / dest)
    return raw


def _build(raw: "Path | str", base: Path, *extra: str) -> int:
    return main(
        ["build", "--dataset", "player_crosswalk", "--season", str(SEASON),
         "--base", str(base), "--raw-root", str(raw), *extra]
    )  # fmt: skip


def _table(base: Path) -> pl.DataFrame:
    return pl.read_parquet(
        base / f"mfb/player_crosswalk/parquet/ncaa_mfb_player_crosswalk_{SEASON}.parquet"
    )


def test_every_roster_player_has_one_row(tmp_path: Path) -> None:
    raw = _raw(tmp_path)
    assert _build(raw, tmp_path) == 0
    df = _table(tmp_path)
    roster = pl.read_parquet(FIX / "rosters_2teams_2026.parquet")
    assert df.height == roster.height
    assert df["season"].unique().to_list() == [SEASON]
    assert df.schema["espn_athlete_id"] == df.schema["espn_team_id"] == pl.Int64
    assert df.schema["ncaa_player_id"] == pl.String
    assert df["player_name"].null_count() == 0
    # a row has an ESPN id and how it was matched, or the reason it has none
    matched = pl.col("espn_athlete_id").is_not_null()
    assert df.filter(matched != pl.col("match_method").is_not_null()).height == 0
    assert df.filter(matched == pl.col("unmatched_reason").is_not_null()).height == 0
    assert set(df["match_method"].drop_nulls()) == {
        "name_jersey",
        "name",
        "last_jersey",
        "jaro_winkler",
    }


def test_a_crosswalk_behind_its_roster_is_not_built(tmp_path: Path) -> None:
    raw = _raw(tmp_path)
    path = raw / f"mfb/xwalk/espn_athlete_id/{AY}.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    first, second = [r for r in rows if r["espn_athlete_id"]][:2]
    for change in (
        lambda: rows.append(dict(first)),
        lambda: second.update(espn_athlete_id=first["espn_athlete_id"]),
        lambda: first.update(ncaa_player_id="1"),
    ):
        rows = json.loads((FIX / "xwalk_2teams_2026.json").read_text(encoding="utf-8"))
        first, second = [r for r in rows if r["espn_athlete_id"]][:2]
        change()
        path.write_text(json.dumps(rows), encoding="utf-8")
        with pytest.raises(builders.NotReady, match="stage 07"):
            builders.build_player_crosswalk(SEASON, raw)
    path.unlink()
    with pytest.raises(builders.NotReady, match="no "):
        _build(raw, tmp_path)


def test_over_https_it_reads_no_game(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw, base_url, calls = _raw(tmp_path), "https://raw.example.test/main", []

    def get(url: str) -> "bytes | None":
        calls.append(url)
        f = raw / url.removeprefix(base_url + "/")
        return f.read_bytes() if f.is_file() else None

    monkeypatch.setattr(ingest, "_default_downloader", get)
    monkeypatch.setenv("NCAA_MFB_CACHE", str(tmp_path / "cache"))
    assert _build(base_url, tmp_path) == 0
    assert _table(tmp_path).height
    assert not [u for u in calls if "/mfb/json/" in u]
