# tests/fixtures

`pbp_cfbfastr_3games_2025.parquet` — three real games (6386278, 6386297, 6386298)
cut verbatim from the published `ncaa_mfb_pbp_cfbfastr_2025` asset, 526 rows ×
105 columns. Used by `test_qa.py` so the validation gate and the drift gate run
against the real mapper output rather than a synthetic frame.

Refresh:

    uv run python -c "import polars as pl; \
      df = pl.read_parquet('mfb/pbp_cfbfastr/parquet/ncaa_mfb_pbp_cfbfastr_2025.parquet'); \
      ids = df['game_id'].unique(maintain_order=True).to_list()[:3]; \
      df.filter(pl.col('game_id').is_in(ids)).write_parquet('tests/fixtures/pbp_cfbfastr_3games_2025.parquet', compression='zstd')"

`game_228228_parsed.json.gz` — one real game (Northwestern St. at Louisiana, fall
2015, contest 228228) as ncaa-mfb-football-raw's stage 03 writes it, from that repo's
saved pages. Its `team_stats` holds the official defensive totals (solo and assisted
tackles for loss, sacks, forced and recovered fumbles), so `test_player_defense.py`
checks the counted `player_defense` table against them.

Refresh: re-parse the contest there (`run_03_parse.sh --academic-year 2016 --force`)
and copy `mfb/json/228228.json.gz`.

`team_stats_overtime_6403210.json` — the `team_stats` of one real five-overtime game
(South Dakota at Southern Ill., 2025 season, contest 6403210) as ncaa-mfb-football-raw
stored it before the parser knew the page's "1stOT" label, unedited. Keep it as it is:
`test_overtime_team_stats.py` checks that the build puts those rows right.

`rosters_2teams_2026.parquet` and `xwalk_2teams_2026.json` — two real teams of the 2025 season
(academic year 2026): their rosters, and their rows of ncaa-mfb-football-raw's
`mfb/xwalk/espn_athlete_id/2026.json` as its stage 07 wrote them on December 30, 2026. One team has a
match by every method, the other has no players at ESPN. Used by `test_player_crosswalk.py`.
