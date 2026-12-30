# Building and publishing

What a build reads, what it needs to upload, and the checks a season must pass. The [README](../README.md) has the
commands.

## Inputs

`NCAA_MFB_RAW_ROOT` says where the raw files are: a checkout of `ncaa-mfb-football-raw` (`../ncaa-mfb-football-raw`
for the `run_*` scripts) or its `raw.githubusercontent.com` address, which the daily job uses. Over https, a build
fetches one season's files into `.ncaa_mfb_raw_cache/`, which git ignores. It never clones the raw repository.

| Raw path (`{ay}` is the ending school year) | Tables built from it |
|---|---|
| `mfb/teams/parquet/{ay}_div11.parquet` and `_div12.parquet` | `teams` |
| `mfb/schedules/parquet/{ay}.parquet` | `schedule` |
| `mfb/rosters/parquet/{ay}.parquet` | `rosters`, and the names in `player_crosswalk` |
| `mfb/xwalk/espn_athlete_id/{ay}.json` | `player_crosswalk` |
| `mfb/json/{contest_id}.json.gz` | `pbp`, `pbp_cfbfastr`, `team_stats`, `player_stats`, `drives`, `officials`, `linescore`, `player_defense` (only when every game of the season carries it) |
| None. It reads the finished `pbp_cfbfastr` | `qa` |

## Formats

- Parquet files are written to `mfb/{table}/parquet/ncaa_mfb_{table}_{season}.parquet` and committed.
  `mfb/{table}/manifest.csv` lists the seasons.
- A publish also makes a gzipped CSV and an RDS file in `mfb/_release_build/`, which git ignores.
- The RDS file needs R with the `arrow` package. It looks for `Rscript` in `SDV_RSCRIPT`, then `RSCRIPT`, then on the
  path. Without it the Parquet and CSV files still go up, with a warning.
- `mfb/qa/qa_pbp_vs_linescore_{season}.parquet` compares each game's last score in the plays with the line score. It
  is committed but not released.

## Player defense

`player_defense` has one row per team, player and game with at least one tackle for loss, sack, hurry, pass breakup, forced
fumble or fumble recovery. The raw repository's stage 03 counts them from the play text into each parsed game, so games
parsed before that have no such table.

A season with any such game isn't built or published, because its totals would look whole and be short. `--dataset all`
logs how many games lack the counts and publishes the other tables as usual; `--dataset player_defense` fails. To fill a
season in, run `scripts/run_03_parse.sh --academic-year {season + 1} --force` in the raw repository.

A local build that reads the raw repository over https keeps the games it fetched, so clear its cache first
(`.ncaa_mfb_raw_cache/`, or the folder `NCAA_MFB_CACHE` names). GitHub Actions starts without one.

## Credentials

Uploads go through the GitHub CLI and need a token that can write to `sportsdataverse-data`. `scripts/run_publish.sh`
takes it from `GH_TOKEN`, `GITHUB_PAT` or `SDV_GH_TOKEN`, or from `~/.Renviron`. A build without publishing needs none.

## The checks before a publish

Every game's `pbp_cfbfastr` rows go through `validate_game()` from `sportsdataverse-py`. The results are the
`ncaa_mfb_qa` table, one row per game with the rules it failed, and a `_summary.json` beside it.

From 2021 on, `--dataset all` stops before uploading anything when:

- more than 5% of the season's games have an error, or
- a column has many more empty values than in the published release, or now holds one value throughout, or
- a column has gone, or changed its type. A new column is only reported.

| Exit code | Meaning |
|---|---|
| 3 | A game from 2025 or later fails the final score check. The season is still published when publishing was on |
| 4 | Held by the checks. Nothing was uploaded, and the daily job commits only the summary |

- Seasons before 2021 are only reported on.
- With fewer than 100 games so far, the 5% rule only reports. The two column checks still hold a season.
- If the last release can't be read, the comparison with it is skipped.
- When the raw data is read over HTTPS, a game of the last committed build that answers "not found" is asked for again for
  about five minutes. If it is still absent, the season fails and nothing is uploaded (exit code 1). For a game that really
  was withdrawn, set `NCAA_MFB_ALLOW_MISSING=1`, or `allow_missing` in the workflow.
- For a change to the columns that is meant, set `NCAA_MFB_QA_ALLOW_DRIFT=1`, or `allow_drift` in the workflow.
- Publishing a single table goes around these checks, except `--dataset qa`, which runs them and can stop with 4.
- `scripts/run_historical_publish.sh` goes around them too.

## Rebuilding the history

`scripts/run_historical_publish.sh` works from the newest season (`START`, default 2025) back to the oldest (`END`,
default 2013). It skips every table and season whose Parquet file is already here and in its manifest, so on an
up-to-date checkout it does nothing unless you set `FORCE=1`. `DATASETS="pbp drives"` limits the tables and
`DRY_RUN=1` uploads nothing.
