"""エージェント同士の対局を管理するクラスを定義するモジュール"""

import multiprocessing as mp
from itertools import repeat
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import numpy as np
from matplotlib import pyplot as plt
from pydantic import BaseModel
from reversi_core import GameState
from tqdm.contrib.concurrent import process_map

from .agent import AiAgent


class CvCRepo(BaseModel):
    """
    対戦記録を管理するディレクトリのパスを管理するクラス

    Attributes
    ----------
    output_dir : Path
        ディレクトリ
    """

    output_dir: Path

    @property
    def txt_path(self) -> Path:
        """勝率を保存したテキストファイルのパスを返す"""
        return self.output_dir / "win_ratios.txt"

    @property
    def png_path(self) -> Path:
        """勝率を可視化した画像のパスを返す"""
        return self.output_dir / "win_ratios.png"


class CvCRecord(BaseModel):
    """
    勝率を管理するクラス

    Attributes
    ----------
    repo : CvCRepo
        リポジトリ
    history : list[float]
        勝率のリスト
    """

    repo: CvCRepo
    history: list[float]

    def add(self, value: float) -> None:
        """履歴に値を追加する"""
        self.history.append(value)

    def __len__(self) -> int:
        """historyのサイズを返す"""
        return len(self.history)

    @classmethod
    def load(cls, repo: CvCRepo) -> CvCRecord:
        """現状の状態を読み込んで返す"""
        if not repo.txt_path.is_file():
            return cls(repo=repo, history=[])

        history = np.loadtxt(repo.txt_path, delimiter=",").tolist()
        if isinstance(history, float):
            history = [history]
        return cls(repo=repo, history=history)

    def save(self) -> None:
        """履歴を保存する"""
        self.repo.txt_path.parent.mkdir(parents=True, exist_ok=True)

        # text
        np.savetxt(self.repo.txt_path, self.history, delimiter=",")

        # png
        plt.figure(figsize=(10, 4))
        plt.plot(self.history)
        plt.title("Win Ratio (vs random)")
        plt.xlabel("n train")
        plt.ylabel("win ratio")
        plt.grid()
        plt.ylim(-0.01, 1.01)
        plt.savefig(self.repo.png_path)
        plt.clf()
        plt.close()


class CvCManager:
    """CPU vs CPUを行うクラス"""

    def __init__(
        self,
        board_size: int,
        player1: AiAgent,
        player2: AiAgent,
        coef_draw: float = 0.0,
    ) -> None:
        """
        初期化

        Parameters
        ----------
        board_size : int
            盤面のサイズ
        player1 : AiAgent
            プレーヤー（黒）
        player2 : AiAgent
            プレーヤー（白）
        coef_draw : float, optional
            引き分けに付与するポイント, default 0.0
        """
        self._board_size = board_size
        self._players = {1: player1, -1: player2}
        self._coef_draw = coef_draw

        self._history: list[float] = []

    def play(self, n_match: int, n_jobs: int = 1, seed: int | None = None) -> float:
        """
        対局を行い勝率の測定を行う

        Parameters
        ----------
        n_match: int
            対局回数
        n_jobs : int, optional
            並列数, by default 1
        seed : int | None, optional
            乱数のシード, default None

        Returns
        -------
        float
        """
        ctx = mp.get_context("spawn")
        args = (
            repeat(None, n_match) if seed is None else np.arange(seed, seed + n_match)
        )

        winners = np.array(
            process_map(
                self._run_1play,
                args,
                total=n_match,
                max_workers=n_jobs,
                desc="cvc",
                mp_context=ctx,
            )
        )
        ratio = float(np.mean(winners == -1)) + self._coef_draw * float(
            np.mean(winners == 0)
        )
        return ratio

    def _run_1play(self, seed: int | None = None) -> int:
        """
        対局を行いその勝者を返す

        Parameters
        ----------
        seed : int | None, optional
            乱数のシード, default None

        Returns
        -------
        int
            1: 黒の勝ち, -1: 白の勝ち
        """
        np.random.seed(seed)

        game_state = GameState(self._board_size)
        while not game_state.is_game_over():
            legal_points = game_state.get_legal_points()
            if not legal_points:
                continue

            player = self._players[game_state.get_turn()]
            action = player.select_hand(game_state)
            if action is None:
                continue

            # 着手の実行
            game_state.put_disc(action[0], action[1])

        # ゲーム終了時の勝者判定 (1: 黒勝, -1: 白勝, 0: 引き分け)
        winner = game_state.get_winner()
        assert winner is not None
        return winner
