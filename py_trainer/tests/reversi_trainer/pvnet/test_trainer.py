"""reversi_trainer.pvnet.trainer モジュールのテスト"""

from pathlib import Path
from unittest.mock import patch

import torch
from reversi_trainer.pvnet.dataset import ReversiDataset
from reversi_trainer.pvnet.nn import ReversiNet
from reversi_trainer.pvnet.trainer import EarlyStopper, NetworkTrainer
from torch import nn, optim
from torch.utils.data import DataLoader


class TestEarlyStopper:
    """EarlyStopper のテスト"""

    def test_does_not_create_temp_directory(self) -> None:
        """初期化・保存・復元・破棄で一時ディレクトリを作成しないことを確認する"""
        model = ReversiNet(board_size=4)

        with patch("tempfile.mkdtemp") as mock_mkdtemp:
            stopper = EarlyStopper(patience=2, min_delta=0.0)
            assert not stopper.is_stop(1.0, model)
            stopper.restore_model(model)
            del stopper

        mock_mkdtemp.assert_not_called()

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


class TestNetworkTrainer:
    """NetworkTrainer のテスト"""

    def test_plot_history_with_empty_history_skips_saving(self, tmp_path: Path) -> None:
        """履歴が空のときに例外を出さず画像・親ディレクトリを作成しないことを確認する

        Parameters
        ----------
        tmp_path : Path
            一時ディレクトリ
        """
        model = ReversiNet(board_size=4)
        optimizer = optim.AdamW(model.parameters(), lr=1e-3)
        trainer = NetworkTrainer(model, optimizer, n_epoch=0)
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

    def test_train_zero_epochs_and_plot_history(self, tmp_path: Path) -> None:
        """n_epoch=0 で学習しても plot_history まで例外なく完了することを確認する

        Parameters
        ----------
        tmp_path : Path
            一時ディレクトリ
        """
        model = ReversiNet(board_size=4)
        optimizer = optim.AdamW(model.parameters(), lr=1e-3)
        trainer = NetworkTrainer(model, optimizer, n_epoch=0)
        board = torch.zeros((1, 3, 4, 4), dtype=torch.float32)
        policy = torch.full((1, 4, 4), 1.0 / 16.0, dtype=torch.float32)
        value = torch.zeros((1, 1), dtype=torch.float32)
        loader = DataLoader(ReversiDataset(board, policy, value), batch_size=1)
        plot_path = tmp_path / "loss.png"

        trainer.train(loader)
        trainer.plot_history(plot_path)

        assert not plot_path.exists()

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
