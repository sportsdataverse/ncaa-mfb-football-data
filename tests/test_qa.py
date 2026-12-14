"""Offline tests for the report-only QA stage (``ncaa_mfb_data_build.qa``).

Real inputs only: three real games cut from the published
``ncaa_mfb_pbp_cfbfastr_2025`` asset (``tests/fixtures/``), from before ``add_ep_wp``
added its EP/WP columns (a test that needs them scores the fixture itself). No network -- the
published comparison frame is passed in, never downloaded.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import polars as pl
import pytest

from ncaa_mfb_data_build import qa
from ncaa_mfb_data_build.cli import _qa_sidecar

FIX = Path(__file__).parent / "fixtures" / "pbp_cfbfastr_3games_2025.parquet"


def _pbp() -> pl.DataFrame:
    return pl.read_parquet(FIX)


def test_one_row_per_game_with_the_documented_schema():
    df = qa.season_qa_frame(_pbp(), processing_version="0.1.4+test")
    assert df.height == _pbp().get_column("game_id").n_unique() == 3
    assert list(df.columns) == list(qa.QA_SCHEMA)
    assert df.schema == dict(qa.QA_SCHEMA)
    row = df.row(0, named=True)
    assert row["league"] == "cfb" and row["source"] == "ncaa"
    assert row["processing_version"] == "0.1.4+test"
    assert row["n_rows"] > 0 and row["ok"] == (row["n_errors"] == 0)


def test_rows_agree_with_validate_game_on_the_ncaa_source():
    from sportsdataverse.validation import validate_game

    pbp = _pbp()
    df = qa.season_qa_frame(pbp, processing_version="x")
    for game in pbp.partition_by("game_id", maintain_order=True):
        gid = game.get_column("game_id")[0]
        report = validate_game(game, "cfb", source="ncaa")
        row = df.filter(pl.col("game_id") == gid).row(0, named=True)
        assert row["ok"] is report.ok
        assert row["n_errors"] == len(report.errors)
        assert row["failed_rule_ids"] == ",".join(sorted(f.rule_id for f in report.errors))


def test_only_the_columns_the_mapper_emits_are_judged():
    """The mapper frame supports a subset of the rule table; absent columns skip."""
    from sportsdataverse.validation.pbp_invariants import evaluate

    game = _pbp().partition_by("game_id", maintain_order=True)[0]
    fired = {r.rule for r in evaluate(game, league="cfb")}
    assert fired, "no rule evaluated at all -- the frame or the mapper changed"
    assert {"flags.rush_and_pass", "flags.no_play_yardage_credited"} <= fired
    # the mapper emits no ep/wp columns (add_ep_wp adds them later), and box/timeouts
    # need ESPN-only inputs
    assert not {r for r in fired if r.startswith(("ep.", "wp.", "box.", "timeouts."))}


def test_ep_wp_rules_evaluate_on_the_ncaa_source():
    """sdv-py #1659 scoped six EP/WP rules in for ``source="ncaa"``: they run on add_ep_wp output."""
    from sportsdataverse.cfb.cfb_ncaa_ep_wp import add_ep_wp
    from sportsdataverse.validation import validate_game

    six = {
        "ep.start_range",
        "ep.end_range_non_scoring",
        "ep.offense_td_end_not_realized",
        "wp.wp_before_range",
        "wp.wp_after_range",
        "wp.home_wp_continuity",
    }
    game = add_ep_wp(_pbp()).partition_by("game_id", maintain_order=True)[0]
    report = validate_game(game, "cfb", source="ncaa")
    assert not six & set(report.not_applicable)
    # an out-of-range ep_before is caught, so the rule really evaluates for this source
    bad = game.with_columns(
        pl.when(pl.int_range(pl.len()) == 5)
        .then(99.0)
        .otherwise(pl.col("ep_before"))
        .alias("ep_before")
    )
    assert "ep.start_range" in {f.rule_id for f in validate_game(bad, "cfb", source="ncaa").errors}
    # a touchdown that does not end at the touchdown value is a warning, never an error
    # (the source credits some tries to the wrong team)
    td = (pl.col("pass_td") == 1) | (pl.col("rush_td") == 1)
    first_td = game.with_row_index("_i").filter(td).get_column("_i")[0]
    unrealized = game.with_columns(
        pl.when(pl.int_range(pl.len()) == first_td)
        .then(3.0)
        .otherwise(pl.col("ep_after"))
        .alias("ep_after")
    )
    capped = validate_game(unrealized, "cfb", source="ncaa")
    assert "ep.offense_td_end_not_realized" in {f.rule_id for f in capped.warnings}
    assert "ep.offense_td_end_not_realized" not in {f.rule_id for f in capped.errors}


