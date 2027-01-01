"""学習調整器を管理するモジュール"""

import copy
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import torch
from matplotlib import pyplot as plt
from pydantic import BaseModel, ConfigDict, Field
from torch import nn, optim
from torch.utils.data import DataLoader

from ..agent import Network
from .dataset import DatasetType


class EarlyStopper:
    """早期終了かどうかを管理するクラス"""

    def __init__(self, patience: int = 10, min_delta: float = 0.0) -> None:
        """
        初期化

        Parameters
        ----------
        patience : int, optional
            中止するまでのエポック数, by default 10
        min_delta : float, optional
            最低改善値, by default 0.0
        """
        self._patience = patience
        self._min_delta = min_delta
        self._best_state_dict: dict[str, Any] | None = None
        self._counter = 0
        self._best_loss = float("inf")

    def is_stop(self, loss: float, model: torch.nn.Module) -> bool:
        """
        早期終了かどうかを判定する

        Parameters
        ----------
        loss : float
            損失
        model : torch.nn.Module
            モデル

        Returns
        -------
        bool
        """
        if loss < self._best_loss - self._min_delta:
            self._best_loss = loss
            self._counter = 0
            self._best_state_dict = copy.deepcopy(model.state_dict())
            return False

        self._counter += 1
        return self._counter >= self._patience

    def restore_model(self, model: torch.nn.Module) -> None:
        """
        ベストモデルを復元する

        Parameters
        ----------
        model : torch.nn.Module
            モデル
        """
        if self._best_state_dict is not None:
            model.load_state_dict(self._best_state_dict)


