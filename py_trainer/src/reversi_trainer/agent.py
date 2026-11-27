"""インターフェースの定義"""

from abc import ABC, abstractmethod
from typing import Protocol

from reversi_core import GameState
from torch import nn


class AiAgent(Protocol):
    """AIエージェントのインターフェース"""

    def select_hand(self, state: GameState) -> tuple[int, int] | None:
        """
        指し手を取得する

        Parameters
        ----------
        state : GameState
            ゲームの状態

        Returns
        -------
        tuple[int, int] | None
            指し手。Noneの場合はパス。
        """
        ...


class ActionEvaluator(Protocol):
    """合法手の評価器のインターフェース"""

    def evaluate(
        self, state: GameState, temperature: float = 0
    ) -> tuple[tuple[int, int] | None, dict[tuple[int, int], float]]:
        """
        次の手を評価する

        Parameters
        ----------
        state : GameState
            ゲームの状態
        temperature : float
            温度パラメータ, default 0

        Returns
        -------
        tuple[tuple[int, int] | None, dict[tuple[int, int], float]]
            最善手と思われる手と全合法手の評価値の辞書 (合計は1)
        """
        ...


class Network[T, Q](nn.Module, ABC):
    """Networkの基底クラス"""

    @abstractmethod
    def forward(self, x: T) -> Q:
        """
        forward処理

        Parameters
        ----------
        x : T

        Returns
        -------
        Q
        """
        ...

    @abstractmethod
    def get_tensor(self, game_state: GameState) -> T:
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
        ...
