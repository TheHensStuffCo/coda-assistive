# SPDX-License-Identifier: AGPL-3.0-only
from coda_assistive.ui.strip import TOKENS, state_color


def test_tokens_and_state_colors():
    assert TOKENS["ink"] == "#141A17"
    assert state_color("listening") == TOKENS["cobalt"]
    assert state_color("gate") == TOKENS["amber"]
    assert state_color("unknown-state") == TOKENS["slate"]
