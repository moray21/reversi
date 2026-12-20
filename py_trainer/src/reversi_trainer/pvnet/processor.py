"""自己対局による学習プロセスを定義するモジュール"""

import copy
import os
import random
from pathlib import Path

import numpy as np
import torch
from pydantic import BaseModel
from torch.utils.data import DataLoader

from ..cvc import CvCManager, CvCRecord, CvCRepo
from ..util import count_elapsed, num_threads
from .dataset import DatasetCompounder, ReversiDataset, SelfPlayDatasetCreator
from .mcts import PVMCTS
from .nn import ReversiNet
from .repository import HistoryRepo
from .trainer import NetworkTrainer


class TrainHistory(BaseModel):
    """
    学習履歴を管理するクラス

    Attributes
    ----------
    output_dir : Path
        出力ディレクトリ
    step : int
        現在の学習ステップ数
    cvc_record : CvCRecord
        対戦履歴
    """

    output_dir: Path
    step: int
    cvc_record: CvCRecord

    @property
    def history_dir(self) -> Path:
        """履歴ディレクトリを取得する"""
        return self.output_dir / "histories"

    @property
    def history_repo(self) -> HistoryRepo:
        """履歴リポジトリを取得する"""
        return HistoryRepo(output_dir=self.history_dir, step=self.step)

    @property
    def latest_model_path(self) -> Path | None:
        """最新のモデルパスを取得する"""
        return self.history_repo.model_path if self.step != 0 else None

    @property
    def latest_dataset_path(self) -> Path | None:
        """最新のデータセットパスを取得する"""
        return self.history_repo.dataset_path if self.step != 0 else None

    @classmethod
    def get_latest(cls, output_dir: Path) -> TrainHistory:
        """最新の履歴を取得する"""
        cvc_repo = CvCRepo(output_dir=output_dir)
        cvc_record = CvCRecord.load(cvc_repo)
        latest_step = len(cvc_record)
        return cls(output_dir=output_dir, step=latest_step, cvc_record=cvc_record)

    def save(self) -> None:
        """履歴を保存する"""
        self.cvc_record.save()

    def add_train_result(self, win_ratio: float) -> None:
        """
        学習結果を追加する

        Parameters
        ----------
        win_ratio : float
            勝率
        """
        self.cvc_record.add(win_ratio)
        self.step += 1


