# **ncaa-mfb-football-data** <a href='https://py.sportsdataverse.org'><img alt="sportsdataverse-py logo" src='https://raw.githubusercontent.com/sportsdataverse/sportsdataverse-py/main/docs/static/img/sdv-py-logo.png' align="right" width="20%" min-width="100px"/></a>

**NCAA Division I football tables from stats.ncaa.org, FBS and FCS, 2013 to the current season.**

<!-- badges: start -->

[![tests](https://img.shields.io/github/actions/workflow/status/sportsdataverse/ncaa-mfb-football-data/tests.yml?branch=main&label=tests&logo=github&style=for-the-badge)](https://github.com/sportsdataverse/ncaa-mfb-football-data/actions/workflows/tests.yml?query=branch%3Amain)
[![daily build](https://img.shields.io/github/actions/workflow/status/sportsdataverse/ncaa-mfb-football-data/daily_ncaa_mfb_data.yml?branch=main&label=daily%20build&logo=github&style=for-the-badge)](https://github.com/sportsdataverse/ncaa-mfb-football-data/actions/workflows/daily_ncaa_mfb_data.yml?query=branch%3Amain)
[![orphan scripts](https://img.shields.io/github/actions/workflow/status/sportsdataverse/ncaa-mfb-football-data/orphan_scripts.yml?branch=main&label=orphan%20scripts&logo=github&style=for-the-badge)](https://github.com/sportsdataverse/ncaa-mfb-football-data/actions/workflows/orphan_scripts.yml?query=branch%3Amain)
[![License: CC BY 4.0](https://img.shields.io/badge/License-CC%20BY%204.0-blue.svg?style=for-the-badge)](https://github.com/sportsdataverse/ncaa-mfb-football-data/blob/main/LICENSE)
[![Contributors](https://img.shields.io/github/contributors/sportsdataverse/ncaa-mfb-football-data?style=for-the-badge)](https://github.com/sportsdataverse/ncaa-mfb-football-data/graphs/contributors)
[![GitHub stars](https://img.shields.io/github/stars/sportsdataverse/ncaa-mfb-football-data?logo=github&style=for-the-badge)](https://github.com/sportsdataverse/ncaa-mfb-football-data)
[![X Follow](https://img.shields.io/twitter/follow/SportsDataverse?color=blue&label=%40SportsDataverse&logo=x&style=for-the-badge)](https://x.com/SportsDataverse)

<!-- badges: end -->

Play-by-play, drives, team and player stats, schedules, rosters, officials and line scores, built from the
stats.ncaa.org pages saved in [`ncaa-mfb-football-raw`](https://github.com/sportsdataverse/ncaa-mfb-football-raw).
This repository makes no requests to that site. Ids are the ones stats.ncaa.org uses, with ESPN game ids beside them where
a match was found. For ESPN's own tables, see [`cfbfastR-cfb-data`](https://github.com/sportsdataverse/cfbfastR-cfb-data).

It is an unofficial dataset. A few games have no play-by-play on the site, so a season can be short of its schedule.

## **Pipeline diagram**

```mermaid
flowchart LR
  R[ncaa-mfb-football-raw<br/>one JSON file per game] --> B[ncaa_mfb_data_build<br/>stages 01 to 10 and 12]
  X[teams, schedules, rosters<br/>and ESPN ids] --> B
  B --> P[mfb/*/parquet<br/>one file per season]
  P --> Q[11 qa<br/>checks every game with plays]
  Q -->|passes| U[sportsdataverse-data releases<br/>Parquet, CSV and RDS]
  U --> C[sportsdataverse-py, cfbfastR]
```

## **What it produces**

Every release so far covers 2013 to 2026, with one file per season.

| Stage | Release | What a row is | Notes |
|---|---|---|---|
| 01 | [`ncaa_mfb_teams`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_teams) | One team | 265 teams in 2025, with `division` 11 for FBS and 12 for FCS |
| 02 | [`ncaa_mfb_schedule`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_schedule) | One team in one game | Result, score and attendance |
| 03 | [`ncaa_mfb_rosters`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_rosters) | One player on one team | Position, class, height, weight, hometown, games |
| 04 | [`ncaa_mfb_pbp`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_pbp) | One play | The site's play text, parsed |
| 05 | [`ncaa_mfb_pbp_cfbfastr`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_pbp_cfbfastr) | One play | The same plays in `cfbfastR`'s columns, with EPA and win probability |
| 06 | [`ncaa_mfb_team_stats`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_team_stats) | One stat in one period, with a value for each team |  |
| 07 | [`ncaa_mfb_player_stats`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_player_stats) | One player in one stat category | The numbers start in 2020. Earlier seasons have only names, numbers and positions |
| 08 | [`ncaa_mfb_drives`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_drives) | One drive |  |
| 09 | [`ncaa_mfb_officials`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_officials) | One official in one game | Full crews through 2020; the site lists fewer after that, about one a game in 2025 |
| 10 | [`ncaa_mfb_linescore`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_linescore) | One team in one period |  |
| 11 | [`ncaa_mfb_qa`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_qa) | One game | Whether the game's plays pass the checks |
| 12 | [`ncaa_mfb_player_defense`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_player_defense) | One player in one game | Tackles for loss, sacks, hurries, pass breakups, fumbles forced and recovered, counted from the play text. A season is built once all its games carry the counts ([how](docs/BUILDING.md#player-defense)) |
| 13 | [`ncaa_mfb_player_crosswalk`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_player_crosswalk) | One player on one team | The player's ESPN athlete id, matched on name and number within a team. A player without one has the reason |

- **A season is the year it starts in**: `2025` is fall 2025, bowls and playoff included. The raw repository uses the
  ending school year, so the same season is `2026` there.
- Releases carry Parquet, gzipped CSV and RDS files. The Parquet files are also committed here under
  `mfb/{table}/parquet/`.
- Overtime plays aren't on the site's play-by-play pages. `pbp_cfbfastr` has one rebuilt row per overtime drive, marked
  `ot_synthesized`.

### **Join keys**

The stats.ncaa.org ids are not ESPN ids.

| Column | Joins to |
|---|---|
| `contest_id` | The game, in every table except `teams` and `rosters`. Text. `pbp_cfbfastr` and `qa` carry the same number as an integer named `game_id` |
| `team_id` | The team in `teams`, `schedule` and `rosters`. Text, and new every season. **In `player_stats` it is a different id**, made for that one game, and it matches no other table |
| `player_id` | The player in `rosters`. Text, and new every season. `player_stats` has no player id: join `schedule` on `contest_id` to get the game's teams, then `rosters` on its `team_id` with `name` equal to `player_name`. For 2025 that finds 95% of the players |
| `espn_game_id` | `game_id` in the ESPN tables. Text, so cast it first. Empty where no ESPN game matched |

## **Usage**

### **Load a table**

With [`sportsdataverse-py`](https://py.sportsdataverse.org):

```python
from sportsdataverse.cfb import load_ncaa_mfb_pbp_cfbfastr, load_ncaa_mfb_rosters

plays = load_ncaa_mfb_pbp_cfbfastr(seasons=[2025])
plays.shape  # (309797, 158)

rosters = load_ncaa_mfb_rosters(seasons=[2025])
rosters.shape  # (29206, 16)
```

With [`cfbfastR`](https://cfbfastR.sportsdataverse.org) 3.0.0 or newer:

```r
plays <- cfbfastR::load_ncaa_mfb_pbp_cfbfastr(seasons = 2025)
```

Every release listed above except `ncaa_mfb_qa` has a loader in both packages, named `load_` and then the release name.

### **Build a season**

Clone [`ncaa-mfb-football-raw`](https://github.com/sportsdataverse/ncaa-mfb-football-raw) beside this repository, or set
`NCAA_MFB_RAW_ROOT` to a copy elsewhere or to its `raw.githubusercontent.com` address.

```sh
uv sync --frozen
SEASON=2025 bash scripts/run_build.sh                         # every table, written to mfb/, no upload
SEASON=2025 DATASET=pbp_cfbfastr bash scripts/run_build.sh    # one table
```

| To do this | Run | Uploads? |
|---|---|---|
| Build and publish one season | `SEASON=2025 bash scripts/run_publish.sh` | **Yes**, it replaces that season's files |
| Do what the daily job does | `bash scripts/daily_ncaa_mfb_data_processor.sh -s 2026` | **Yes**, and it commits and pushes `mfb/`. `--dry-run` or `--no-publish` does neither |
| Compare the seasons here with the releases | `uv run python -m ncaa_mfb_data_build check` | No, but it needs `gh` signed in |
| Rebuild every season | `START=2026 FORCE=1 DRY_RUN=1 bash scripts/run_historical_publish.sh` | **Yes** without `DRY_RUN=1`, and the checks can't stop it |

[docs/BUILDING.md](docs/BUILDING.md) has the inputs, the credentials, the file formats and the checks a season must pass.

## **Repository layout**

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
│   ├── ncaa_mfb_10_linescore_creation.py
│   ├── ncaa_mfb_11_qa_creation.py
│   ├── ncaa_mfb_12_player_defense_creation.py
│   └── ncaa_mfb_13_player_crosswalk_creation.py
├── scripts/   # bash drivers (the daily/weekly entry points)
│   ├── _venv.sh
│   ├── daily_ncaa_mfb_data_processor.sh
│   ├── run_build.sh
│   ├── run_historical_publish.sh
│   └── run_publish.sh
└── tests/   # test suite
    ├── fixtures/
    ├── test_build.py
    ├── test_ingest.py
    ├── test_io.py
    ├── test_publish.py
    ├── test_qa.py
    ├── test_release_sidecars.py
    └── test_stage_inventory.py
```

<!-- END GENERATED: layout -->

## **Reports & explainers**

[Building and publishing](docs/BUILDING.md) covers the inputs, formats, credentials, exit codes and the checks.

<!-- BEGIN GENERATED: reports -->

| Report | What it is | Last updated |
|---|---|---|
| _none yet_ | — | — |

<!-- END GENERATED: reports -->

## **Automation & status**

There is no schedule here. In season, each push to `ncaa-mfb-football-raw` starts the daily build workflow, which
rebuilds that season from the raw files over https, publishes it and commits `mfb/` as
"NCAA MFB Data Update (Start: YYYY End: YYYY)". Other tools read that subject, so keep its form. The workflow can also be
run by hand with `start_year` and `end_year`.

<!-- BEGIN GENERATED: status -->

| workflow | schedule | last run |
|---|---|---|
| [![daily_ncaa_mfb_data.yml](https://github.com/sportsdataverse/ncaa-mfb-football-data/actions/workflows/daily_ncaa_mfb_data.yml/badge.svg)](https://github.com/sportsdataverse/ncaa-mfb-football-data/actions/workflows/daily_ncaa_mfb_data.yml) | on repo dispatch / dispatch | 2026-12-25 |
| [![orphan_scripts.yml](https://github.com/sportsdataverse/ncaa-mfb-football-data/actions/workflows/orphan_scripts.yml/badge.svg)](https://github.com/sportsdataverse/ncaa-mfb-football-data/actions/workflows/orphan_scripts.yml) | on push / PR / dispatch | 2026-12-25 |
| [![tests.yml](https://github.com/sportsdataverse/ncaa-mfb-football-data/actions/workflows/tests.yml/badge.svg)](https://github.com/sportsdataverse/ncaa-mfb-football-data/actions/workflows/tests.yml) | on push / PR / dispatch | 2026-12-25 |

| release tag | assets | size | last publish |
|---|---:|---:|---|
| [`ncaa_mfb_teams`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_teams) | 46 | 0.1 MB | 2026-10-27 |
| [`ncaa_mfb_schedule`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_schedule) | 46 | 2.5 MB | 2026-12-25 |
| [`ncaa_mfb_rosters`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_rosters) | 46 | 20.8 MB | 2026-10-27 |
| [`ncaa_mfb_pbp`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_pbp) | 46 | 439.8 MB | 2026-12-25 |
| [`ncaa_mfb_pbp_cfbfastr`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_pbp_cfbfastr) | 46 | 1,789.3 MB | 2026-12-25 |
| [`ncaa_mfb_team_stats`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_team_stats) | 46 | 81.2 MB | 2026-12-25 |
| [`ncaa_mfb_player_stats`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_player_stats) | 46 | 36.7 MB | 2026-12-25 |
| [`ncaa_mfb_drives`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_drives) | 46 | 22.7 MB | 2026-12-25 |
| [`ncaa_mfb_officials`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_officials) | 46 | 1.9 MB | 2026-12-25 |
| [`ncaa_mfb_linescore`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_linescore) | 46 | 3.2 MB | 2026-12-25 |
| [`ncaa_mfb_qa`](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/ncaa_mfb_qa) | 60 | 0.4 MB | 2026-12-25 |

<!-- END GENERATED: status -->

## **Consumers**

- **R:** [cfbfastR](https://cfbfastR.sportsdataverse.org)
- **Python:** [sportsdataverse-py](https://py.sportsdataverse.org)

Related repositories:

- [ncaa-mfb-football-raw (saved pages and parsed games)](https://github.com/sportsdataverse/ncaa-mfb-football-raw)
- [cfbfastR-cfb-data (ESPN college football)](https://github.com/sportsdataverse/cfbfastR-cfb-data)
- [sportsdataverse-data (holds the release files)](https://github.com/sportsdataverse/sportsdataverse-data)

## **Stage inventory**

Each stage builds one table and takes `--season`. The numbers are the order `--dataset all` builds in:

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
- `python/ncaa_mfb_13_player_crosswalk_creation.py`

## **Maintainer setup**

```sh
uv sync --frozen
uv run pytest -q                      # offline
uv run ruff check python tests
(for f in scripts/*.sh; do bash -n "$f" || exit 1; done)
```

Fixes to the parser or the `cfbfastR` columns go in `sportsdataverse-py`, then `uv lock --upgrade-package sportsdataverse`
here.

## **The SportsDataverse**

`ncaa-mfb-football-data` is part of the [SportsDataverse](https://sportsdataverse.org/), a set of
open-source packages for sports data. It publishes the `ncaa_mfb_*` releases.

| Package | Sport / Scope |
|---|---|
| [**cfbfastR**](https://cfbfastR.sportsdataverse.org/) | College football |
| [**hoopR**](https://hoopR.sportsdataverse.org/) | Men's basketball (NBA and NCAA) |
| [**wehoop**](https://wehoop.sportsdataverse.org/) | Women's basketball (WNBA and NCAA) |
| [**fastRhockey**](https://fastRhockey.sportsdataverse.org/) | Hockey (NHL and PWHL) |
| [**baseballr**](https://billpetti.github.io/baseballr/) | Baseball (MLB, MiLB, NCAA) |
| [**softballR**](https://github.com/sportsdataverse/softballR) | College softball |
| [**oddsapiR**](https://oddsapiR.sportsdataverse.org/) | Sports betting odds |
| [**recruitR**](https://recruitR.sportsdataverse.org/) | College football recruiting |
| [**usfootballR**](https://usfootballR.sportsdataverse.org/) | US soccer |
| [**cfbseedR**](https://cfbseedR.sportsdataverse.org/) · [**cfb4th**](https://cfb4th.sportsdataverse.org/) | CFB playoff simulation · fourth-down decisions |
| [**cfbplotR**](https://cfbplotR.sportsdataverse.org/) · [**sdvplotR**](https://sdvplotR.sportsdataverse.org/) · [**sportyR**](https://sportyR.sportsdataverse.org/) | Logos, colors, tables · playing surfaces |
| [**sportsdataverse-R**](https://r.sportsdataverse.org/) | Umbrella R metapackage |
| [**sportsdataverse-py**](https://py.sportsdataverse.org/) · [**sportsdataverse.js**](https://js.sportsdataverse.org/) | Python and Node.js |

See the full ecosystem at [sportsdataverse.org](https://sportsdataverse.org/).

## **Follow the [SportsDataverse](https://x.com/SportsDataverse) on X and star this repo**

[![X Follow](https://img.shields.io/twitter/follow/SportsDataverse?color=blue&label=%40SportsDataverse&logo=x&style=for-the-badge)](https://x.com/SportsDataverse)

[![GitHub stars](https://img.shields.io/github/stars/sportsdataverse/ncaa-mfb-football-data.svg?color=eee&logo=github&style=for-the-badge&label=Star%20ncaa--mfb--football--data&maxAge=2592000)](https://github.com/sportsdataverse/ncaa-mfb-football-data)

## **Our Authors**

- [Saiem Gilani](https://x.com/saiemgilani)
  <a href="https://x.com/saiemgilani" target="blank"><img src="https://img.shields.io/twitter/follow/saiemgilani?color=blue&label=%40saiemgilani&logo=x&style=for-the-badge" alt="@saiemgilani" /></a>
  <a href="https://github.com/saiemgilani" target="blank"><img src="https://img.shields.io/github/followers/saiemgilani?color=eee&logo=Github&style=for-the-badge" alt="@saiemgilani" /></a>

## **Citations**

To cite this data in publications, please use:

```bibtex
@misc{ncaa_mfb_football_data,
  author = {Gilani, Saiem},
  title = {ncaa-mfb-football-data: NCAA football data for the SportsDataverse},
  url = {https://github.com/sportsdataverse/ncaa-mfb-football-data},
  year = {2026}
}
```

## **License**

The data in this repository and its releases is licensed under the [Creative Commons Attribution 4.0 International license (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/); see [LICENSE](LICENSE). You may share and adapt SportsDataverse's part of it for any purpose, including commercially, as long as you give credit. Suggested credit: "Data: SportsDataverse (sportsdataverse.org), CC BY 4.0."

The license covers SportsDataverse's rights in the data: how it was collected, cleaned, joined and modeled. It doesn't grant rights a source holds itself, such as league or team names and logos or a provider's own terms, and it doesn't cover betting lines or odds that appear in the data.

How this applies to private research, commercial use and upstream providers' terms: see [DATA-USE.md](https://github.com/sportsdataverse/sportsdataverse-data/blob/main/DATA-USE.md).
