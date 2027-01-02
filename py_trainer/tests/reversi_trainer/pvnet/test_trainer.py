"""reversi_trainer.pvnet.trainer モジュールのテスト"""

from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import torch
from pydantic import ValidationError
from reversi_trainer.pvnet.dataset import ReversiDataset
from reversi_trainer.pvnet.nn import ReversiNet
from reversi_trainer.pvnet.trainer import EarlyStopper, NetworkTrainer
from torch import nn, optim
from torch.utils.data import DataLoader


class TestEarlyStopper:
    """EarlyStopper のテスト"""

    def test_restores_best_weights_isolated_from_later_updates(self) -> None:
        """最良損失時の重みを後続更新から分離して保持・復元することを確認する"""
        model = nn.Linear(2, 1)
        with torch.no_grad():
            model.weight.fill_(1.0)
            model.bias.fill_(0.5)

        stopper = EarlyStopper(patience=3, min_delta=0.0)
        assert not stopper.is_stop(0.8, model)

        # 後続の更新で重みが悪化した場合
        with torch.no_grad():
            model.weight.fill_(5.0)
            model.bias.fill_(9.0)
        assert not stopper.is_stop(1.2, model)

        stopper.restore_model(model)

        torch.testing.assert_close(model.weight, torch.full_like(model.weight, 1.0))
        torch.testing.assert_close(model.bias, torch.full_like(model.bias, 0.5))

    def test_restore_without_saved_state_is_noop(self) -> None:
        """改善が一度もない状態で restore_model を呼んでも重みが変わらないことを確認する"""
        model = nn.Linear(2, 1)
        with torch.no_grad():
            model.weight.fill_(2.0)
            model.bias.fill_(3.0)

        stopper = EarlyStopper(patience=2, min_delta=0.0)
        stopper.restore_model(model)

        torch.testing.assert_close(model.weight, torch.full_like(model.weight, 2.0))
        torch.testing.assert_close(model.bias, torch.full_like(model.bias, 3.0))

    def test_stops_after_patience_epochs_without_improvement(self) -> None:
        """min_delta 以上の改善が patience 回連続しない場合に停止判定することを確認する"""
        model = nn.Linear(2, 1)
        stopper = EarlyStopper(patience=2, min_delta=0.1)

        assert not stopper.is_stop(1.0, model)
        assert not stopper.is_stop(0.95, model)
        assert stopper.is_stop(0.92, model)


class TestNetworkTrainerConfig:
    """NetworkTrainer.Config のテスト"""

    @staticmethod
    def _base_config() -> dict[str, Any]:
        return {
            "n_epoch": 1,
            "batch_size": 16,
            "lr": 1e-3,
            "weight_decay": 1e-3,
            "patience": 5,
            "min_delta": 0.0,
            "print_step": 1,
        }

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("n_epoch", 0),
            ("n_epoch", -1),
            ("batch_size", 0),
            ("batch_size", -1),
            ("lr", 0.0),
            ("lr", -1e-3),
            ("patience", 0),
            ("patience", -1),
            ("print_step", 0),
            ("print_step", -1),
        ],
    )
    def test_rejects_non_positive_fields(self, field: str, value: float) -> None:
        """0 より大きい制約のフィールドで 0 以下が ValidationError となることを確認する

        Parameters
        ----------
        field : str
            検証対象フィールド名
        value : float
            無効値
        """
        kwargs = self._base_config()
        kwargs[field] = value

        with pytest.raises(ValidationError):
            NetworkTrainer.Config(**kwargs)

    @pytest.mark.parametrize(
        ("field", "value"), [("weight_decay", -1e-3), ("min_delta", -0.1)]
    )
    def test_rejects_negative_non_negative_fields(
        self, field: str, value: float
    ) -> None:
        """0 以上制約のフィールドで負数が ValidationError となることを確認する

        Parameters
        ----------
        field : str
            検証対象フィールド名
        value : float
            無効値
        """
        kwargs = self._base_config()
        kwargs[field] = value

        with pytest.raises(ValidationError):
            NetworkTrainer.Config(**kwargs)

    def test_accepts_boundary_valid_values(self) -> None:
        """各フィールドの境界値（正制約は最小正値、非負制約は 0）を受け入れることを確認する"""
        config = NetworkTrainer.Config(
            n_epoch=1,
            batch_size=1,
            lr=1e-6,
            weight_decay=0.0,
            patience=1,
            min_delta=0.0,
            print_step=1,
        )

        assert config.n_epoch == 1
        assert config.batch_size == 1
        assert config.lr == 1e-6
        assert config.weight_decay == 0.0
        assert config.patience == 1
        assert config.min_delta == 0.0
        assert config.print_step == 1


