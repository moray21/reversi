"""学習調整器を管理するモジュール"""

from pathlib import Path

import torch
from matplotlib import pyplot as plt
from pydantic import BaseModel, ConfigDict
from torch import nn, optim
from torch.utils.data import DataLoader

from ..agent import Network
from .dataset import DatasetType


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
        print_step : int, optional
            プリント出力を行うステップ数, by default 10
        """

        n_epoch: int
        batch_size: int
        lr: float
        weight_decay: float
        print_step: int = 10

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
        return cls(model, optimizer, config.n_epoch, config.print_step)

    def __init__(
        self,
        model: Network[torch.Tensor, tuple[torch.Tensor, torch.Tensor]],
        optimizer: optim.Optimizer,
        n_epoch: int,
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
            エポック数
        print_step : int, optional
            プリント出力を行うステップ数, by default 10
        """
        self._model = model
        self._optimizer = optimizer
        self._history: list[float] = []
        self._n_epoch = n_epoch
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

        print("Training started")
        for epoch in range(self._n_epoch):
            loss, value_loss, policy_loss = self._train_one_epoch(loader)
            self._history.append(loss)

            if epoch % self._print_step == 0:
                print(
                    f"Epoch [{epoch + 1}/{self._n_epoch}] - Loss: {loss:.6f} (Value Loss: {value_loss:.6f}, Policy Loss: {policy_loss:.6f})"
                )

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
        plt.figure(figsize=(10, 5))
        plt.plot(self._history)
        plt.title("Training Loss")
        plt.xlabel("Epochs")
        plt.ylabel("Loss")
        plt.grid()

        path.parent.mkdir(parents=True, exist_ok=True)
        plt.savefig(path)
        plt.clf()
        plt.close()