class TotalTrainProcessor:
    """学習を実行するクラス"""

    def __init__(
        self,
        output_dir: Path,
        board_size: int,
        agent_config: PVMCTS.Config,
        dataset_creator_config: SelfPlayDatasetCreator.Config,
        model_train_config: NetworkTrainer.Config,
        use_old_dataset_ratio: float = 0.75,
        th_win_ratio: float = 0.6,
        n_max_update_loop: int = 5,
        coef_draw: float = 0.0,
        n_jobs: int = 1,
        seed: int = 42,
    ) -> None:
        """
        初期化

        Parameters
        ----------
        output_dir : Path
            出力ディレクトリ
        board_size : int
            盤面のサイズ
        agent_config : PVMCTS.Config
            エージェントの設定値
        dataset_creator_config: SelfPlayDatasetCreator.Config
            データセット作成時の設定値
        model_train_config: NetworkTrainer.Config
            モデル学習の設定値
        use_old_dataset_ratio : float, optional
            古いデータセットの利用率, default 0.75
        th_win_ratio: float, optional
            モデルを更新する際の勝率, default 0.6
        n_max_update_loop : int, optional
            モデル未更新の待機最大回数, default 5
        coef_draw : float, optional
            評価時に引き分けに付与するポイント, default 0.0
        n_jobs : int, optional
            並列数, by default 1
        seed: int, optional
            乱数のシード, default 42
        """
        self._output_dir = output_dir
        self._board_size = board_size
        self._agent_config = agent_config
        self._dataset_creator_config = dataset_creator_config
        self._model_train_config = model_train_config
        self._dataset_compounder = DatasetCompounder(use_old_dataset_ratio)
        self._th_win_ratio = th_win_ratio
        self._n_max_update_loop = n_max_update_loop
        self._coef_draw = coef_draw
        self._n_jobs = n_jobs
        self._seed = seed

    def train(self, n_train_step: int = 10, n_eval_match: int = 10) -> None:
        """
        学習を複数サイクル実行する

        Parameters
        ----------
        n_train_step : int, optional
            学習サイクル数, default 10
        n_eval_match : int, optional
            評価用の対局数, default 10
        """
        last_step = TrainHistory.get_latest(self._output_dir).step
        if n_train_step <= last_step:
            print(f"Already Trained: latest step '{last_step}'")
            return

        for i in range(last_step + 1, n_train_step + 1):
            print("=" * 20, f"Loop {i}", "=" * 20)
            _, is_update = self.train_1step(self._output_dir, n_eval_match)
            print("\n")

            # 更新に失敗した場合は終了
            if not is_update:
                print("Failed to update model.")
                break

    @count_elapsed()
    def train_1step(
        self, output_dir: Path, n_eval_match: int = 10
    ) -> tuple[TrainHistory, bool]:
        """
        学習の1サイクルを実行する

        Parameters
        ----------
        output_dir : Path
            出力ディレクトリ
        n_eval_match : int, optional
            評価用の対局数, default 10

        Returns
        -------
        TrainHistory
            学習履歴
        bool
            更新に成功したかどうか
        """
        self._set_seed()

        # 最新の状態を把握
        history = TrainHistory.get_latest(output_dir)
        model, dataset_builder, network_trainer, cvc_manager = self._set_latest_object(
            history
        )

        # 世代交代できるまで自己対局→学習
        dataset: ReversiDataset | None = None
        is_update = False
        step_seed = self._seed + history.step * 100_000
        for loop_idx in range(self._n_max_update_loop):
            loop_seed = step_seed + loop_idx * 10_000
            eval_seed = loop_seed + 5_000

            # 自己対局によるデータセットの作成
            print("Generating new dataset")
            if dataset is None:
                dataset = self._dataset_compounder.compound_from_file(
                    history.latest_dataset_path,
                    dataset_builder,
                    self._n_jobs,
                    loop_seed,
                )
            else:
                dataset = self._dataset_compounder.compound(
                    dataset_builder, dataset, self._n_jobs, loop_seed
                )
            loader = DataLoader(
                dataset, batch_size=self._model_train_config.batch_size, shuffle=True
            )

            # モデルの重みの更新
            print("Run training")
            with num_threads(self._n_jobs), count_elapsed():
                network_trainer.train(loader)

            # 評価
            print("Run vs prev gen")
            win_ratio = cvc_manager.play(n_eval_match, self._n_jobs, eval_seed)
            print(f"Win ratio: {win_ratio:.4f}")

            is_update = win_ratio >= self._th_win_ratio
            if is_update:
                # 保存
                history.add_train_result(win_ratio)
                history.save()
                if history.latest_model_path is not None:
                    model.save(history.latest_model_path)
                network_trainer.plot_history(history.history_repo.loss_path)
                if history.latest_dataset_path is not None:
                    dataset.save(history.latest_dataset_path)

                break

        return history, is_update

    def _set_latest_object(
        self, history: TrainHistory
    ) -> tuple[ReversiNet, SelfPlayDatasetCreator, NetworkTrainer, CvCManager]:
        """
        最新の状態のモデルを取り入れた各種オブジェクトを返す

        Parameters
        ----------
        history : TrainHistory

        Returns
        -------
        tuple[ReversiNet, SelfPlayDatasetCreator, NetworkTrainer, CvCManager]
        """
        # モデルの読み込み
        model_path = history.latest_model_path
        if isinstance(model_path, Path) and model_path.is_file():
            model = ReversiNet.load(model_path)
        else:
            model = ReversiNet(self._board_size)

        prev_model = copy.deepcopy(model)
        selfplay_agent = PVMCTS.create(prev_model, self._agent_config)
        dataset_builder = SelfPlayDatasetCreator.create(
            self._board_size, selfplay_agent, self._dataset_creator_config
        )
        network_trainer = NetworkTrainer.create(model, self._model_train_config)

        # 評価対局ではディリクレノイズを無効化する
        eval_config = self._agent_config.model_copy(
            update={"n_simulations": 600, "dirichlet_eps": 0.0}
        )
        eval_prev_agent = PVMCTS.create(prev_model, eval_config)
        eval_agent = PVMCTS.create(model, eval_config)
        cvc_manager = CvCManager(
            self._board_size, eval_prev_agent, eval_agent, self._coef_draw
        )
        return (model, dataset_builder, network_trainer, cvc_manager)

    def _set_seed(self) -> None:
        """乱数のシードをセットする"""
        random.seed(self._seed)
        np.random.seed(self._seed)
        torch.manual_seed(self._seed)
        torch.cuda.manual_seed(self._seed)
        torch.cuda.manual_seed_all(self._seed)

        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False

        os.environ["PYTHONHASHSEED"] = str(self._seed)

        os.environ["CUBLAS_WORKSPACE_CONFIG"] = ":4096:8"
        torch.use_deterministic_algorithms(True)
