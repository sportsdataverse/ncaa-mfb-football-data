# ncaa-mfb-football-data

Python producer for the **NCAA football (MFB)** release datasets built from
`stats.ncaa.org`. Mirrors [`ncaa-mbb-hoops-data`](https://github.com/sportsdataverse/ncaa-mbb-hoops-data)
/ [`ncaa-wbb-hoops-data`](https://github.com/sportsdataverse/ncaa-wbb-hoops-data).

Pipeline: `stats.ncaa.org -> ncaa-mfb-football-raw -> ncaa-mfb-football-data [HERE] -> sportsdataverse-data`

**Status: live.** This repo owns the reshape stage (the WBB/MBB standard):
game-grain datasets build from the raw repo's parsed+enriched
`mfb/json/{contest_id}.json.gz` payloads (stage 03 -- espn_game_id and team
ids included); reference datasets (teams/schedule/rosters) re-key the raw
tree's parquet. Publishing (parquet + csv.gz + rds per season, ported from
`ncaa-wbb-hoops-data`) uploads to `sportsdataverse/sportsdataverse-data`.
Numbered `python/ncaa_mfb_NN_{dataset}_creation.py` shims mirror the twins;
`tests/test_stage_inventory.py` gates the set and order. A per-season QA
frame (final-score parity incl. the name-blind `scores_match`) is committed
under `mfb/qa/` and never released.

## ncaa-mfb-football workflow diagram

```mermaid
  graph LR;
    S[stats.ncaa.org]-->A[ncaa-mfb-football-raw];
    A[ncaa-mfb-football-raw]-->B[ncaa-mfb-football-data];
    B[ncaa-mfb-football-data]-->C1[ncaa_mfb_teams];
    B[ncaa-mfb-football-data]-->C2[ncaa_mfb_schedule];
    B[ncaa-mfb-football-data]-->C3[ncaa_mfb_rosters];
    B[ncaa-mfb-football-data]-->C4[ncaa_mfb_pbp];
    B[ncaa-mfb-football-data]-->C5[ncaa_mfb_pbp_cfbfastr];
    B[ncaa-mfb-football-data]-->C6[ncaa_mfb_team_stats];
    B[ncaa-mfb-football-data]-->C7[ncaa_mfb_player_stats];
    B[ncaa-mfb-football-data]-->C8[ncaa_mfb_drives];
    B[ncaa-mfb-football-data]-->C9[ncaa_mfb_officials];
    B[ncaa-mfb-football-data]-->C10[ncaa_mfb_linescore];
    B[ncaa-mfb-football-data]-->C12[ncaa_mfb_player_defense];
```

```mermaid
flowchart TB;
    subgraph A[ncaa-mfb-football-raw];
        direction TB;
        A0[scripts/run_backfill_all.sh]-->A1[python/ncaa_mfb_01_schedules_scrape.py];
        A1[python/ncaa_mfb_01_schedules_scrape.py]-->A2[python/ncaa_mfb_02_games_scrape.py];
        A2[python/ncaa_mfb_02_games_scrape.py]-->A3[python/ncaa_mfb_03_games_parse.py];
        A3[python/ncaa_mfb_03_games_parse.py]-->A4[python/ncaa_mfb_04_rosters_scrape.py];
        A4[python/ncaa_mfb_04_rosters_scrape.py]-->A5[python/ncaa_mfb_05_datasets_build.py];
        A5[python/ncaa_mfb_05_datasets_build.py]-->A6[python/ncaa_mfb_06_xwalk_build.py];
    end;

    subgraph B[ncaa-mfb-football-data];
        direction TB;
        B0[scripts/run_build.sh]-->B1[python/ncaa_mfb_01_teams_creation.py];
        B1[python/ncaa_mfb_01_teams_creation.py]-->B2[python/ncaa_mfb_02_schedule_creation.py];
        B2[python/ncaa_mfb_02_schedule_creation.py]-->B3[python/ncaa_mfb_03_rosters_creation.py];
        B3[python/ncaa_mfb_03_rosters_creation.py]-->B4[python/ncaa_mfb_04_pbp_creation.py];
        B4[python/ncaa_mfb_04_pbp_creation.py]-->B5[python/ncaa_mfb_05_pbp_cfbfastr_creation.py];
        B5[python/ncaa_mfb_05_pbp_cfbfastr_creation.py]-->B6[python/ncaa_mfb_06_team_stats_creation.py];
        B6[python/ncaa_mfb_06_team_stats_creation.py]-->B7[python/ncaa_mfb_07_player_stats_creation.py];
        B7[python/ncaa_mfb_07_player_stats_creation.py]-->B8[python/ncaa_mfb_08_drives_creation.py];
        B8[python/ncaa_mfb_08_drives_creation.py]-->B9[python/ncaa_mfb_09_officials_creation.py];
        B9[python/ncaa_mfb_09_officials_creation.py]-->B10[python/ncaa_mfb_10_linescore_creation.py];
        B10[python/ncaa_mfb_10_linescore_creation.py]-->B11[python/ncaa_mfb_11_qa_creation.py];
        B11[python/ncaa_mfb_11_qa_creation.py]-->B12[python/ncaa_mfb_12_player_defense_creation.py];
    end;

    subgraph C[sportsdataverse-data Releases];
        direction TB;
        C1[ncaa_mfb_teams];
        C2[ncaa_mfb_schedule];
        C3[ncaa_mfb_rosters];
        C4[ncaa_mfb_pbp];
        C5[ncaa_mfb_pbp_cfbfastr];
        C6[ncaa_mfb_team_stats];
        C7[ncaa_mfb_player_stats];
        C8[ncaa_mfb_drives];
        C9[ncaa_mfb_officials];
        C10[ncaa_mfb_linescore];
        C12[ncaa_mfb_player_defense];
    end;

    A-->B;
    B-->C;
```

`scripts/run_backfill_all.sh` (raw) and `scripts/run_build.sh` +
`scripts/run_publish.sh` (data) are the drivers. Stage numbers are intended
build order, not run order.

[ncaa-mfb-football-raw repository (source: stats.ncaa.org)](https://github.com/sportsdataverse/ncaa-mfb-football-raw)

[ncaa-mfb-football-data repository (source: stats.ncaa.org)](https://github.com/sportsdataverse/ncaa-mfb-football-data)

[cfbfastR-cfb-raw repository (source: ESPN)](https://github.com/sportsdataverse/cfbfastR-cfb-raw)

[cfbfastR-cfb-data repository (source: ESPN)](https://github.com/sportsdataverse/cfbfastR-cfb-data)

## Input contract

This repo consumes the committed output of
[`ncaa-mfb-football-raw`](https://github.com/sportsdataverse/ncaa-mfb-football-raw):
its reference parquet (stage 05) and its parsed + ESPN-enriched per-game payloads
(stage 03, parsing via sdv-py `cfb_ncaa_pbp` / `cfb_ncaa_box`).
`NCAA_MFB_RAW_ROOT` is either a checkout (local default `../ncaa-mfb-football-raw`)
or an https base. On CI it is the raw repo's `raw.githubusercontent.com` base:
`ingest.mirror_season` fetches exactly one season's files (games enumerated from
the schedule parquet's `contest_id`, never a directory listing) into the
gitignored `.ncaa_mfb_raw_cache/`. The raw repo is never cloned.

| raw path (`{ay}` = ENDING academic year) | release dataset |
| --- | --- |
| `mfb/teams/parquet/{ay}_div{11,12}.parquet` | `teams` (concat; `division` 11=FBS, 12=FCS) |
| `mfb/schedules/parquet/{ay}.parquet` | `schedule` (one row per team-game, `contest_id`) |
| `mfb/rosters/parquet/{ay}.parquet` | `rosters` (stats.ncaa.org `player_id`) |
| `mfb/json/{contest_id}.json.gz` (per game) | `pbp`, `pbp_cfbfastr` (via sdv-py `to_cfbfastr`, then `add_ep_wp` for EP / WP), `team_stats`, `player_stats` (`category` from the payload key), `drives`, `officials`, `linescore`, `player_defense` (only when every game of the season carries it; see below) |
| *(none — reads the built `pbp_cfbfastr` parquet)* | `qa` (validation verdict per game, a pre-publish gate from 2021; see below) |

`contest_id` / `team_id` / `player_id` are NCAA **string** ids and stay `Utf8`.
`mfb/qa/qa_pbp_vs_linescore_{season}.parquet` (final-score QA, built here with
`--dataset all`) is committed but not released.

### `player_defense` — counted from the play text

One row per team, player and game with at least one tackle for loss, sack,
hurry, pass breakup, forced fumble or fumble recovery. The raw repo's stage 03
counts them (sdv-py `cfb_ncaa_player_defense`) into each parsed game, so games
parsed before that have no such table. A season with any such game is not built
or published, because its totals would look whole and be short: `--dataset all`
logs how many games lack it and publishes the other datasets as usual, and
`--dataset player_defense` fails. To fill a season in, run the raw repo's
`scripts/run_03_parse.sh --academic-year {season + 1} --force`. A local build that
reads the raw repo over https keeps the games it fetched, so clear its cache first
(`.ncaa_mfb_raw_cache/`, or the folder `$NCAA_MFB_CACHE` names); GitHub Actions
starts without one.

### `qa` — data-integrity gate

`ncaa_mfb_qa_{season}` is one row per game: the verdict of sdv-py's
`sportsdataverse.validation.validate_game()` over that game's slice of the built
`pbp_cfbfastr` frame. The mapper output is cfbfastR-shaped, so the gate runs with
`league="cfb"`, `source="ncaa"`.

| col | type | meaning |
| --- | --- | --- |
| `game_id` | Int64 | stats.ncaa.org contest id, as `pbp_cfbfastr` carries it |
| `league` / `source` | Utf8 | always `cfb` / `ncaa` |
| `season` | Int64 | season (starting year) |
| `processing_version` | Utf8 | `<sportsdataverse version>+<git sha>` that mapped the plays |
| `n_rows` | Int64 | plays validated |
| `ok` | Boolean | `true` when no rule fired at `error` severity |
| `n_errors` / `n_warnings` | Int64 | rules fired per severity |
| `failed_rule_ids` / `warned_rule_ids` | Utf8 | comma-joined rule ids (flat string so parquet/csv/rds share one schema) |
| `built_at` | Utf8 | UTC timestamp |

Each season also ships `ncaa_mfb_qa_{season}_summary.json`: the season aggregate
(`games`, `games_error_free`, `error_free_share`, `max_error_share`,
`threshold_exceeded`, `blocking`, `counts_by_rule`) plus the pre-publish **drift**
findings — `schema_contract`, `null_rate`, `constant_column` and `rate_anomaly`
against the previously published `ncaa_mfb_pbp_cfbfastr` season asset.

**From 2021 on, QA fails the build before anything is published**
(`qa.BLOCKING_FROM`; earlier seasons only report): an `error_share` over
`MAX_ERROR_SHARE`, a `null_rate` or `constant_column` drift finding, or a
`schema_contract` error (a dropped column or changed dtype) raises after the summary is
written; a new column and `rate_anomaly` only report. For a deliberate schema or data
change, run once with `NCAA_MFB_QA_ALLOW_DRIFT=1` (drift then only reports; the workflow's
`allow_drift` dispatch input sets it; a `repository_dispatch` run never does). From 2025
on, a game failing the final-score check fails the run with exit 3, after publishing.
A held season exits 4. Seasons under 100 games only report on the error share. The
gate holds back `--dataset all` builds (the daily job, `run_publish.sh`); a single
`--dataset X --publish` build and `run_historical_publish.sh` (per dataset) are not
gated. Drift fails open when the previous release cannot be read (`drift_compared`
false in the summary); `drift_allowed` records the override.
The evidence per check is in the comment above `qa.BLOCKING`.
`MAX_ERROR_SHARE` (0.05, ratcheted down from 0.85 on the R5 2026 republish: 336/340
games error-free, `error_share` 0.0118, after sdv-py #560 closed
`flags.no_play_counted_as_attempt` and `flags.no_play_yardage_credited`) is a ratchet
target lowered only with a ledger entry. Since sdv-py #556 gave `source="ncaa"` its
own column aliases and an explicit not-applicable scope, every rule either evaluates or
is declared not applicable (47 at the locked sdv-py: timeouts, the EP/WP/EPA rules the
NCAA frame cannot support, box and the ESPN-only fields). Since sdv-py #1659, six EP/WP
rules evaluate on the `add_ep_wp` columns (`ep.start_range`, `ep.end_range_non_scoring`,
`ep.offense_td_end_not_realized`, `wp.wp_before_range`, `wp.wp_after_range`,
`wp.home_wp_continuity`). `ep.offense_td_end_not_realized` is capped at warn for this
source, which credits some tries to the wrong team, so it never counts toward the error share. Nothing goes unaccounted for — a skipped rule is listed in the report's
`not_applicable`, never passed.

**Season convention: STARTING year** — the football standard (cfbfastR / cfb /
nfl): `season = 2025` is the fall-2025 season, `2026` is the season kicking off
in fall 2026. The raw tree is keyed by stats.ncaa.org's ENDING academic year
(`mfb/*/parquet/{ay}*`, ay = season + 1); this build is the ONLY place that
re-keys, so the two conventions never mix downstream.

## Output contract

- **parquet**: committed in-repo under `mfb/{dataset}/parquet/` as
  `ncaa_mfb_{dataset}_{season}.parquet`, every frame stamped with `season`
  (Int64, ending year). The `ncaa_mfb_` prefix matches the release tag.
- **parquet + csv.gz + rds**: release assets on
  `sportsdataverse/sportsdataverse-data`, tagged `ncaa_mfb_{dataset}`, staged
  under the gitignored `mfb/_release_build/` (`io.py` / `rds.py` / `publish.py`,
  ported from `ncaa-wbb-hoops-data` — per-file `gh release upload --clobber`,
  create-if-missing, `GhUnavailable` resume semantics).

## Run order

In season this runs itself: every push to `ncaa-mfb-football-raw` (its daily
droplet capture) dispatches `.github/workflows/daily_ncaa_mfb_data.yml`, which runs
the processor for the season named in the raw commit subject:

```bash
bash scripts/daily_ncaa_mfb_data_processor.sh -s 2026            # build + publish + commit, raw over https
bash scripts/daily_ncaa_mfb_data_processor.sh -s 2026 --dry-run  # stage release assets, upload nothing
NCAA_MFB_RAW_ROOT=../ncaa-mfb-football-raw bash scripts/daily_ncaa_mfb_data_processor.sh -s 2026 --no-publish
tail -f logs/ncaa_mfb_data_2026.log                              # live watch
```

By hand:

```bash
uv sync --frozen
SEASON=2025 bash scripts/run_build.sh                  # all datasets
SEASON=2025 DATASET=pbp_cfbfastr bash scripts/run_build.sh
# or directly:
uv run python -m ncaa_mfb_data_build build --dataset all --season 2025

# publish one season (build + stage csv.gz/rds + gh upload):
SEASON=2025 bash scripts/run_publish.sh
# full-history sweep (resumable; DRY_RUN=1 to stage without uploading):
bash scripts/run_historical_publish.sh                 # 2025 down to 2013
# audit built seasons vs what each release actually holds:
uv run python -m ncaa_mfb_data_build check
```

`NCAA_MFB_RAW_ROOT` defaults to `../ncaa-mfb-football-raw` for these. Backfill
= the same command with another `--season` (the raw repo must hold that season's
reference parquet and parsed payloads first — see its RUNBOOK). A whole range on
CI: run `daily_ncaa_mfb_data.yml` by hand with `start_year` / `end_year`.

## Tests

```bash
uv run pytest -q
uv run ruff check python tests
```

Hermetic: `tests/test_build.py` fabricates a raw tree in `tmp_path`.

## Repository layout

<!-- BEGIN GENERATED: layout -->

```
ncaa-mfb-football-data/
├── mfb/
│   ├── drives/
│   ├── linescore/
│   ├── officials/
│   ├── pbp/
│   ├── pbp_cfbfastr/
│   ├── player_stats/
│   ├── qa/
│   ├── rosters/
│   └── … 3 more
├── python/   # Python pipeline stages, numbered in build order
│   ├── ncaa_mfb_data_build/
│   ├── ncaa_mfb_01_teams_creation.py
│   ├── ncaa_mfb_02_schedule_creation.py
│   ├── ncaa_mfb_03_rosters_creation.py
│   ├── ncaa_mfb_04_pbp_creation.py
│   ├── ncaa_mfb_05_pbp_cfbfastr_creation.py
│   ├── ncaa_mfb_06_team_stats_creation.py
│   ├── ncaa_mfb_07_player_stats_creation.py
│   ├── ncaa_mfb_08_drives_creation.py
│   ├── ncaa_mfb_09_officials_creation.py
│   └── ncaa_mfb_10_linescore_creation.py
├── scripts/   # bash drivers (the daily/weekly entry points)
│   ├── run_build.sh
│   ├── run_historical_publish.sh
│   └── run_publish.sh
└── tests/   # test suite
    ├── test_build.py
    ├── test_io.py
    ├── test_publish.py
    └── test_stage_inventory.py
```

<!-- END GENERATED: layout -->

## Reports & explainers

<!-- BEGIN GENERATED: reports -->

| Report | What it is | Last updated |
|---|---|---|
| _none yet_ | — | — |

<!-- END GENERATED: reports -->

## Automation & status

<!-- BEGIN GENERATED: status -->

| workflow | schedule | last run |
|---|---|---|
| [![orphan_scripts.yml](https://github.com/sportsdataverse/ncaa-mfb-football-data/actions/workflows/orphan_scripts.yml/badge.svg)](https://github.com/sportsdataverse/ncaa-mfb-football-data/actions/workflows/orphan_scripts.yml) | on push / PR / dispatch | 2026-08-24 |
| [![tests.yml](https://github.com/sportsdataverse/ncaa-mfb-football-data/actions/workflows/tests.yml/badge.svg)](https://github.com/sportsdataverse/ncaa-mfb-football-data/actions/workflows/tests.yml) | on push / PR / dispatch | 2026-08-24 |

| release tag | assets | size | last publish |
|---|---:|---:|---|
| [`ncaa_mfb_teams`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_teams) | 39 | 0.1 MB | 2026-08-24 |
| [`ncaa_mfb_schedule`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_schedule) | 39 | 2.2 MB | 2026-08-24 |
| [`ncaa_mfb_rosters`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_rosters) | 39 | 18.5 MB | 2026-08-24 |
| [`ncaa_mfb_pbp`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_pbp) | 39 | 388.6 MB | 2026-08-24 |
| [`ncaa_mfb_pbp_cfbfastr`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_pbp_cfbfastr) | 39 | 760.7 MB | 2026-08-24 |
| [`ncaa_mfb_team_stats`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_team_stats) | 39 | 78.1 MB | 2026-08-24 |
| [`ncaa_mfb_player_stats`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_player_stats) | 39 | 30.3 MB | 2026-08-24 |
| [`ncaa_mfb_drives`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_drives) | 39 | 21.1 MB | 2026-08-24 |
| [`ncaa_mfb_officials`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_officials) | 39 | 1.9 MB | 2026-08-24 |
| [`ncaa_mfb_linescore`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_linescore) | 39 | 2.9 MB | 2026-08-24 |

<!-- END GENERATED: status -->

### How a season gets published

`ncaa-mfb-football-raw`'s daily droplet cron captures, builds its reference
frames and crosswalk, parses, and pushes one `MFB Raw Update (Start: Y End: Y)`
commit. Its `ncaa_mfb_data_trigger.yml` forwards that subject as a
`repository_dispatch` (`daily_ncaa_mfb_data`), and `daily_ncaa_mfb_data.yml` here
rebuilds season `Y` from the raw repo over https and publishes it.

There is deliberately **no cron** here: the raw repo pushes when its capture moves,
so a schedule would only republish identical assets. Until 2026-09-17 there was no
workflow at all. The build could only read a sibling raw checkout, and publishing
was manual. Fall 2026 sat unpublished for that reason until the https input path
and the dispatch chain landed.

The `timestamp.*` / `package_function.*` sidecars for the 2013–2025 seasons were
back-filled once, each stamped with the `updated_at` of its own newest asset
rather than the time of the back-fill.

## Consumers

The packages that read what this repo produces:

- **R:** [cfbfastR](https://cfbfastR.sportsdataverse.org) — docs at <https://cfbfastR.sportsdataverse.org>
- **Python:** [`sportsdataverse.cfb (cfb_ncaa_*)`](https://github.com/sportsdataverse/sportsdataverse-py) — docs at <https://py.sportsdataverse.org>

## Stage inventory

Every numbered pipeline stage in `python/` (auto-listed; run subsets with the `scripts/*.sh` drivers by number or name):

- `python/ncaa_mfb_01_teams_creation.py`
- `python/ncaa_mfb_02_schedule_creation.py`
- `python/ncaa_mfb_03_rosters_creation.py`
- `python/ncaa_mfb_04_pbp_creation.py`
- `python/ncaa_mfb_05_pbp_cfbfastr_creation.py`
- `python/ncaa_mfb_06_team_stats_creation.py`
- `python/ncaa_mfb_07_player_stats_creation.py`
- `python/ncaa_mfb_08_drives_creation.py`
- `python/ncaa_mfb_09_officials_creation.py`
- `python/ncaa_mfb_10_linescore_creation.py`
- `python/ncaa_mfb_11_qa_creation.py`
- `python/ncaa_mfb_12_player_defense_creation.py`

## License

The data in this repository and its releases is licensed under the [Creative Commons Attribution 4.0 International license (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/); see [LICENSE](LICENSE). You may share and adapt SportsDataverse's part of it for any purpose, including commercially, as long as you give credit. Suggested credit: "Data: SportsDataverse (sportsdataverse.org), CC BY 4.0."

The license covers SportsDataverse's rights in the data: how it was collected, cleaned, joined and modeled. It doesn't grant rights a source holds itself, such as league or team names and logos or a provider's own terms, and it doesn't cover betting lines or odds that appear in the data.

How this applies to private research, commercial use and upstream providers' terms: see [DATA-USE.md](https://github.com/sportsdataverse/sportsdataverse-data/blob/main/DATA-USE.md).
