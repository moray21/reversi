"""学習のエントリーポイント"""

import tomllib
from pathlib import Path

import click
from pydantic import BaseModel, ConfigDict

from ..exporter import Exporter
from .dataset import SelfPlayDatasetCreator
from .mcts import PVMCTS
from .nn import ReversiNet
from .processor import TotalTrainProcessor, TrainHistory
from .trainer import NetworkTrainer


class Config(BaseModel):
    """
    全体の設定

    Attributes
    ----------
    output_dir : Path
        出力先のディレクトリ
    board_size : int
        盤面のサイズ
    n_iter : int
        自己対局 -> 学習のループ数
    n_vs_random_once : int
        ランダムとの勝率を出す際に行う対局数
    coef_draw : float
        評価時に引き分けに付与するポイント
    n_jobs : int, optional
        並列数
    seed : int
        乱数のシード
    dataset : SelfPlayDatasetCreator.Config
        データセットの設定
    use_old_dataset_ratio : float
        古いデータセットの利用率
    train : NetworkTrainer.Config
        モデル学習の設定
    th_win_ratio: float
        モデルを更新する際の勝率
    n_max_update_loop : int
        1サイクルにおける更新（自己対局→学習）の最大ループ数
    agent : PVMCTS.Config
        モンテカルロ木探索の設定
    """

    output_dir: Path
    board_size: int
    n_iter: int
    n_vs_random_once: int
    coef_draw: float
    n_jobs: int
    seed: int
    dataset: SelfPlayDatasetCreator.Config
    use_old_dataset_ratio: float
    train: NetworkTrainer.Config
    th_win_ratio: float
    n_max_update_loop: int
    agent: PVMCTS.Config

    model_config = ConfigDict(frozen=True, extra="forbid")

    @classmethod
    def load(cls, path: Path) -> Config:
        """
        設定ファイルからインスタンスを作成する

        Parameters
        ----------
        path : Path
            設定の書かれたtomlファイル

        Returns
        -------
        Config
        """
        with path.open("rb") as f:
            data = tomllib.load(f)
        return cls.model_validate(data)


@click.command()
@click.argument("config_file", type=Path, help="設定ファイルのパス")
def main(config_file: Path) -> None:
    """学習の実行"""
    # 学習
    config = Config.load(config_file)
    processor = TotalTrainProcessor(
        config.output_dir,
        config.board_size,
        config.agent,
        config.dataset,
        config.train,
        config.use_old_dataset_ratio,
        config.th_win_ratio,
        config.n_max_update_loop,
        config.coef_draw,
        config.n_jobs,
        config.seed,
    )
    processor.train(config.n_iter, config.n_vs_random_once)

    # 設定の保存
    config_file.copy(config.output_dir / config_file.name)

    # モデルの変換
    history = TrainHistory.get_latest(config.output_dir)
    if history.latest_model_path is not None:
        model = ReversiNet.load(history.latest_model_path)
        onnx_path = (
            config.output_dir
            / f"model_weights.{config.board_size}x{config.board_size}.onnx"
        )

        exporter = Exporter(config.board_size)
        exporter.export_to_onnx(onnx_path, model)
