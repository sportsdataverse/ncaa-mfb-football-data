"""Game-grain dataset builders -- parsed payloads -> season frames.

This is the reshape stage proper (the WBB/MBB `-data` standard): every
game-grain dataset is built from the raw repo's **parsed + enriched**
``mfb/json/{contest_id}.json.gz`` payloads (stage 03), never from raw HTML.
Reference datasets (teams / schedule / rosters) still re-key the raw tree's
parquet via ``cli.build_dataset``'s glob path -- the raw repo owns reference
discovery; this module owns everything derived from game pages.

Frames are reconstructed against the sdv-py parser schemas (the payloads were
produced by those parsers, so the columns agree by construction); json's
stringified dates/ids are cast back per schema. ``pbp_cfbfastr`` is built
per game with the graduated :func:`sportsdataverse.cfb.to_cfbfastr`, fed the
payload's own frames (``drive_titles`` included since the stage-03 re-parse).
"""

from __future__ import annotations

import gzip
import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterator

import polars as pl

from ncaa_mfb_data_build._logging import get_logger

log = get_logger()

#: Game-grain datasets this module builds (release name -> payload key).
PAYLOAD_DATASETS = {
    "pbp": "pbp",
    "drives": "drives",
    "linescore": "linescore",
    "team_stats": "team_stats",
    "officials": "officials",
}


def parsed_path(raw: Path, contest_id: str) -> Path:
    return raw / "mfb" / "json" / f"{contest_id}.json.gz"


def season_contest_ids(raw: Path, season: int) -> "list[str]":
    """Captured contests for a season.

    A checkout's raw bundle tree is ground truth. An HTTPS mirror
    (:func:`ncaa_mfb_data_build.ingest.mirror_season`) carries no bundles, so it
    enumerates from the schedule master instead -- a scheduled contest without a
    parsed payload is then logged and skipped by :func:`iter_payloads`.
    """
    ay = season + 1
    ay_dir = raw / "mfb" / "raw" / str(ay)
    if ay_dir.is_dir():
        return sorted(p.name.removesuffix(".json.gz") for p in ay_dir.glob("*.json.gz"))
    schedule = raw / "mfb" / "schedules" / "parquet" / f"{ay}.parquet"
    if not schedule.is_file():
        return []
    ids = pl.read_parquet(schedule, columns=["contest_id"]).get_column("contest_id")
    return sorted(ids.drop_nulls().unique().to_list())


def espn_week(game_date: date, season: int) -> int:
    """ESPN's college-football week for a game played on ``game_date`` (a LOCAL date).

    Week 1 runs through Labor Day (the first Monday of September); every later week runs
    Tuesday to Monday. Against ESPN's own schedule for 2013-2025 this agrees on every
    regular-season game except the one Labor Day Monday-night game a year whose UTC date
    is the Tuesday (stats.ncaa.org dates are local, so that game lands in week 1, as ESPN
    has it); 2020's rearranged season misses two more. These tables carry no season type,
    so postseason games keep counting (ESPN files them as week 1 of season type 3).
    """
    sept1 = date(season, 9, 1)
    labor_day = sept1 + timedelta(days=-sept1.weekday() % 7)
    days = (game_date - labor_day).days - 1  # from the Tuesday after
    return 1 if days < 0 else 2 + days // 7


def season_weeks(raw: Path, season: int) -> "dict[str, int]":
    """``contest_id -> espn_week`` from the schedule master's game dates (``{}`` without one)."""
    schedule = raw / "mfb" / "schedules" / "parquet" / f"{season + 1}.parquet"
    if not schedule.is_file() or "date" not in pl.read_parquet_schema(schedule):
        return {}
    games = (
        pl.read_parquet(schedule, columns=["contest_id", "date"])
        .with_columns(pl.col("date").str.to_date("%m/%d/%Y", strict=False))
        .drop_nulls()
        .unique("contest_id")
    )
    return {cid: espn_week(d, season) for cid, d in games.iter_rows()}