def test_empty_season_keeps_the_documented_schema():
    empty = qa.season_qa_frame(pl.DataFrame(), processing_version="x")
    assert empty.height == 0 and empty.schema == dict(qa.QA_SCHEMA)


def test_season_summary_sidecar(tmp_path):
    df = qa.season_qa_frame(_pbp(), processing_version="0.1.4+test")
    (tmp_path / "mfb" / "qa" / "parquet").mkdir(parents=True)
    path = _qa_sidecar(df, 2020, tmp_path)  # before BLOCKING_FROM: reports, never raises
    s = json.loads(path.read_text())
    assert s["games"] == 3 and s["season"] == 2020
    assert s["league"] == "cfb" and s["source"] == "ncaa"
    assert s["max_error_share"] == qa.MAX_ERROR_SHARE
    assert s["blocking"] is False, "seasons before BLOCKING_FROM only report"
    assert s["threshold_exceeded"] is (s["error_share"] > qa.MAX_ERROR_SHARE)
    assert s["drift"] == []  # no pbp_cfbfastr parquet under tmp_path
    assert sum(s["counts_by_rule"].values()) >= s["games"] - s["games_error_free"]


def test_drift_gate_reports_schema_null_constant_and_mean_shift():
    new = _pbp()
    prev = new.drop("period").with_columns(
        pl.col("game_id").cast(pl.Utf8),
        (pl.col("yards_gained") * 0.5).alias("yards_gained"),
        pl.Series("varies", [str(i % 7) for i in range(new.height)], dtype=pl.Utf8),
    )
    new = new.with_columns(pl.lit("one", dtype=pl.Utf8).alias("varies"))
    found = qa.drift_findings(new, prev)
    by = {(f["check"], f["locator"].get("column")) for f in found}
    assert ("schema_contract", "period") in by
    assert ("schema_contract", "game_id") in by
    assert ("constant_column", "varies") in by
    assert ("rate_anomaly", "yards_gained") in by
    assert qa.drift_findings(new, None) == []


def test_published_frame_is_best_effort(tmp_path):
    assert qa.published_frame(str(tmp_path / "no-such-release.parquet")) is None


def _summary(season: int, exceeded: bool = False, drift: tuple[str, ...] = ()) -> dict:
    """``drift`` entries are ``check`` or ``check:severity`` (default warn)."""
    return {
        "season": season,
        "games": 300,
        "error_share": 0.2 if exceeded else 0.01,
        "max_error_share": qa.MAX_ERROR_SHARE,
        "threshold_exceeded": exceeded,
        "drift": [dict(zip(("check", "severity"), (c + ":warn").split(":")[:2])) for c in drift],
    }


def test_gate_enforces_from_2021_only():
    assert qa.BLOCKING and qa.BLOCKING_FROM == 2021
    assert qa.gate_failures(_summary(2020, exceeded=True, drift=("schema_contract",))) == []
    assert qa.gate_failures(_summary(2021)) == []
    assert qa.gate_failures(_summary(2021, exceeded=True)) == ["error_share 0.2 > 0.05"]


def test_gate_drift_checks(monkeypatch):
    monkeypatch.delenv(qa.ALLOW_DRIFT_ENV, raising=False)
    drift = ("rate_anomaly", "null_rate", "schema_contract:error")
    assert qa.gate_failures(_summary(2026, drift=drift)) == ["drift null_rate, schema_contract"]
    # a new column (schema_contract warn) and rate_anomaly only report
    assert qa.gate_failures(_summary(2026, drift=("rate_anomaly", "schema_contract"))) == []


def test_real_drift_new_column_reports_dropped_column_blocks(monkeypatch):
    monkeypatch.delenv(qa.ALLOW_DRIFT_ENV, raising=False)
    prev = pl.DataFrame({"a": [1, 2], "b": [1.0, 2.0]})
    added = qa.drift_findings(prev.with_columns(c=pl.lit(1)), prev)
    assert qa.gate_failures({**_summary(2026), "drift": added}) == []
    dropped = qa.drift_findings(prev.drop("b"), prev)
    assert qa.gate_failures({**_summary(2026), "drift": dropped}) == ["drift schema_contract"]


def test_allow_drift_env_lets_a_deliberate_change_publish(monkeypatch):
    monkeypatch.setenv(qa.ALLOW_DRIFT_ENV, "1")
    assert qa.gate_failures(_summary(2026, drift=("schema_contract:error",))) == []
    assert qa.gate_failures(_summary(2026, exceeded=True)) != []  # error share still gates


