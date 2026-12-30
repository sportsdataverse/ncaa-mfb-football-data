"""``player_defense`` on a real game: the published table against the official box,
and a season with games parsed before the table existed.
"""

from __future__ import annotations

import gzip
import json
import logging
import shutil
from pathlib import Path

import polars as pl
import pytest

from ncaa_mfb_data_build import publish, qa
from ncaa_mfb_data_build.cli import main

FIXTURE = Path(__file__).parent / "fixtures" / "game_228228_parsed.json.gz"
CONTEST, SEASON, AY = "228228", 2015, 2016
# our column -> the stat's name in stats.ncaa.org's team box
OFFICIAL = {
    "solo_tfl": "STFL",
    "assist_tfl": "ATFL",
    "sacks": "Sacks",
    "sack_yards": "Sack Yds",
    "forced_fumbles": "FF",
    "fumble_recoveries": "Fumbles Recovered",
}


def _payload() -> dict:
    return json.loads(gzip.decompress(FIXTURE.read_bytes()))


def _raw_tree(root: Path, payloads: "list[dict]") -> Path:
    m = root / "mfb"
    for d in ("teams/parquet", "schedules/parquet", "rosters/parquet", f"raw/{AY}", "json"):
        (m / d).mkdir(parents=True)
    ids = [p["contest_id"] for p in payloads]
    for d in (11, 12):
        pl.DataFrame({"team_id": [str(d)], "division": [d]}).write_parquet(
            m / f"teams/parquet/{AY}_div{d}.parquet"
        )
    pl.DataFrame({"contest_id": ids, "date": ["09/19/2015"] * len(ids)}).write_parquet(
        m / f"schedules/parquet/{AY}.parquet"
    )
    pl.DataFrame({"player_id": ["9"]}).write_parquet(m / f"rosters/parquet/{AY}.parquet")
    for p in payloads:
        (m / f"raw/{AY}/{p['contest_id']}.json.gz").write_bytes(gzip.compress(b"{}"))
        (m / f"json/{p['contest_id']}.json.gz").write_bytes(gzip.compress(json.dumps(p).encode()))
    return root


def _build(raw: Path, base: Path, dataset: str, *flags: str) -> int:
    return main(
        ["build", "--dataset", dataset, "--season", str(SEASON), "--base", str(base),
         "--raw-root", str(raw), *flags]
    )  # fmt: skip


def _out(base: Path, name: str) -> Path:
    return base / f"mfb/{name}/parquet/ncaa_mfb_{name}_{SEASON}.parquet"


@pytest.fixture
def uploads(monkeypatch: pytest.MonkeyPatch) -> "list[str]":
    """Dataset names handed to the publisher; the drift gate has no live file to read."""
    names: "list[str]" = []
    monkeypatch.setattr(publish, "publish_dataset", lambda spec, *a, **k: names.append(spec.name))
    monkeypatch.setattr(qa, "published_frame", lambda *a, **k: None)
    return names


def test_totals_equal_the_official_box(tmp_path: Path) -> None:
    payload = _payload()
    raw = _raw_tree(tmp_path / "raw", [payload])
    assert _build(raw, tmp_path, "player_defense") == 0
    df = pl.read_parquet(_out(tmp_path, "player_defense"))

    assert df.select("contest_id", "team", "player").is_duplicated().sum() == 0
    assert df.get_column("contest_id").unique().to_list() == [CONTEST]
    assert df.get_column("season").unique().to_list() == [SEASON]
    assert df.get_column("espn_game_id").unique().to_list() == [payload["espn_game_id"]]

    box = {r["stat"]: r for r in payload["team_stats"] if r["period"] == "total"}
    ours = df.group_by("team").agg(pl.col(list(OFFICIAL)).sum())
    assert ours.height == 2
    for row in ours.iter_rows(named=True):
        side = "home" if box["STFL"]["home_team"] == row["team"] else "away"
        assert box["STFL"][f"{side}_team"] == row["team"]
        for col, stat in OFFICIAL.items():
            assert row[col] == float(box[stat][f"{side}_value"]), (row["team"], col)


