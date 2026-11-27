"""onnxモデルを出力管理するモジュール"""

from pathlib import Path

import onnx
import torch
from reversi_core import GameState

from .agent import Network


class Exporter[T, Q]:
    """モデルをonnx形式で出力するエクスポーター"""

    def __init__(self, board_size: int) -> None:
        """
        初期化

        Parameters
        ----------
        board_size : int
            盤面のサイズ
        """
        self._board_size = board_size

    def export_to_onnx(self, path: Path, model: Network[T, Q]) -> None:
        """
        学習済みモデルをONNX形式にエクスポートする

        Parameters
        ----------
        path : Path
            モデルのパス
        model : nn.Module
            学習済みモデル
        """
        model.eval()

        # ダミー入力テンソル（Shape: [Batch, Channels, Height, Width]）の用意
        game_state = GameState(self._board_size)
        x = model.get_tensor(game_state)

        # ONNX エクスポート実行
        path.parent.mkdir(exist_ok=True, parents=True)
        torch.onnx.export(
            model,
            x,  # type: ignore
            str(path),
            external_data=False,  # モデルの重みも含めて保存する
            do_constant_folding=True,  # 定数たたみ込み
            input_names=["board"],
            output_names=["policy", "value"],
            dynamic_shapes=[
                {0: "batch_size"}  # バッチサイズを動的に変更可能にする
            ],
        )
        print(f"ONNX model successfully exported to: {path}")

        # メタデータの削除
        self._clean_metadata(path)

    def _clean_metadata(self, path: Path) -> None:
        """
        メタデータ等を削除する

        Parameters
        ----------
        path : Path
            onnxモデルのファイルパス
        """
        # ONNXモデルを読み込み
        model = onnx.load(path)

        # メタデータプロパティをクリア
        model.metadata_props.clear()
        for node in model.graph.node:
            node.metadata_props.clear()

        # 保存
        onnx.save(model, path)
