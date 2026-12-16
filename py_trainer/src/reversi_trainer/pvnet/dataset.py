"""
学習用のデータセットを定義するモジュール

Policy-Value Network用の学習データを自己対局によりデータセットを作成する

Classes
-------
ReversiDataset
    リバーシのデータセット
SelfPlayDatasetCreator
    自己対局の学習用データを作成する
"""

import multiprocessing as mp
import pickle
from itertools import repeat
from pathlib import Path

import numpy as np
import torch
from pydantic import BaseModel, ConfigDict
from reversi_core import GameState
from torch.utils.data import Dataset
from tqdm.contrib.concurrent import process_map

from ..agent import ActionEvaluator
from ..util import ary_to_tensor

type DatasetType = tuple[torch.Tensor, torch.Tensor, torch.Tensor]


class ReversiDataset(Dataset[DatasetType]):
    """リバーシのデータセット"""

    def __init__(
        self, boards: torch.Tensor, policies: torch.Tensor, values: torch.Tensor
    ) -> None:
        """
        初期化

        Parameters
        ----------
        boards : torch.Tensor
            盤面 shape=(n, 3, board_size, board_size)
        policies : torch.Tensor
            各盤面の行動の確率 shape=(n, board_size, board_size)
        values : torch.Tensor
            各盤面の勝敗の期待値 shape=(n, 1)
        """
        self._boards = boards
        self._policies = torch.Tensor(policies)
        self._values = torch.Tensor(values)

    def __len__(self) -> int:
        """データセットの長さを返す"""
        return len(self._boards)

    def __getitem__(self, index: int) -> DatasetType:
        """指定されたインデックスのサンプルを返す"""
        return self._boards[index], self._policies[index], self._values[index]

    def get_all_data(self) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """
        全データを返す

        Returns
        -------
        DatasetType
            盤面 (shape=(n, 3, board_size, board_size))
            方策 (shape=(n, board_size, board_size))
            評価値 (shape=(n, 1))
        """
        return (self._boards, self._policies, self._values)

    @classmethod
    def load(cls, path: Path) -> ReversiDataset:
        """
        データセットを読み込む

        Parameters
        ----------
        path : Path

        Returns
        -------
        ReversiDataset
        """
        with path.open("rb") as f:
            data = pickle.load(f)
        return cls(data["boards"], data["policies"], data["values"])

    def save(self, path: Path) -> None:
        """
        データセットを保存する

        Parameters
        ----------
        path : Path
        """
        data = {
            "boards": self._boards,
            "policies": self._policies,
            "values": self._values,
        }
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("wb") as f:
            pickle.dump(data, f)


