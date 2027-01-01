"""reversi_trainer.exporter モジュールのテスト"""

from pathlib import Path

import onnx
import pytest
import torch
from reversi_trainer.exporter import Exporter
from reversi_trainer.pvnet.nn import ReversiNet


class TestExporter:
    """Exporter のテスト"""

    @pytest.mark.parametrize("size", [4, 6, 8])
    def test_export_to_onnx_creates_clean_model(
        self, tmp_path: Path, size: int
    ) -> None:
        """ONNX 出力が生成されメタデータが削除されることを確認する

        Parameters
        ----------
        tmp_path : Path
            一時ディレクトリ
        size : int
            盤面サイズ
        """
        torch.manual_seed(0)
        model = ReversiNet(board_size=size)
        exporter = Exporter[torch.Tensor, tuple[torch.Tensor, torch.Tensor]](
            board_size=size
        )
        output_path = tmp_path / f"model_{size}.onnx"

        exporter.export_to_onnx(output_path, model)

        assert output_path.is_file()
        onnx_model = onnx.load(output_path)
        assert len(onnx_model.metadata_props) == 0
        for node in onnx_model.graph.node:
            assert len(node.metadata_props) == 0
        assert [i.name for i in onnx_model.graph.input] == ["board"]
        assert [o.name for o in onnx_model.graph.output] == ["policy", "value"]
