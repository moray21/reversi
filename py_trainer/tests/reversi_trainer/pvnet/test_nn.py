"""reversi_trainer.pvnet.nn モジュールのテスト"""

from pathlib import Path

import numpy as np
import pytest
import torch
from reversi_core import GameState
from reversi_trainer.pvnet.nn import ReversiNet


class TestReversiNet:
    """ReversiNet のテスト"""

    @pytest.mark.parametrize("size", [4, 6, 8])
    def test_forward_shapes_and_ranges(self, size: int) -> None:
        """盤面サイズ別に forward の出力 shape と値域が正しいことを確認する

        Parameters
        ----------
        size : int
            盤面サイズ
        """
        torch.manual_seed(0)
        model = ReversiNet(board_size=size)
        model.eval()
        x = torch.zeros((2, 3, size, size), dtype=torch.float32)

        with torch.inference_mode():
            policy, value = model(x)

        assert policy.shape == (2, size, size)
        assert value.shape == (2, 1)
        assert model.board_size == size
        torch.testing.assert_close(
            policy.sum(dim=(1, 2)), torch.ones(2, dtype=torch.float32)
        )
        assert torch.all(policy >= 0.0)
        assert torch.all((value >= -1.0) & (value <= 1.0))

    @pytest.mark.parametrize("size", [4, 6, 8])
    def test_get_tensor(self, size: int) -> None:
        """盤面サイズ別に get_tensor が期待通りの shape と dtype を返すことを確認する

        Parameters
        ----------
        size : int
            盤面サイズ
        """
        torch.manual_seed(1)
        model = ReversiNet(board_size=size)
        game = GameState(size)

        tensor = model.get_tensor(game)

        assert tensor.shape == (1, 3, size, size)
        assert tensor.dtype == torch.float32

    @pytest.mark.parametrize("size", [4, 6, 8])
    def test_evaluate(self, size: int) -> None:
        """盤面サイズ別に evaluate が期待通りの型・shape・値域を返すことを確認する

        Parameters
        ----------
        size : int
            盤面サイズ
        """
        torch.manual_seed(1)
        model = ReversiNet(board_size=size)
        game = GameState(size)

        policy, value = model.evaluate(game.get_board_data(), game.get_turn())

        assert isinstance(policy, np.ndarray)
        assert policy.shape == (size, size)
        assert np.isclose(float(policy.sum()), 1.0, atol=1e-5)
        assert isinstance(value, float)
        assert -1.0 <= value <= 1.0

    def test_save_and_load_round_trip(self, tmp_path: Path) -> None:
        """Save / load で盤面サイズと推論結果が復元されることを確認する

        Parameters
        ----------
        tmp_path : Path
            一時ディレクトリ
        """
        torch.manual_seed(2)
        model = ReversiNet(board_size=4)
        model.eval()
        model_path = tmp_path / "nested" / "model.pt"

        model.save(model_path)
        assert model_path.is_file()

        loaded = ReversiNet.load(model_path)
        loaded.eval()
        assert loaded.board_size == 4

        x = torch.rand((1, 3, 4, 4), dtype=torch.float32)
        with torch.inference_mode():
            p_orig, v_orig = model(x)
            p_load, v_load = loaded(x)

        torch.testing.assert_close(p_orig, p_load)
        torch.testing.assert_close(v_orig, v_load)