def _with_an_unparsed_game() -> "list[dict]":
    old = {**_payload(), "contest_id": "228229"}
    del old["player_defense"]
    return [_payload(), old]


def test_a_season_with_older_games_is_refused(tmp_path: Path) -> None:
    raw = _raw_tree(tmp_path / "raw", _with_an_unparsed_game())
    with pytest.raises(RuntimeError, match=r"1 of 2 games .* --academic-year 2016 --force"):
        _build(raw, tmp_path, "player_defense")
    assert not _out(tmp_path, "player_defense").exists()


@pytest.mark.parametrize("damage", ["unreadable", "missing"])
def test_a_season_with_a_lost_game_is_refused(damage: str, tmp_path: Path) -> None:
    raw = _raw_tree(tmp_path / "raw", [_payload(), {**_payload(), "contest_id": "228229"}])
    lost = raw / "mfb/json/228229.json.gz"
    if damage == "missing":
        lost.unlink()
    else:
        lost.write_bytes(lost.read_bytes()[:1000])
    with pytest.raises(RuntimeError, match=r"1 of 2 games .* 1 missing or unreadable"):
        _build(raw, tmp_path, "player_defense")
    assert not _out(tmp_path, "player_defense").exists()


def test_a_scheduled_game_a_mirror_never_had_does_not_count(tmp_path: Path) -> None:
    raw = _raw_tree(tmp_path / "raw", [_payload(), {**_payload(), "contest_id": "228229"}])
    shutil.rmtree(raw / "mfb/raw")  # a mirror has no bundles: ids come from the schedule
    (raw / "mfb/json/228229.json.gz").unlink()
    assert _build(raw, tmp_path, "player_defense") == 0
    df = pl.read_parquet(_out(tmp_path, "player_defense"))
    assert df.get_column("contest_id").unique().to_list() == [CONTEST]


@pytest.mark.parametrize("complete", [True, False])
def test_the_daily_build_publishes_it_only_when_complete(
    complete: bool, tmp_path: Path, uploads: "list[str]", caplog: pytest.LogCaptureFixture
) -> None:
    raw = _raw_tree(tmp_path / "raw", [_payload()] if complete else _with_an_unparsed_game())
    with caplog.at_level(logging.WARNING):
        _build(raw, tmp_path, "all", "--publish")
    others = {"teams", "schedule", "rosters", "pbp", "pbp_cfbfastr", "qa", "player_stats"}
    assert others <= set(uploads)
    assert ("player_defense" in uploads) is complete
    assert _out(tmp_path, "player_defense").exists() is complete
    left_out = [m for m in caplog.messages if "not built or published" in m]
    assert any(m.startswith("player_defense") for m in left_out) is not complete
    # nor does the crosswalk stop the others when the raw repo has none for the season
    assert any(m.startswith("player_crosswalk") for m in left_out)
    assert "player_crosswalk" not in uploads


def test_a_game_that_credits_nobody_counts_as_parsed(tmp_path: Path) -> None:
    raw = _raw_tree(
        tmp_path / "raw", [_payload(), {**_payload(), "contest_id": "228229", "player_defense": []}]
    )
    assert _build(raw, tmp_path, "player_defense") == 0
    df = pl.read_parquet(_out(tmp_path, "player_defense"))
    assert df.get_column("contest_id").unique().to_list() == [CONTEST]


def test_a_season_that_credits_nobody_still_publishes(tmp_path: Path, uploads: "list[str]") -> None:
    raw = _raw_tree(tmp_path / "raw", [{**_payload(), "player_defense": []}])
    _build(raw, tmp_path, "all", "--publish")
    assert {"pbp", "player_defense"} <= set(uploads)
    df = pl.read_parquet(_out(tmp_path, "player_defense"))
    assert df.height == 0 and {"contest_id", "player", "sacks", "season"} <= set(df.columns)


def test_a_season_without_plays_has_no_table(tmp_path: Path) -> None:
    raw = _raw_tree(tmp_path / "raw", [{**_payload(), "pbp": [], "player_defense": []}])
    with pytest.raises(FileNotFoundError, match="no parsed game with plays"):
        _build(raw, tmp_path, "player_defense")
