"""reversi_trainer.util モジュールのテスト"""

import numpy as np
import pytest
import torch
from reversi_core import GameState
from reversi_trainer.util import (
    ary_to_tensor,
    game_state_to_tensor,
    game_state_to_tensor_with_all_symmetries,
    num_threads,
)


class TestAryToTensor:
    """ary_to_tensor のテスト"""

    @pytest.mark.parametrize("size", [4, 6, 8])
    @pytest.mark.parametrize("turn", [1, -1])
    def test_2d_board_channels_and_dtype(self, size: int, turn: int) -> None:
        """2次元盤面から手番視点の3チャンネルテンソルへ変換できることを確認する

        Parameters
        ----------
        size : int
            盤面サイズ
        turn : int
            手番の色 (1: 黒, -1: 白)
        """
        game = GameState(size)
        board = game.get_board_data()

        tensor = ary_to_tensor(board, turn)

        assert tensor.shape == (1, 3, size, size)
        assert tensor.dtype == torch.float32
        np.testing.assert_array_equal(
            tensor[0, 0].numpy(), (board == turn).astype(np.float32)
        )
        np.testing.assert_array_equal(
            tensor[0, 1].numpy(), (board == -turn).astype(np.float32)
        )
        np.testing.assert_array_equal(
            tensor[0, 2].numpy(), (board == 0).astype(np.float32)
        )
        # 全マスがいずれか1チャンネルに排他的に割り当てられていること
        np.testing.assert_array_equal(
            tensor[0].sum(dim=0).numpy(), np.ones((size, size), dtype=np.float32)
        )

    @pytest.mark.parametrize("size", [4, 6, 8])
    def test_3d_batch_board_conversion(self, size: int) -> None:
        """3次元配列（複数盤面）をバッチテンソルへ変換できることを確認する

        Parameters
        ----------
        size : int
            盤面サイズ
        """
        game = GameState(size)
        boards = game.get_symmetry_board_data()

        tensor = ary_to_tensor(boards, turn=1)

        assert tensor.shape == (8, 3, size, size)
        assert tensor.dtype == torch.float32
        assert torch.all(tensor.sum(dim=1) == 1.0)


class TestGameStateTensorConversion:
    """GameState テンソル変換関数のテスト"""

    @pytest.mark.parametrize("size", [4, 6, 8])
    def test_game_state_to_tensor(self, size: int) -> None:
        """初期盤面および1手進めた盤面で正しいshapeと手番視点になることを確認する

        Parameters
        ----------
        size : int
            盤面サイズ
        """
        game = GameState(size)
        initial = game_state_to_tensor(game)

        assert initial.shape == (1, 3, size, size)
        assert initial.dtype == torch.float32
        assert float(initial[0, 0].sum()) == 2.0
        assert float(initial[0, 1].sum()) == 2.0
        assert float(initial[0, 2].sum()) == float(size * size - 4)

        move = game.get_legal_points()[0]
        game.put_disc(move[0], move[1])
        after = game_state_to_tensor(game)

        assert after.shape == (1, 3, size, size)
        # 白番に変わるため、自分(白)が1枚、相手(黒)が4枚になる
        assert float(after[0, 0].sum()) == float(game.n_white())
        assert float(after[0, 1].sum()) == float(game.n_black())

    @pytest.mark.parametrize("size", [4, 6, 8])
    def test_game_state_to_tensor_with_all_symmetries(self, size: int) -> None:
        """対称8盤面すべてのテンソルが生成されることを確認する

        Parameters
        ----------
        size : int
            盤面サイズ
        """
        game = GameState(size)
        tensor = game_state_to_tensor_with_all_symmetries(game)

        assert tensor.shape == (8, 3, size, size)
        assert tensor.dtype == torch.float32
        torch.testing.assert_close(tensor[0:1], game_state_to_tensor(game))


class TestNumThreads:
    """num_threads コンテキストマネージャのテスト"""

    def test_restores_thread_count_normally(self) -> None:
        """コンテキスト終了後に元のスレッド数へ戻ることを確認する"""
        original = torch.get_num_threads()
        with num_threads(1):
            assert torch.get_num_threads() == 1
        assert torch.get_num_threads() == original

    def test_restores_thread_count_on_exception(self) -> None:
        """コンテキスト内で例外が発生してもスレッド数が復元されることを確認する"""
        original = torch.get_num_threads()
        with pytest.raises(RuntimeError, match="boom"):
            with num_threads(1):
                assert torch.get_num_threads() == 1
                raise RuntimeError("boom")
        assert torch.get_num_threads() == original
