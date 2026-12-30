"""Numbered stage shim: build the ``player_crosswalk`` dataset for one season.

Each roster player's ESPN athlete id, matched by the raw repo's stage 07 inside one team
and season. A player without a match keeps a row with the reason.

    uv run python python/ncaa_mfb_13_player_crosswalk_creation.py --season 2026
"""

import sys

from ncaa_mfb_data_build.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["build", "--dataset", "player_crosswalk", *sys.argv[1:]]))