def test_enforced_season_raises_after_writing_the_summary(tmp_path, monkeypatch):
    monkeypatch.setattr(qa, "MAX_ERROR_SHARE", -1.0)  # any share exceeds
    df = qa.season_qa_frame(_pbp(), processing_version="0.1.4+test")
    (tmp_path / "mfb" / "qa" / "parquet").mkdir(parents=True)
    monkeypatch.setattr(qa, "BLOCKING_MIN_GAMES", 1)  # the fixture has three games
    with pytest.raises(SystemExit) as exc:
        _qa_sidecar(df, 2025, tmp_path)
    assert exc.value.code == qa.GATE_EXIT
    summary = tmp_path / "mfb" / "qa" / "parquet" / "ncaa_mfb_qa_2025_summary.json"
    s = json.loads(summary.read_text())
    assert s["blocking"] is True and s["threshold_exceeded"] is True


def test_a_gate_failure_publishes_nothing(tmp_path, monkeypatch):
    from ncaa_mfb_data_build import cli, publish

    published: list[str] = []
    monkeypatch.setattr(
        publish, "publish_dataset", lambda spec, *a, **k: published.append(spec.name)
    )

    monkeypatch.setattr(qa, "MAX_ERROR_SHARE", -1.0)  # any share exceeds
    monkeypatch.setattr(qa, "BLOCKING_MIN_GAMES", 1)
    qa_df = qa.season_qa_frame(_pbp(), processing_version="0.1.4+test")
    (tmp_path / "mfb" / "qa" / "parquet").mkdir(parents=True)

    def build(spec, season, base, raw, release):
        if spec.name == "qa":  # the real sidecar, so removing the gate turns this red
            cli._qa_sidecar(qa_df, season, base)

    monkeypatch.setattr(cli, "build_dataset", build)
    args = argparse.Namespace(
        raw_root=str(tmp_path),
        season=2026,
        base=str(tmp_path),
        dataset="all",
        publish=True,
        dry_run=False,
    )
    with pytest.raises(SystemExit):
        cli._build(args)
    assert published == []


@pytest.mark.parametrize(
    ("season", "flagged", "rc"), [(2026, 1, 3), (2025, 2, 3), (2024, 3, 0), (2026, 0, 0)]
)
def test_final_score_check_fails_the_run_from_2025(tmp_path, monkeypatch, season, flagged, rc):
    from ncaa_mfb_data_build import cli

    monkeypatch.setattr(cli, "build_dataset", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_write_qa", lambda s, b: flagged)
    args = argparse.Namespace(
        raw_root=str(tmp_path),
        season=season,
        base=str(tmp_path),
        dataset="all",
        publish=False,
        dry_run=False,
    )
    assert cli._build(args) == rc


def test_few_games_only_report():
    few = {**_summary(2026, exceeded=True), "games": qa.BLOCKING_MIN_GAMES - 1}
    assert qa.gate_failures(few) == []


def test_a_dtype_filled_in_from_null_only_reports(monkeypatch):
    monkeypatch.delenv(qa.ALLOW_DRIFT_ENV, raising=False)
    week1 = pl.DataFrame({"a": [1, 2], "b": [None, None]})  # all-null early: dtype Null
    later = pl.DataFrame({"a": [1, 2], "b": [1.5, 2.5]})
    found = qa.drift_findings(later, week1)
    assert any(f["check"] == "schema_contract" and f["severity"] == "error" for f in found)
    assert qa.gate_failures({**_summary(2026), "drift": found}) == []


def test_summary_records_comparison_and_override(tmp_path, monkeypatch):
    monkeypatch.setenv(qa.ALLOW_DRIFT_ENV, "1")
    df = qa.season_qa_frame(_pbp(), processing_version="0.1.4+test")
    (tmp_path / "mfb" / "qa" / "parquet").mkdir(parents=True)
    s = json.loads(_qa_sidecar(df, 2020, tmp_path).read_text())
    assert s["drift_compared"] is False and s["drift_allowed"] is True


def _counts(errors: int, games: int = 100) -> pl.DataFrame:
    none = pl.Series([None] * games, dtype=pl.Utf8)
    ok = [False] * errors + [True] * (games - errors)
    return pl.DataFrame({"ok": ok, "failed_rule_ids": none, "warned_rule_ids": none})


def test_exactly_five_percent_passes_six_holds():
    at = qa.season_summary(_counts(5), 2026, processing_version="x")
    assert at["error_share"] == 0.05 and at["threshold_exceeded"] is False
    assert qa.gate_failures(at) == []
    over = qa.season_summary(_counts(6), 2026, processing_version="x")
    assert qa.gate_failures(over) == ["error_share 0.06 > 0.05"]


def test_a_dropped_null_column_still_blocks(monkeypatch):
    monkeypatch.delenv(qa.ALLOW_DRIFT_ENV, raising=False)
    week1 = pl.DataFrame({"a": [1, 2], "b": [None, None]})
    found = qa.drift_findings(week1.drop("b"), week1)
    assert qa.gate_failures({**_summary(2026), "drift": found}) == ["drift schema_contract"]
