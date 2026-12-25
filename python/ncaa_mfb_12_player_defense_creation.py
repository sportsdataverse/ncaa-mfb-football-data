"""Numbered stage shim: build the ``player_defense`` dataset for one season.

Tackles for loss, sacks, hurries, pass breakups, fumbles forced and recovered
per player and game, counted from the play text by the raw repo's stage 03. A
season with games parsed before that table existed is refused, never published
short: re-parse it there first (``run_03_parse.sh --force``).

    uv run python python/ncaa_mfb_12_player_defense_creation.py --season 2026
"""

import sys

from ncaa_mfb_data_build.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["build", "--dataset", "player_defense", *sys.argv[1:]]))
