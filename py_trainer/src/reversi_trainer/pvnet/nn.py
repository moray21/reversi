"""ReversiNetのモデル定義を行うモジュール"""

from pathlib import Path
from typing import Any, Final

import numpy as np
import torch
from reversi_core import GameState
from torch import nn

from ..agent import Network
from ..util import ary_to_tensor, game_state_to_tensor


class ConvBlock(nn.Module):
    """Cov Block"""

    def __init__(self, in_channels: int, out_channels: int) -> None:
        """
        初期化

        Parameters
        ----------
        in_channels : int
            入力チャンネル数
        out_channels : int
            出力チャネル数
        """
        super().__init__()

        self._conv = nn.Conv2d(
            in_channels, out_channels, kernel_size=3, padding=1, stride=1, bias=False
        )
        self._activate = nn.SiLU()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Forward process

        Parameters
        ----------
        x : torch.Tensor
            入力テンソル

        Returns
        -------
        torch.Tensor
            出力テンソル
        """
        y = self._conv(x)
        y = self._activate(y)
        return y


class DyT(nn.Module):
    """Dynamic Tanh"""

    def __init__(self, n_channels: int, alpha_init_value: float = 0.5) -> None:
        """
        初期化

        Parameters
        ----------
        n_channels : int
            チャンネル数
        alpha_init_value : float, optional
            tanhの初期の傾き, by default 0.5
        """
        super().__init__()
        self._alpha = nn.Parameter(torch.ones(1) * alpha_init_value)
        self._weight = nn.Parameter(torch.ones(n_channels))
        self._bias = nn.Parameter(torch.zeros(n_channels))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Forward process

        Parameters
        ----------
        x : torch.Tensor
            入力テンソル

        Returns
        -------
        torch.Tensor
            出力テンソル
        """
        y = torch.tanh(self._alpha * x)
        y = (
            y.flatten(start_dim=2) * self._weight[None, :, None]
            + self._bias[None, :, None]
        )
        y = y.reshape(x.shape)
        return y


