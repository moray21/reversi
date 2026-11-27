"""ローカルファイルとやりとりを行うクラスを定義するモジュール"""

from pathlib import Path

from pydantic import BaseModel


class HistoryRepo(BaseModel):
    """
    履歴ディレクトリのパスを管理するクラス

    Attributes
    ----------
    output_dir : Path
        出力ディレクトリ
    step : int
        現在の学習ステップ数
    """

    output_dir: Path
    step: int

    @property
    def model_path(self) -> Path:
        """モデルの重みのパス"""
        return self.output_dir / f"model_weights_{self.step}.pth"

    @property
    def loss_path(self) -> Path:
        """学習曲線の画像のパス"""
        return self.output_dir / f"loss_{self.step}.png"

    @property
    def dataset_path(self) -> Path:
        """データセットのパス"""
        return self.output_dir / f"dataset_{self.step}.pickle"