def iter_payloads(
    raw: Path, season: int, *, lost: "list[str] | None" = None
) -> "Iterator[dict[str, Any]]":
    """Parsed payloads for a season; a missing/corrupt one logs and skips.

    ``lost`` collects the captured games among those: an unreadable payload, or a missing
    one beside a raw bundle. In a mirror, which has no bundles, a missing payload is a
    scheduled game that was never captured, so it is not collected.
    """
    captured = (raw / "mfb" / "raw" / str(season + 1)).is_dir()
    for cid in season_contest_ids(raw, season):
        p = parsed_path(raw, cid)
        if not p.is_file():
            log.warning("no parsed payload for contest %s (run raw stage 03)", cid)
            if captured and lost is not None:
                lost.append(cid)
            continue
        try:
            with gzip.open(p, "rt", encoding="utf-8") as fh:
                yield json.load(fh)
        except Exception as exc:  # noqa: BLE001 -- one bad payload must not sink the season
            log.warning("unreadable payload %s: %s", p.name, exc)
            if lost is not None:
                lost.append(cid)


def _frame(rows: "list[dict]", schema: "dict[str, pl.DataType]") -> pl.DataFrame:
    """Rows (json round-tripped) -> frame with the parser's schema and order."""
    if not rows:
        return pl.DataFrame(schema=schema)
    df = pl.DataFrame(rows, infer_schema_length=None)
    casts = {k: v for k, v in schema.items() if k in df.columns}
    return df.cast(casts).select([k for k in schema if k in df.columns])


def _stamp(df: pl.DataFrame, payload: "dict[str, Any]") -> pl.DataFrame:
    """espn_game_id from the payload's enrichment block (null when unmatched)."""
    return df.with_columns(pl.lit(payload.get("espn_game_id"), dtype=pl.Utf8).alias("espn_game_id"))


_OVERTIME = re.compile(r"\d+(?:st|nd|rd|th)\s*OT", re.I)


def _overtime_as_period(rows: "list[dict]") -> "list[dict]":
    """Put a stat's overtime rows back under the stat.

    Until the fix in sportsdataverse-py the parser read the page's overtime label as a
    stat of its own: ``stat="1stOT", period="total"`` right after the rows of the stat
    it splits. Rows the fixed parser wrote pass through unchanged.
    """
    out, stat = [], None
    for row in rows:
        if _OVERTIME.fullmatch(row.get("stat") or ""):
            row = {**row, "stat": stat, "period": row["stat"]}
        else:
            stat = row.get("stat")
        out.append(row)
    return out


def build_game_dataset(name: str, season: int, raw: Path) -> pl.DataFrame:
    """One game-grain dataset for a season, concatenated across payloads."""
    from sportsdataverse.cfb.cfb_ncaa_box import (
        DRIVES_SCHEMA,
        LINESCORE_SCHEMA,
        OFFICIALS_SCHEMA,
        TEAM_STATS_SCHEMA,
    )
    from sportsdataverse.cfb.cfb_ncaa_pbp import PBP_SCHEMA

    schemas = {
        "pbp": PBP_SCHEMA,
        "drives": DRIVES_SCHEMA,
        "linescore": LINESCORE_SCHEMA,
        "team_stats": TEAM_STATS_SCHEMA,
        "officials": OFFICIALS_SCHEMA,
    }
    schema = schemas[name]
    frames = []
    for payload in iter_payloads(raw, season):
        rows = payload.get(PAYLOAD_DATASETS[name]) or []
        if name == "team_stats":
            rows = _overtime_as_period(rows)
        df = _frame(rows, schema)
        if df.height:
            frames.append(_stamp(df, payload))
    if not frames:
        return pl.DataFrame(schema={**schema, "espn_game_id": pl.Utf8})
    return pl.concat(frames, how="diagonal_relaxed")