class SelfPlayDatasetCreator:
    """自己対局の学習用データを作成する"""

    class Config(BaseModel):
        """
        設定値

        Attributes
        ----------
        n_game : int
            対局回数
        random_area_ratio : float
            確率的サンプリングをする手の割合
        """

        n_game: int
        random_area_ratio: float

        model_config = ConfigDict(frozen=True, extra="forbid")

    @classmethod
    def create(
        cls, board_size: int, evaluator: ActionEvaluator, config: Config
    ) -> SelfPlayDatasetCreator:
        """
        盤面のサイズと評価器、設定値を受け取りインスタンスを作成して返す

        Parameters
        ----------
        board_size : int
            盤面のサイズ
        evaluator : ActionEvaluator
            現状の評価器
        config : Config
            設定値

        Returns
        -------
        SelfPlayDatasetCreator
        """
        return cls(board_size, evaluator, **config.model_dump())

    def __init__(
        self,
        board_size: int,
        evaluator: ActionEvaluator,
        n_game: int = 100,
        random_area_ratio: float = 0.5,
    ) -> None:
        """
        初期化

        Parameters
        ----------
        board_size : int
            盤面のサイズ
        evaluator : ActionEvaluator
            現状の評価器
        n_game : int
            対局回数
        random_area_ratio : float, optional
            確率的サンプリングをする手の割合, by default 0.5
        """
        self._board_size = board_size
        self._evaluator = evaluator
        self._n_game = n_game
        self._random_area_ratio = random_area_ratio
        self._th_temperature = int(self._board_size * self._random_area_ratio)

    def build(self, n_jobs: int = 1, seed: int | None = None) -> ReversiDataset:
        """
        学習データを作成する

        Parameters
        ----------
        n_jobs : int, optional
            並列数, default 1
        seed : int | None, optional
            乱数のシード, default None

        Returns
        -------
        Dataset[T]
        """
        boards: list[torch.Tensor] = []
        policies: list[torch.Tensor] = []
        values: list[torch.Tensor] = []

        ctx = mp.get_context("spawn")
        args = (
            repeat(None, self._n_game)
            if seed is None
            else np.arange(seed, seed + self._n_game)
        )

        for b, p, v in process_map(
            self._run_self_play,
            args,
            total=self._n_game,
            max_workers=n_jobs,
            desc="self play",
            mp_context=ctx,
        ):
            boards.append(b)
            policies.append(p)
            values.append(v)

        return ReversiDataset(
            torch.concat(boards, dim=0),
            torch.concat(policies, dim=0),
            torch.concat(values, dim=0),
        )

    def _run_self_play(self, seed: int | None = None) -> DatasetType:
        """
        自己対局により学習データを生成する

        Parameters
        ----------
        seed : int | None, optional
            乱数のシード, default None

        Returns
        -------
        DatasetType
            盤面 (shape=(n, 3, board_size, board_size))
            方策 (shape=(n, board_size, board_size))
            評価値 (shape=(n, 1))
        """
        np.random.seed(seed)

        game_state = GameState(self._board_size)

        boards: list[np.ndarray] = []
        policies: list[np.ndarray] = []
        turns: list[int] = []

        n_hands = 0
        while not game_state.is_game_over():
            legal_points = game_state.get_legal_points()
            if not legal_points:
                continue

            # 温度パラメータを反映させた行動と選択確率分布を取得
            # 序盤は探索のために確率的サンプリング(temp=1.0)、中盤以降は最善手を選択(temp=0)
            temperature = (n_hands < self._th_temperature) * 1.0
            action, prob_dict = self._evaluator.evaluate(
                game_state, temperature=temperature
            )
            if action is None:
                continue

            # 盤面状態の保存
            boards.append(game_state.get_board_data())

            # 方策の保存
            p_vec = np.zeros((self._board_size, self._board_size), dtype=np.float32)
            for (r, c), prob in prob_dict.items():
                p_vec[r, c] = prob
            policies.append(p_vec)

            # 手番の保存
            turns.append(game_state.get_turn())

            # 着手の実行
            game_state.put_disc(action[0], action[1])
            n_hands += 1

        # ゲーム終了時の石の数
        delta_stone = game_state.n_black() - game_state.n_white()
        delta_stone = np.tanh(2 * delta_stone / (self._board_size**2))

        # Valueなど の計算
        row_boards: list[torch.Tensor] = []
        row_policies: list[np.ndarray] = []
        row_values: list[float] = []
        for board, policy, turn in zip(boards, policies, turns):
            sym_boards, sym_policies = self._get_symmetry(board, policy)
            row_boards.append(ary_to_tensor(np.array(sym_boards), turn))
            row_policies.extend(sym_policies)
            row_values.extend([turn * delta_stone] * len(sym_boards))

        return (
            torch.concat(row_boards, dim=0),
            torch.tensor(np.array(row_policies), dtype=torch.float32),
            torch.tensor(row_values, dtype=torch.float32).unsqueeze(1),
        )

    def _get_symmetry(
        self, board: np.ndarray, policy: np.ndarray
    ) -> tuple[list[np.ndarray], list[np.ndarray]]:
        """
        対称盤面を全て作成して返す

        Parameters
        ----------
        board : np.ndarray
            元となる盤面
        policy : np.ndarray
            元となる盤面に対するpolicy

        Returns
        -------
        tuple[list[np.ndarray], list[np.ndarray]]
            対称変換した盤面のリストとポリシーのリストのタプル
        """
        sym_boards: list[np.ndarray] = []
        sym_policies: list[np.ndarray] = []

        # 転置
        t_board = board.T
        t_policy = policy.T

        # 回転
        for k in range(4):
            sym_boards.append(np.rot90(board, k=k))
            sym_boards.append(np.rot90(t_board, k=k))
            sym_policies.append(np.rot90(policy, k=k))
            sym_policies.append(np.rot90(t_policy, k=k))

        return (sym_boards, sym_policies)


class DatasetCompounder:
    """データセットの調合器"""

    def __init__(self, old_ratio: float = 0.75) -> None:
        """
        初期化

        Parameters
        ----------
        old_ratio : float, optional
            過去データの利用率, by default 0.75
        """
        self._old_ratio = old_ratio

    def compound_from_file(
        self,
        path: Path | None,
        creator: SelfPlayDatasetCreator,
        n_jobs: int = 1,
        seed: int | None = None,
    ) -> ReversiDataset:
        """
        過去データ（ファイル保存済み）と調合して返す

        Parameters
        ----------
        path : Path | None
            過去データのパス, Noneの場合は過去データなし
        creator : SelfPlayDatasetCreator
            データセット作成器
        n_jobs : int, optional
            並列数, default 1
        seed : int | None, optional
            乱数のシード, default None

        Returns
        -------
        ReversiDataset
        """
        if path is not None and path.is_file():
            dataset = ReversiDataset.load(path)
        else:
            dataset = None
        return self.compound(creator, dataset, n_jobs, seed)

    def compound(
        self,
        creator: SelfPlayDatasetCreator,
        dataset: ReversiDataset | None = None,
        n_jobs: int = 1,
        seed: int | None = None,
    ) -> ReversiDataset:
        """
        過去データと調合する

        Parameters
        ----------
        creator : SelfPlayDatasetCreator
            データセット作成器
        dataset : ReversiDataset | None ,optional
            過去データでNoneの場合は過去データなし, default None
        n_jobs : int, optional
            並列数, default 1
        seed : int | None, optional
            乱数のシード, default None

        Returns
        -------
        ReversiDataset
            _description_
        """
        new_dataset = creator.build(n_jobs, seed)
        if dataset is None:
            return new_dataset

        (n_boards, n_policies, n_values) = new_dataset.get_all_data()
        (o_boards, o_policies, o_values) = dataset.get_all_data()

        # 古いデータを先頭から削減し、新しいデータを末尾に追加して保持する
        old_N = len(o_boards)
        cut_old_N = int(old_N * (1 - self._old_ratio))

        boards = torch.concat((o_boards[cut_old_N:], n_boards), dim=0)
        policies = torch.concat((o_policies[cut_old_N:], n_policies), dim=0)
        values = torch.concat((o_values[cut_old_N:], n_values), dim=0)

        return ReversiDataset(boards, policies, values)
