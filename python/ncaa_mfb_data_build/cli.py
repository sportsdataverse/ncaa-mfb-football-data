"""CLI -- ``ncaa_mfb_data_build build --dataset {ds|all} --season YYYY [--publish|--dry-run]``.

Build re-keys the raw repo's per-season parquet onto the release layout
(``mfb/{dataset}/parquet/ncaa_mfb_{dataset}_{season}.parquet`` via
``io.write_dataset``, which also stages the csv.gz release asset and upserts
the manifest). ``--publish`` uploads parquet + csv.gz + rds to the
``ncaa_mfb_{dataset}`` release on sportsdataverse/sportsdataverse-data
(``publish.py``, ported from ncaa-wbb-hoops-data).
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import polars as pl

from ncaa_mfb_data_build._logging import get_logger
from ncaa_mfb_data_build.config import REGISTRY, DatasetSpec, raw_root
from ncaa_mfb_data_build.io import write_dataset

log = get_logger()

_CAT_RE = re.compile(r"player_stats_(.+)\.parquet$")

#: Datasets built from parsed payloads (builders.py); the rest re-key raw parquet.
GAME_GRAIN = {
    "pbp",
    "pbp_cfbfastr",
    "drives",
    "linescore",
    "team_stats",
    "player_stats",
    "officials",
    "qa",
    "player_defense",
}


def build_dataset(
    spec: DatasetSpec,
    season: int,
    base: Path,
    raw: Path,
    *,
    release: bool = False,
) -> pl.DataFrame:
    """Read the raw files for ``(spec, season)``, stamp ``season``, write via ``io``.

    ``season`` is the STARTING year (football convention); the raw tree is keyed
    by the ENDING academic year, so raw paths substitute ``ay = season + 1``.

    Game-grain datasets build from the raw repo's parsed+enriched payloads
    (``mfb/json/``, stage 03) via :mod:`ncaa_mfb_data_build.builders` -- the
    ``-data``-owns-reshaping standard. Reference datasets (teams / schedule /
    rosters) still re-key the raw tree's parquet, which the raw repo owns.
    """
    if spec.name in GAME_GRAIN:
        from ncaa_mfb_data_build import builders

        if spec.name == "qa":
            df = builders.build_validation_qa(season, base)
        elif spec.name == "player_stats":
            df = builders.build_player_stats(season, raw)
        elif spec.name == "player_defense":
            df = builders.build_player_defense(season, raw)
        elif spec.name == "pbp_cfbfastr":
            df = builders.build_pbp_cfbfastr(season, raw)
        else:
            df = builders.build_game_dataset(spec.name, season, raw)
        # player_defense may be empty: games with plays that credit nobody. Its builder
        # raises when the season has no such game.
        if not df.height and spec.name != "player_defense":
            raise FileNotFoundError(
                f"{spec.name} {season}: no parsed payloads under {raw / 'mfb' / 'json'}"
            )
    elif spec.name == "player_crosswalk":
        from ncaa_mfb_data_build import builders

        df = builders.build_player_crosswalk(season, raw)
    else:
        ay = season + 1
        files = sorted((raw / "mfb").glob(spec.raw_glob.format(season=ay)))
        if not files:
            raise FileNotFoundError(
                f"{spec.name} {season} (ay {ay}): no {spec.raw_glob!r} under {raw / 'mfb'}"
            )
        frames = []
        for f in files:
            fdf = pl.read_parquet(f)
            if spec.name == "player_stats":
                fdf = fdf.with_columns(pl.lit(_CAT_RE.search(f.name).group(1)).alias("category"))
            frames.append(fdf)
        df = pl.concat(frames, how="diagonal_relaxed")
    # ALWAYS stamp -- never trust an upstream `season` to agree with the asset
    # name (an asset NAMED _2026 whose rows said 2025 once made sdv-db's
    # season-key check silently ingest 0 rows). With the starting-year standard
    # this matches cfbfastR's own convention, but the stamp stays unconditional
    # so name and column can never drift again.
    df = df.with_columns(pl.lit(season, dtype=pl.Int64).alias("season"))
    write_dataset(df, spec, season, base=base, release=release)
    if spec.name == "qa":
        _qa_sidecar(df, season, base)
    return df


def _qa_sidecar(qa_df: pl.DataFrame, season: int, base: Path) -> Path:
    """Write the QA season ``_summary.json``: the aggregate + the drift gate.

    Drift fails open: when the previous release cannot be read (a season's first
    build, or a network failure) the drift list is empty and ``drift_compared`` in
    the summary is false; the error-share gate still runs. For an enforced season
    (``qa.enforced``) a failing gate exits ``qa.GATE_EXIT`` after the summary is
    written, which stops ``_build`` before it publishes any dataset.
    """
    from ncaa_mfb_data_build import qa

    cf = REGISTRY["pbp_cfbfastr"]
    cf_path = base / "mfb" / cf.name / "parquet" / f"{cf.tag}_{season}.parquet"
    drift: list = []
    prev = None
    if cf_path.is_file():
        prev = qa.published_frame(qa.published_url(cf.tag, cf.tag, season))
        drift = qa.drift_findings(pl.read_parquet(cf_path), prev)
    summary = qa.season_summary(
        qa_df, season, processing_version=qa.processing_version(), drift=drift
    )
    summary["drift_compared"] = prev is not None
    summary["drift_allowed"] = qa.drift_allowed()
    qa.log_summary(summary)
    spec = REGISTRY["qa"]
    out = base / "mfb" / spec.name / "parquet" / f"{spec.tag}_{season}.parquet"
    path = qa.write_summary(summary, qa.summary_path(out))
    failures = qa.gate_failures(summary)
    if failures:
        log.error("qa gate %s: %s -- nothing published", season, "; ".join(failures))
        raise SystemExit(qa.GATE_EXIT)
    return path


def _build(args: argparse.Namespace) -> int:
    from ncaa_mfb_data_build import ingest
    from ncaa_mfb_data_build.builders import NotReady

    raw = args.raw_root or raw_root()
    base = Path(args.base)
    if ingest.is_url(raw):
        published = ingest.published_contest_ids(base, args.season)
        games = args.dataset == "all" or args.dataset in GAME_GRAIN
        raw = ingest.mirror_season(raw, args.season, published=published, games=games)
    else:
        raw = Path(raw)
    names = list(REGISTRY) if args.dataset == "all" else [args.dataset]
    # Build EVERY dataset before uploading any: a builder failing partway must not
    # leave the season half-published (new pbp beside last week's drives).
    # The one exception is a table whose raw input is missing or behind: it is left
    # out, and the others, which don't depend on it, still publish.
    for name in list(names):
        try:
            build_dataset(
                REGISTRY[name], args.season, base, raw, release=args.publish or args.dry_run
            )
        except NotReady as exc:
            if args.dataset != "all":
                raise
            log.warning("%s -- not built or published", exc)
            names.remove(name)
    if args.publish or args.dry_run:
        from ncaa_mfb_data_build import publish

        for name in names:
            if name in publish.PUBLISH_HELD:
                log.info("%s: built, publish held (see publish.PUBLISH_HELD)", name)
                continue
            publish.publish_dataset(REGISTRY[name], args.season, base=base, dry_run=args.dry_run)
    if args.dataset == "all":
        from ncaa_mfb_data_build import qa

        flagged = _write_qa(args.season, base)
        if flagged and args.season >= qa.FINAL_SCORE_BLOCKING_FROM:
            log.error("qa %s: %d game(s) fail the final-score check", args.season, flagged)
            return qa.FINAL_SCORE_EXIT
    return 0


def _write_qa(season: int, base: Path) -> int:
    """Final-score QA frame -> committed ``mfb/qa/`` (small, never released).

    Returns the number of flagged games (final score known and not matched).
    """
    from ncaa_mfb_data_build import builders

    cf_p = base / "mfb" / "pbp_cfbfastr" / "parquet" / f"ncaa_mfb_pbp_cfbfastr_{season}.parquet"
    ls_p = base / "mfb" / "linescore" / "parquet" / f"ncaa_mfb_linescore_{season}.parquet"
    if not (cf_p.is_file() and ls_p.is_file()):
        return 0
    qa = builders.build_qa(season, pl.read_parquet(cf_p), pl.read_parquet(ls_p))
    out = base / "mfb" / "qa" / f"qa_pbp_vs_linescore_{season}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    qa.write_parquet(out)
    ok = (qa.get_column("final_score_match") == True).sum()  # noqa: E712
    unv = qa.get_column("final_score_match").null_count()
    log.info(
        "qa %s: %d/%d exact, %d unverifiable, %d flagged",
        season,
        ok,
        qa.height,
        unv,
        qa.height - ok - unv,
    )
    return int(qa.height - ok - unv)


def _check(args: argparse.Namespace) -> int:
    """Compare each dataset's LOCALLY BUILT seasons against what the release holds.

    Semantics ported from ncaa-wbb-hoops-data: only ``built - live`` is fatal;
    ``GhUnavailable`` exits 2 (could-not-look is not there-are-gaps).
    """
    from ncaa_mfb_data_build.publish import (
        DEFAULT_REPO,
        GhUnavailable,
        published_seasons,
    )

    datasets = list(REGISTRY) if args.dataset == "all" else [args.dataset]
    base = Path(args.base)
    missing_total = 0
    for name in datasets:
        spec = REGISTRY[name]
        built = {
            int(p.stem.rsplit("_", 1)[1])
            for p in (base / "mfb" / spec.name / "parquet").glob(f"{spec.tag}_*.parquet")
            if p.stem.rsplit("_", 1)[1].isdigit()
        }
        try:
            live = published_seasons(spec, repo=args.repo or DEFAULT_REPO)
        except GhUnavailable as exc:
            log.error("cannot audit %s: %s", name, exc)
            return 2
        if args.porcelain:
            for s in sorted(live):
                print(f"{name} {s}")
            continue
        missing = sorted(built - live)
        extra = sorted(live - built)
        missing_total += len(missing)
        status = "OK  " if not missing else "GAP "
        log.info(
            "%s %-15s built=%d published=%d%s%s",
            status,
            name,
            len(built),
            len(live),
            f" MISSING={missing}" if missing else "",
            f" PUBLISHED_ONLY={extra}" if extra else "",
        )
    if missing_total:
        log.error("%d built season(s) are NOT on their release", missing_total)
    return 1 if missing_total else 0


def main(argv: "list[str] | None" = None) -> int:
    ap = argparse.ArgumentParser(prog="ncaa_mfb_data_build", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="raw per-season parquet -> mfb/{dataset}/parquet/ [+ publish]")
    b.add_argument("--dataset", default="all", choices=["all", *REGISTRY])
    b.add_argument(
        "--season", type=int, required=True, help="STARTING year: 2025 = fall-2025 (ay 2026)"
    )
    b.add_argument(
        "--base", default=str(Path(__file__).resolve().parents[2]), help="this repo's root"
    )
    b.add_argument(
        "--raw-root",
        default=None,
        help="checkout path or https base (overrides $NCAA_MFB_RAW_ROOT / ../ncaa-mfb-football-raw)",
    )
    g = b.add_mutually_exclusive_group()
    g.add_argument("--publish", action="store_true", help="upload parquet+csv+rds to the release")
    g.add_argument(
        "--dry-run", action="store_true", help="stage release assets, log would-be uploads"
    )
    b.set_defaults(func=_build)

    c = sub.add_parser("check", help="audit built seasons against what each release actually holds")
    c.add_argument("--dataset", default="all", choices=["all", *REGISTRY])
    c.add_argument("--base", default=str(Path(__file__).resolve().parents[2]))
    c.add_argument("--repo", default=None)
    c.add_argument(
        "--porcelain",
        action="store_true",
        help="print '<dataset> <season>' per published unit (resume index)",
    )
    c.set_defaults(func=_check)

    args = ap.parse_args(argv)
    return args.func(args)