class TestNetworkTrainer:
    """NetworkTrainer のテスト"""

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"n_epoch": 0}, "n_epoch"),
            ({"n_epoch": -1}, "n_epoch"),
            ({"n_epoch": 1, "patience": 0}, "patience"),
            ({"n_epoch": 1, "patience": -1}, "patience"),
            ({"n_epoch": 1, "min_delta": -0.1}, "min_delta"),
            ({"n_epoch": 1, "print_step": 0}, "print_step"),
            ({"n_epoch": 1, "print_step": -1}, "print_step"),
        ],
    )
    def test_init_rejects_invalid_arguments(
        self, kwargs: dict[str, Any], match: str
    ) -> None:
        """__init__ が制約違反の引数で ValueError を送出することを確認する

        Parameters
        ----------
        kwargs : dict[str, Any]
            コンストラクタ引数
        match : str
            エラーメッセージに含む文字列
        """
        model = ReversiNet(board_size=4)
        optimizer = optim.AdamW(model.parameters(), lr=1e-3)

        with pytest.raises(ValueError, match=match):
            NetworkTrainer(model, optimizer, **kwargs)

    def test_plot_history_with_empty_history_skips_saving(self, tmp_path: Path) -> None:
        """履歴が空のときに例外を出さず画像・親ディレクトリを作成しないことを確認する

        Parameters
        ----------
        tmp_path : Path
            一時ディレクトリ
        """
        model = ReversiNet(board_size=4)
        optimizer = optim.AdamW(model.parameters(), lr=1e-3)
        trainer = NetworkTrainer(model, optimizer, n_epoch=1)
        plot_path = tmp_path / "nested" / "loss.png"

        trainer.plot_history(plot_path)

        assert not plot_path.exists()
        assert not plot_path.parent.exists()

    def test_plot_history_saves_image_for_non_empty_history(
        self, tmp_path: Path
    ) -> None:
        """履歴が非空のときに損失グラフ画像を保存することを確認する

        Parameters
        ----------
        tmp_path : Path
            一時ディレクトリ
        """
        model = ReversiNet(board_size=4)
        optimizer = optim.AdamW(model.parameters(), lr=1e-3)
        trainer = NetworkTrainer(model, optimizer, n_epoch=1)
        trainer._history = [(1.5, 0.5, 1.0), (1.1, 0.3, 0.8)]
        plot_path = tmp_path / "nested" / "loss.png"

        trainer.plot_history(plot_path)

        assert plot_path.is_file()
        assert plot_path.stat().st_size > 0

    def test_train_early_stops_on_first_epoch_with_nan_loss(
        self, tmp_path: Path
    ) -> None:
        """1 エポック目で早期終了し履歴が空になっても plot_history が例外を出さないことを確認する

        Parameters
        ----------
        tmp_path : Path
            一時ディレクトリ
        """
        model = ReversiNet(board_size=4)
        optimizer = optim.AdamW(model.parameters(), lr=1e-3)
        trainer = NetworkTrainer(model, optimizer, n_epoch=3, patience=1)
        board = torch.zeros((1, 3, 4, 4), dtype=torch.float32)
        policy = torch.full((1, 4, 4), 1.0 / 16.0, dtype=torch.float32)
        value = torch.zeros((1, 1), dtype=torch.float32)
        loader = DataLoader(ReversiDataset(board, policy, value), batch_size=1)
        plot_path = tmp_path / "loss.png"

        nan_losses = (float("nan"), float("nan"), float("nan"))
        with patch.object(trainer, "_train_one_epoch", return_value=nan_losses):
            trainer.train(loader)
        trainer.plot_history(plot_path)

        assert trainer._history == []
        assert not plot_path.exists()