class NetworkTrainer:
    """NNの学習を行うクラス"""

    class Config(BaseModel):
        """
        設定値

        Attributes
        ----------
        n_epoch : int
            エポック数
        batch_size: int
            バッチサイズ
        lr: float
            学習率
        weight_decay: float
            正則化係数
        patience : int
            中止するまでのエポック数
        min_delta : float
            最低改善値
        print_step : int, optional
            プリント出力を行うステップ数, by default 10
        """

        n_epoch: int = Field(gt=0)
        batch_size: int = Field(gt=0)
        lr: float = Field(gt=0.0)
        weight_decay: float = Field(ge=0.0)
        patience: int = Field(gt=0)
        min_delta: float = Field(ge=0.0)
        print_step: int = Field(default=10, gt=0)

        model_config = ConfigDict(frozen=True, extra="forbid")

    @classmethod
    def create(
        cls,
        model: Network[torch.Tensor, tuple[torch.Tensor, torch.Tensor]],
        config: Config,
    ) -> NetworkTrainer:
        """
        NetworkTrainerを生成する

        Parameters
        ----------
        model : Network[torch.Tensor, tuple[torch.Tensor, torch.Tensor]]
            モデル
        config : Config
            設定値

        Returns
        -------
        NetworkTrainer
        """
        optimizer = optim.AdamW(
            model.parameters(), lr=config.lr, weight_decay=config.weight_decay
        )
        return cls(
            model,
            optimizer,
            config.n_epoch,
            config.patience,
            config.min_delta,
            config.print_step,
        )

    def __init__(
        self,
        model: Network[torch.Tensor, tuple[torch.Tensor, torch.Tensor]],
        optimizer: optim.Optimizer,
        n_epoch: int,
        patience: int = 10,
        min_delta: float = 0.0,
        print_step: int = 10,
    ) -> None:
        """
        初期化

        Parameters
        ----------
        model : Network[torch.Tensor, tuple[torch.Tensor, torch.Tensor]]
            モデル
        optimizer : optim.Optimizer
            オプティマイザ
        n_epoch : int
            エポック数（1 以上）
        patience : int, optional
            中止するまでのエポック数（1 以上）, by default 10
        min_delta : float, optional
            最低改善値（0 以上）, by default 0.0
        print_step : int, optional
            プリント出力を行うステップ数（1 以上）, by default 10

        Raises
        ------
        ValueError
            n_epoch, patience, print_step が 0 以下、または min_delta が負の場合
        """
        if n_epoch <= 0:
            raise ValueError(f"n_epoch must be positive, got {n_epoch}")
        if patience <= 0:
            raise ValueError(f"patience must be positive, got {patience}")
        if min_delta < 0.0:
            raise ValueError(f"min_delta must be non-negative, got {min_delta}")
        if print_step <= 0:
            raise ValueError(f"print_step must be positive, got {print_step}")

        self._model = model
        self._optimizer = optimizer
        self._history: list[tuple[float, float, float]] = []
        self._n_epoch = n_epoch
        self._patience = patience
        self._min_delta = min_delta
        self._print_step = print_step

    def train(self, loader: DataLoader[DatasetType]) -> None:
        """
        モデルの学習を行う

        Parameters
        ----------
        loader : DataLoader[DatasetType]
            学習データ
        """
        # 初期化
        self._history = []
        stopper = EarlyStopper(self._patience, self._min_delta)

        print("Training started")
        for epoch in range(self._n_epoch):
            loss, value_loss, policy_loss = self._train_one_epoch(loader)
            if stopper.is_stop(loss, self._model):
                break

            self._history.append((loss, value_loss, policy_loss))

            if epoch % self._print_step == 0:
                print(
                    f"Epoch [{epoch + 1}/{self._n_epoch}] - Loss: {loss:.6f} (Value Loss: {value_loss:.6f}, Policy Loss: {policy_loss:.6f})"
                )

        # 一番いいモデルに戻す
        stopper.restore_model(self._model)

    def _train_one_epoch(
        self, dataloader: DataLoader[DatasetType]
    ) -> tuple[float, float, float]:
        """
        1エポック分学習を行う

        Parameters
        ----------
        dataloader : DataLoader[DatasetType]
            学習データ

        Returns
        -------
        tuple[float, float, float] : 損失のタプル
        """
        self._model.train()
        running_loss = 0.0
        running_value_loss = 0.0
        running_policy_loss = 0.0

        for board, policy_target, value_target in dataloader:
            # Forward
            policy_pred, value_pred = self._model(board)
            value_loss, policy_loss = self._criterion(
                policy_target, value_target, policy_pred, value_pred
            )
            loss = value_loss + policy_loss

            # Backward
            self._optimizer.zero_grad()
            loss.backward()

            # 勾配クリッピング
            torch.nn.utils.clip_grad_norm_(self._model.parameters(), max_norm=1.0)

            # Update
            self._optimizer.step()

            running_loss += loss.item()
            running_value_loss += value_loss.item()
            running_policy_loss += policy_loss.item()

        return (
            running_loss / len(dataloader),
            running_value_loss / len(dataloader),
            running_policy_loss / len(dataloader),
        )

    def _criterion(
        self,
        policy_target: torch.Tensor,
        value_target: torch.Tensor,
        policy_pred: torch.Tensor,
        value_pred: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        """
        損失を計算して返す

        Parameters
        ----------
        policy_target : torch.Tensor
            方策の正解
        value_target : torch.Tensor
            評価値の正解
        policy_pred : torch.Tensor
            方策の予測
        value_pred : torch.Tensor
            評価値の予測

        Returns
        -------
        tuple[torch.Tensor, torch.Tensor] : (value_loss, policy_loss)

        Notes
        -----
        - Policy: Cross Entropy
        - Value: MSE
        """
        value_loss = nn.functional.mse_loss(value_pred, value_target)
        log_policy_pred = torch.log(policy_pred + 1e-7)
        policy_loss = -torch.sum(policy_target * log_policy_pred, dim=[1, 2]).mean()
        return (value_loss, policy_loss)

    def plot_history(self, path: Path) -> None:
        """
        学習時のロスの変化を保存する

        Parameters
        ----------
        path : Path
            保存するファイルのパス
        """
        if not self._history:
            return

        loss, value_loss, policy_loss = zip(*self._history)

        plt.figure(figsize=(10, 5))
        plt.plot(loss, label="total")
        plt.plot(value_loss, label="value")
        plt.plot(policy_loss, label="policy")
        plt.title("Training Loss")
        plt.xlabel("Epochs")
        plt.ylabel("Loss")
        plt.grid()
        plt.legend(loc="upper right")

        path.parent.mkdir(parents=True, exist_ok=True)
        plt.savefig(path)
        plt.clf()
        plt.close()