class ResidualBlock(nn.Module):
    """Residual Block"""

    def __init__(self, board_size: int, n_channels: int) -> None:
        """
        初期化

        Parameters
        ----------
        board_size : int
            盤面のサイズ
        channels : int
            チャネル数
        """
        super().__init__()

        n_conv = board_size // 2
        self._norm = DyT(n_channels)
        self._cov_blocks = nn.ModuleList(
            [ConvBlock(n_channels, n_channels) for _ in range(n_conv)]
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Forward process

        Parameters
        ----------
        x : torch.Tensor
            入力テンソル

        Returns
        -------
        torch.Tensor
            出力テンソル
        """
        y = self._norm(x)
        for block in self._cov_blocks:
            y = block(y)
        return x + y


class PolicyNet(nn.Module):
    """Policy Head"""

    def __init__(self, board_size: int = 8, n_channels: int = 64) -> None:
        """
        初期化

        Parameters
        ----------
        board_size : int
            盤面のサイズ
        n_channels : int
            チャネル数
        """
        super().__init__()

        self._board_size = board_size

        self._conv1 = nn.Conv2d(
            n_channels, board_size, kernel_size=1, stride=1, padding=0, bias=False
        )
        self._activate = nn.SiLU()

        self._conv2 = nn.Conv2d(
            board_size, 1, kernel_size=1, stride=1, padding=0, bias=False
        )
        self._softmax = nn.Softmax(dim=-1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Forward process

        Parameters
        ----------
        x : torch.Tensor
            入力テンソル

        Returns
        -------
        torch.Tensor
            出力テンソル
        """
        y = self._conv1(x)
        y = self._activate(y)

        y = self._conv2(y)
        y = self._softmax(y.flatten(start_dim=1)).view(
            x.size(0), self._board_size, self._board_size
        )

        return y


class ValueNet(nn.Module):
    """Value Head"""

    def __init__(self, board_size: int = 8, n_channels: int = 64) -> None:
        """
        初期化

        Parameters
        ----------
        board_size : int
            盤面のサイズ
        n_channels : int
            チャネル数
        """
        super().__init__()

        self._board_size = board_size
        self._hidden_size = (board_size // 2) ** 2

        self._conv = nn.Conv2d(
            n_channels, 1, kernel_size=1, stride=1, padding=0, bias=False
        )
        self._activate = nn.SiLU()

        self._fc1 = nn.Linear(self._board_size * self._board_size, self._hidden_size)
        self._fc2 = nn.Linear(self._hidden_size, 1)
        self._tanh = nn.Tanh()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Forward process

        Parameters
        ----------
        x : torch.Tensor
            入力テンソル

        Returns
        -------
        torch.Tensor
            出力テンソル
        """
        n_batch = len(x)

        y = self._conv(x)
        y = self._activate(y)

        y = y.reshape(n_batch, -1)

        y = self._fc1(y)
        y = self._activate(y)
        y = self._fc2(y)
        y = self._tanh(y)

        return y


class ReversiNet(Network[torch.Tensor, tuple[torch.Tensor, torch.Tensor]]):
    """Policy-Value ネットワーク"""

    # 保存時の辞書のキー
    _ARGS_KEY: Final[str] = "args"
    _WEIGHTS_KEY: Final[str] = "weights"

    def __init__(self, board_size: int = 8) -> None:
        """
        初期化

        Parameters
        ----------
        board_size : int
            盤面のサイズ
        """
        super().__init__()

        self._board_size = board_size
        self._n_channels = (board_size // 2) ** 2
        self._n_res_blocks = board_size // 2 - 1

        self._conv = ConvBlock(3, self._n_channels)
        self._res_blocks = nn.ModuleList(
            [
                ResidualBlock(board_size, self._n_channels)
                for _ in range(self._n_res_blocks)
            ]
        )

        # Policy Head (指し手の確率を出力)
        self._policy_head = PolicyNet(board_size, self._n_channels)

        # Value Head (勝率 [-1, 1] を出力)
        self._value_head = ValueNet(board_size, self._n_channels)

        self.apply(self._init_weights)

    @property
    def board_size(self) -> int:
        """
        盤面のサイズ

        Returns
        -------
        int
            盤面のサイズ
        """
        return self._board_size

    def _init_weights(self, module: nn.Module) -> None:
        """
        He初期化を適用する

        Parameters
        ----------
        module : nn.Module
            初期化するモジュール
        """
        if isinstance(module, (nn.Conv2d, nn.Linear)):
            nn.init.kaiming_normal_(
                module.weight, a=0.1, mode="fan_out", nonlinearity="leaky_relu"
            )
            if module.bias is not None:
                nn.init.constant_(module.bias, 0)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """
        Forward process

        Parameters
        ----------
        x : torch.Tensor
            入力テンソル

        Returns
        -------
        tuple[torch.Tensor, torch.Tensor]
            出力テンソル
        """
        y = self._conv(x)
        for block in self._res_blocks:
            y = block(y)

        # Policy
        p = self._policy_head(y)

        # Value
        v = self._value_head(y)

        return p, v

    def evaluate(self, board: np.ndarray, turn: int) -> tuple[np.ndarray, float]:
        """
        評価する

        Parameters
        ----------
        board : np.ndarray
            黒が1, 白が-1, 空が0の盤面 shape=(size, size)

        Returns
        -------
        tuple[np.ndarray, float]
            PolicyとValueのタプル
        """
        self.eval()
        with torch.inference_mode():
            x = ary_to_tensor(board, turn)
            policy, value = self(x)
            policy = policy.squeeze().numpy()
            value = value.item()
        return policy, value

    def get_tensor(self, game_state: GameState) -> torch.Tensor:
        """
        GameStateから入力を取得する

        Parameters
        ----------
        game_state : GameState
            現在のゲームの状況

        Returns
        -------
        T
        """
        return game_state_to_tensor(game_state)

    def save(self, path: Path) -> None:
        """
        モデルを保存する

        Parameters
        ----------
        path : Path
            保存先
        """
        parameters: dict[str, dict[str, Any]] = {}
        parameters[self._ARGS_KEY] = {"board_size": self._board_size}
        parameters[self._WEIGHTS_KEY] = self.state_dict()
        path.parent.mkdir(exist_ok=True, parents=True)
        torch.save(parameters, path)

    @classmethod
    def load(cls, path: Path) -> ReversiNet:
        """
        モデルを読み込む

        Parameters
        ----------
        path : Path
            読み込み元

        Returns
        -------
        ReversiNet
            モデル
        """
        parameters = torch.load(path)
        model = cls(**parameters[cls._ARGS_KEY])
        model.load_state_dict(parameters[cls._WEIGHTS_KEY])
        return model