def build_player_stats(season: int, raw: Path) -> pl.DataFrame:
    """All player-stat categories, diagonal-concatenated with ``category``."""
    frames = []
    for payload in iter_payloads(raw, season):
        for cat, rows in (payload.get("player_stats") or {}).items():
            if not rows:
                continue
            df = pl.DataFrame(rows, infer_schema_length=None).with_columns(
                pl.lit(cat, dtype=pl.Utf8).alias("category")
            )
            frames.append(_stamp(df, payload))
    if not frames:
        return pl.DataFrame(
            schema={"contest_id": pl.Utf8, "category": pl.Utf8, "espn_game_id": pl.Utf8}
        )
    return pl.concat(frames, how="diagonal_relaxed")


class NotReady(RuntimeError):
    """A table's raw input is missing or behind: ``--dataset all`` leaves the table out."""


class SeasonNotReparsed(NotReady):
    """A season has games the raw repo parsed before a table was added to its payloads."""


def build_player_defense(season: int, raw: Path) -> pl.DataFrame:
    """Defensive stats per player, counted from the play text (raw stage 03).

    The payload carries the counted table. Files parsed before it was added have no
    ``player_defense`` key at all (a game that credits nobody has an empty list), and a
    season with such games would publish totals that look whole and are short.

    Raises:
        SeasonNotReparsed: a game with plays lacks the table, or a captured game's payload
            is missing or unreadable. Re-parse the season with the raw repo's
            ``run_03_parse.sh --academic-year {season + 1} --force``.
        FileNotFoundError: no game of the season has plays.
    """
    from sportsdataverse.cfb.cfb_ncaa_defense import PLAYER_DEFENSE_SCHEMA

    frames, games, lacking = [], 0, 0
    lost: "list[str]" = []
    for payload in iter_payloads(raw, season, lost=lost):
        if not payload.get("pbp"):
            continue
        games += 1
        if "player_defense" not in payload:
            lacking += 1
            continue
        df = _frame(payload["player_defense"], PLAYER_DEFENSE_SCHEMA)
        if df.height:
            frames.append(_stamp(df, payload))
    if lacking or lost:
        raise SeasonNotReparsed(
            f"player_defense {season}: {lacking + len(lost)} of {games + len(lost)} games have no "
            f"such table ({lacking} parsed before it existed, {len(lost)} missing or unreadable); "
            f"run raw stage 03 with --academic-year {season + 1} --force"
        )
    if not games:
        raise FileNotFoundError(
            f"player_defense {season}: no parsed game with plays under {raw / 'mfb' / 'json'}"
        )
    if not frames:
        return pl.DataFrame(schema={**PLAYER_DEFENSE_SCHEMA, "espn_game_id": pl.Utf8})
    return pl.concat(frames, how="diagonal_relaxed")


def build_player_crosswalk(season: int, raw: Path) -> pl.DataFrame:
    """The raw repo's stage-07 crosswalk with each player's roster name and number.

    One row per team and roster player. The ESPN ids are integers, as ESPN's own tables
    have them; the NCAA ids stay text, as in every other table here. A player without an
    ESPN id keeps a row that says why (``unmatched_reason``).

    Raises:
        NotReady: the season has no crosswalk or roster; or a player repeats, an ESPN id is
            given to two players, or a player is not on the roster (it changed since).
    """
    ay = season + 1
    path = raw / "mfb" / "xwalk" / "espn_athlete_id" / f"{ay}.json"
    roster_path = raw / "mfb" / "rosters" / "parquet" / f"{ay}.parquet"
    for p in (path, roster_path):
        if not p.is_file():
            raise NotReady(f"player_crosswalk {season} (ay {ay}): no {p}")
    key = ["ncaa_team_id", "ncaa_player_id"]
    xwalk = _frame(
        json.loads(path.read_text(encoding="utf-8")),
        {
            "ncaa_team_id": pl.Utf8,
            "ncaa_player_id": pl.Utf8,
            "espn_team_id": pl.Int64,
            "espn_athlete_id": pl.Int64,
            "match_method": pl.Utf8,
            "unmatched_reason": pl.Utf8,
        },
    )
    roster = (
        pl.read_parquet(roster_path)
        .select(
            pl.col("team_id").alias("ncaa_team_id"),
            pl.col("player_id").alias("ncaa_player_id"),
            "team_name",
            "player_name",
            "jersey",
            "position",
        )
        .unique(key, keep="first", maintain_order=True)
    )
    df = xwalk.join(roster, on=key, how="left", maintain_order="left")
    matched = df.get_column("espn_athlete_id").drop_nulls()
    problems = {
        "repeated players": df.height - df.unique(key).height,
        "ESPN ids given twice": matched.len() - matched.n_unique(),
        "players not on the roster": df.get_column("player_name").null_count(),
    }
    if any(problems.values()):
        raise NotReady(f"player_crosswalk {season}: {problems}; run raw stage 07 again")
    log.info("player_crosswalk %s: %d of %d players matched", season, matched.len(), df.height)
    return df.select(
        "ncaa_team_id",
        "team_name",
        "ncaa_player_id",
        "player_name",
        "jersey",
        "position",
        "espn_team_id",
        "espn_athlete_id",
        "match_method",
        "unmatched_reason",
    )


