"""GameStateのPythonバインディングに対するテスト"""

import numpy as np
import pytest
from reversi_core import GameState


class TestGameState:
    """GameStateのテスト"""

    @pytest.mark.parametrize("size", [4, 6, 8])
    def test_get_symmetry_board_data_initial(self, size: int) -> None:
        """初期盤面で対称盤面8枚のshape・dtype・石数が正しいことを確認する

        Parameters
        ----------
        size : int
            盤面サイズ
        """
        game = GameState(size)
        symmetries = game.get_symmetry_board_data()

        assert symmetries.shape == (8, size, size)
        assert symmetries.dtype == np.int8
        np.testing.assert_array_equal(symmetries[0], game.get_board_data())

        for i in range(8):
            assert int(np.sum(symmetries[i] == 1)) == game.n_black()
            assert int(np.sum(symmetries[i] == -1)) == game.n_white()

    @pytest.mark.parametrize("size", [4, 6, 8])
    def test_get_symmetry_board_data_after_move(self, size: int) -> None:
        """1手進めた非対称盤面で全8パターンの対称変換が一致することを確認する

        Parameters
        ----------
        size : int
            盤面サイズ
        """
        game = GameState(size)
        row, col = game.get_legal_points()[0]
        game.put_disc(row, col)

        board = game.get_board_data()
        symmetries = game.get_symmetry_board_data()

        assert symmetries.shape == (8, size, size)
        assert symmetries.dtype == np.int8

        expected = [
            board,  # Identity
            np.rot90(board, k=-1),  # Rotate90
            np.rot90(board, k=2),  # Rotate180
            np.rot90(board, k=1),  # Rotate270
            np.fliplr(board),  # FlipH
            np.rot90(np.fliplr(board), k=-1),  # FlipHRotate90
            np.flipud(board),  # FlipHRotate180
            board.T,  # FlipHRotate270
        ]
        for i, expected_board in enumerate(expected):
            np.testing.assert_array_equal(symmetries[i], expected_board)
