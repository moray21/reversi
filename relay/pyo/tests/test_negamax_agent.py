"""NegamaxAgentのPythonバインディングに対するテスト"""

import pytest
from reversi_core import GameState, NegamaxAgent


class TestNegamaxAgent:
    """NegamaxAgentのテスト"""

    def test_init_zero_depth_raises_value_error(self) -> None:
        """depth=0 指定時に ValueError が送出されることを確認する"""
        with pytest.raises(ValueError, match="depth must be at least 1"):
            NegamaxAgent(0)

    def test_select_hand_with_min_depth(self) -> None:
        """depth=1 で正常に初期化し合法手を選択できることを確認する"""
        game = GameState(8)
        agent = NegamaxAgent(1)

        hand = agent.select_hand(game)
        assert hand == (5, 4)
        assert hand in game.get_legal_points()