def _final_matches(df: pl.DataFrame, linescore: pl.DataFrame) -> bool:
    """The page's last score equals the official linescore final for both teams, by name."""
    from sportsdataverse.cfb.cfb_ncaa_cfbfastr import _norm_team

    official = {
        _norm_team(r["team"]): r["final"]
        for r in linescore.group_by("team").agg(pl.col("final").max()).to_dicts()
        if r["team"]
    }
    last = df.row(-1, named=True)
    comp = {
        _norm_team(last["pos_team"]): last["pos_team_score"],
        _norm_team(last["def_pos_team"]): last["def_pos_team_score"],
    }
    return set(comp) == set(official) and all(official[t] == s for t, s in comp.items())


def build_pbp_cfbfastr(season: int, raw: Path) -> pl.DataFrame:
    """cfbfastR-named play frame, per game via the graduated mapper, with EP / WP.

    :func:`sportsdataverse.cfb.add_ep_wp` scores the season (it works game by game
    inside). Each game's ``game_completed`` comes from its page (an "End of game" line,
    or a last printed clock of 0:00). In a past season the official linescore final
    decides instead: a game whose page ends on it is final, so its last play settles;
    a game whose page ends on any other score is scored with ``completed=False`` and
    marked not final, so it never settles on a wrong final (a few games a season).
    """
    from sportsdataverse.cfb import add_ep_wp, most_recent_cfb_season, to_cfbfastr
    from sportsdataverse.cfb.cfb_ncaa_box import (
        DRIVES_SCHEMA,
        LINESCORE_SCHEMA,
        SCORING_SUMMARY_SCHEMA,
    )
    from sportsdataverse.cfb.cfb_ncaa_pbp import DRIVE_TITLES_SCHEMA, PBP_SCHEMA

    frames, held = [], []
    weeks = season_weeks(raw, season)
    past = season < most_recent_cfb_season()
    for payload in iter_payloads(raw, season):
        pbp = _frame(payload.get("pbp") or [], PBP_SCHEMA)
        if not pbp.height:
            continue
        linescore = _frame(payload.get("linescore") or [], LINESCORE_SCHEMA)
        df = to_cfbfastr(
            pbp,
            season=payload.get("season"),
            week=weeks.get(str(payload.get("contest_id"))),
            drives=_frame(payload.get("drives") or [], DRIVES_SCHEMA),
            linescore=linescore,
            drive_titles=_frame(payload.get("drive_titles") or [], DRIVE_TITLES_SCHEMA),
            ot_drives=_frame(payload.get("drives") or [], DRIVES_SCHEMA),
            scoring_summary=_frame(payload.get("scoring_summary") or [], SCORING_SUMMARY_SCHEMA),
        )
        if not df.height:
            continue
        if past and linescore.height:
            final = _final_matches(df, linescore)
            df = df.with_columns(game_completed=pl.lit(final))
            if not final:
                held.append(df["game_id"][0])
        frames.append(_stamp(df, payload))
    if not frames:
        return pl.DataFrame(schema={"game_id": pl.Utf8, "espn_game_id": pl.Utf8})
    season_df = pl.concat(frames, how="diagonal_relaxed").with_row_index("_row")
    is_held = pl.col("game_id").is_in(pl.Series(held, dtype=season_df["game_id"].dtype).implode())
    # add_ep_wp takes one completed flag per call
    parts = [
        add_ep_wp(f, **kw)
        for f, kw in (
            (season_df.filter(~is_held), {}),
            (season_df.filter(is_held), {"completed": False}),
        )
        if f.height
    ]
    return pl.concat(parts, how="diagonal_relaxed").sort("_row").drop("_row")


def build_validation_qa(season: int, base: Path) -> pl.DataFrame:
    """Report-only per-game validation rows over the season's built ``pbp_cfbfastr``.

    Reads the parquet the previous stage wrote rather than re-running
    ``to_cfbfastr``: the gate must judge exactly what is published, and a
    second mapper pass would double the season's most expensive step.
    """
    from ncaa_mfb_data_build import qa

    path = base / "mfb" / "pbp_cfbfastr" / "parquet" / f"ncaa_mfb_pbp_cfbfastr_{season}.parquet"
    if not path.is_file():
        raise FileNotFoundError(f"qa {season}: build pbp_cfbfastr first ({path} is missing)")
    return qa.season_qa_frame(pl.read_parquet(path), processing_version=qa.processing_version())


def build_qa(season: int, pbp_cfbfastr: pl.DataFrame, linescore: pl.DataFrame) -> pl.DataFrame:
    """Final-score QA: computed pbp final vs official linescore final.

    Ported from the raw repo's stage 05 (the build moved here with the game
    datasets). ``final_score_match`` is name-keyed; ``scores_match`` is the
    name-blind check that separates name-variant/attribution artifacts from
    real score gaps. ``ot_game`` marks the known stats.ncaa.org OT-omission gap.
    """
    from sportsdataverse.cfb.cfb_ncaa_cfbfastr import _norm_team

    out_schema = {
        "game_id": pl.Int64,
        "computed_final": pl.Utf8,
        "official_final": pl.Utf8,
        "final_score_match": pl.Boolean,
        "scores_match": pl.Boolean,
        "ot_game": pl.Boolean,
    }
    if not pbp_cfbfastr.height or not linescore.height:
        return pl.DataFrame(schema=out_schema)
    last = (
        pbp_cfbfastr.group_by("game_id", maintain_order=True)
        .last()
        .select("game_id", "pos_team", "pos_team_score", "def_pos_team", "def_pos_team_score")
    )
    official = linescore.group_by("contest_id", "team").agg(pl.col("final").max())
    ot_games = set(
        linescore.filter(pl.col("period").str.contains("OT")).get_column("contest_id").to_list()
    )
    rows = []
    for r in last.to_dicts():
        o = {
            _norm_team(x["team"]): x["final"]
            for x in official.filter(pl.col("contest_id") == str(r["game_id"])).to_dicts()
            if x["team"]
        }
        comp = {r["pos_team"]: r["pos_team_score"], r["def_pos_team"]: r["def_pos_team_score"]}
        match = all(o.get(_norm_team(t)) == s for t, s in comp.items()) if o else None
        # a None score (unresolved opponent / truncated pbp) is unverifiable,
        # not comparable -- sorted() on a None-bearing list raises
        comparable = o and None not in comp.values() and None not in o.values()
        rows.append(
            {
                "game_id": r["game_id"],
                "computed_final": ", ".join(f"{t} {s}" for t, s in comp.items()),
                "official_final": ", ".join(f"{t} {s}" for t, s in o.items()),
                "final_score_match": match,
                "scores_match": (
                    sorted(comp.values()) == sorted(o.values()) if comparable else None
                ),
                "ot_game": str(r["game_id"]) in ot_games,
            }
        )
    return pl.DataFrame(rows, schema=out_schema)
