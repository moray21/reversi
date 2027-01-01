"""reversi_trainer.pvnet.dataset モジュールのテスト"""

from pathlib import Path

import numpy as np
import pytest
import torch
from reversi_core import GameState
from reversi_trainer.pvnet.dataset import (
    DatasetCompounder,
    ReversiDataset,
    SelfPlayDatasetCreator,
)


class _DummyEvaluator:
    """multiprocessing (spawn) でも利用可能な決定論的ダミー評価器"""

    def evaluate(
        self, state: GameState, temperature: float = 1.0
    ) -> tuple[tuple[int, int] | None, dict[tuple[int, int], float]]:
        """合法手の先頭を返し、一様確率分布を生成する

        Parameters
        ----------
        state : GameState
            ゲーム状態
        temperature : float, optional
            温度パラメータ, by default 1.0

        Returns
        -------
        tuple[tuple[int, int] | None, dict[tuple[int, int], float]]
            選択手と合法手に対する一様確率分布
        """
        _ = temperature
        legal = state.get_legal_points()
        if not legal:
            return None, {}
        uniform = 1.0 / len(legal)
        return legal[0], {action: uniform for action in legal}


def _make_sample_dataset(n: int, size: int = 4, offset: float = 0.0) -> ReversiDataset:
    """識別しやすい値を持つテスト用 ReversiDataset を作成する

    Parameters
    ----------
    n : int
        サンプル数
    size : int, optional
        盤面サイズ, by default 4
    offset : float, optional
        value に加えるオフセット, by default 0.0

    Returns
    -------
    ReversiDataset
        生成したデータセット
    """
    boards = torch.full((n, 3, size, size), offset, dtype=torch.float32)
    policies = torch.full((n, size, size), 1.0 / (size * size), dtype=torch.float32)
    values = torch.arange(n, dtype=torch.float32).unsqueeze(1) + offset
    return ReversiDataset(boards, policies, values)


class TestReversiDataset:
    """ReversiDataset のテスト"""

    def test_len(self) -> None:
        """データセットの長さが正しく返ることを確認する"""
        dataset = _make_sample_dataset(n=5, size=4, offset=1.0)

        assert len(dataset) == 5

    def test_getitem(self) -> None:
        """指定インデックスの要素が正しく取得できることを確認する"""
        dataset = _make_sample_dataset(n=5, size=4, offset=1.0)

        board, policy, value = dataset[2]

        assert board.shape == (3, 4, 4)
        assert policy.shape == (4, 4)
        assert value.shape == (1,)
        assert float(value.item()) == 3.0

    def test_get_all_data(self) -> None:
        """全データが正しい shape で取得できることを確認する"""
        dataset = _make_sample_dataset(n=5, size=4, offset=1.0)

        boards, policies, values = dataset.get_all_data()

        assert boards.shape == (5, 3, 4, 4)
        assert policies.shape == (5, 4, 4)
        assert values.shape == (5, 1)

    def test_save_and_load_round_trip(self, tmp_path: Path) -> None:
        """Save / load でデータ内容が保持されることを確認する

        Parameters
        ----------
        tmp_path : Path
            一時ディレクトリ
        """
        dataset = _make_sample_dataset(n=4, size=4, offset=2.5)
        path = tmp_path / "nested" / "dataset.pkl"

        dataset.save(path)
        assert path.is_file()

        loaded = ReversiDataset.load(path)
        assert len(loaded) == len(dataset)
        for orig, restored in zip(dataset.get_all_data(), loaded.get_all_data()):
            torch.testing.assert_close(orig, restored)


class TestSelfPlayDatasetCreator:
    """SelfPlayDatasetCreator のテスト"""

    def test_get_symmetry_returns_8_aligned_patterns(self) -> None:
        """盤面と方策が同一の8対称変換で生成されることを確認する"""
        creator = SelfPlayDatasetCreator(board_size=4, evaluator=_DummyEvaluator())
        board = np.arange(16, dtype=np.int8).reshape(4, 4)
        policy = np.arange(16, dtype=np.float32).reshape(4, 4)

        sym_boards, sym_policies = creator._get_symmetry(board, policy)

        assert len(sym_boards) == 8
        assert len(sym_policies) == 8
        for sb, sp in zip(sym_boards, sym_policies):
            np.testing.assert_array_equal(sb.astype(np.float32), sp)

    @pytest.mark.parametrize("size", [4, 6])
    def test_run_self_play_shapes_and_values(self, size: int) -> None:
        """自己対局の1ゲーム分の出力 shape と値域を確認する

        Parameters
        ----------
        size : int
            盤面サイズ
        """
        creator = SelfPlayDatasetCreator(
            board_size=size,
            evaluator=_DummyEvaluator(),
            n_game=1,
            random_area_ratio=0.5,
        )

        boards, policies, values = creator._run_self_play(seed=42)

        assert boards.ndim == 4
        assert boards.shape[1:] == (3, size, size)
        assert boards.shape[0] % 8 == 0
        assert policies.shape == (boards.shape[0], size, size)
        assert values.shape == (boards.shape[0], 1)
        assert torch.isfinite(boards).all()
        assert torch.isfinite(policies).all()
        assert torch.isfinite(values).all()
        torch.testing.assert_close(
            policies.sum(dim=(1, 2)),
            torch.ones(boards.shape[0], dtype=torch.float32),
            atol=1e-5,
            rtol=1e-5,
        )
        assert torch.all((values >= -1.0) & (values <= 1.0))

    def test_create_and_build(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Config 経由の生成と build が正常終了することを確認する

        Parameters
        ----------
        monkeypatch : pytest.MonkeyPatch
            テスト用モンキーパッチ
        """
        monkeypatch.setattr(
            "reversi_trainer.pvnet.dataset.process_map",
            lambda fn, args, **_kwargs: [fn(arg) for arg in args],
        )
        config = SelfPlayDatasetCreator.Config(n_game=1, random_area_ratio=1.0)
        creator = SelfPlayDatasetCreator.create(
            board_size=4, evaluator=_DummyEvaluator(), config=config
        )

        dataset = creator.build(n_jobs=1, seed=0)

        assert isinstance(dataset, ReversiDataset)
        assert len(dataset) > 0
        assert len(dataset) % 8 == 0


class TestDatasetCompounder:
    """DatasetCompounder のテスト"""

    def test_compound_without_old_dataset(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """過去データがない場合は新規データセットをそのまま返すことを確認する

        Parameters
        ----------
        monkeypatch : pytest.MonkeyPatch
            テスト用モンキーパッチ
        """
        monkeypatch.setattr(
            "reversi_trainer.pvnet.dataset.process_map",
            lambda fn, args, **_kwargs: [fn(arg) for arg in args],
        )
        creator = SelfPlayDatasetCreator(
            board_size=4, evaluator=_DummyEvaluator(), n_game=1
        )
        compounder = DatasetCompounder(old_ratio=0.5)

        dataset = compounder.compound(creator, dataset=None, n_jobs=1, seed=0)

        assert len(dataset) > 0
        assert len(dataset) % 8 == 0

    def test_compound_truncates_old_data_by_ratio(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """過去データの先頭を old_ratio に従って削減し新規データを結合することを確認する

        Parameters
        ----------
        monkeypatch : pytest.MonkeyPatch
            テスト用モンキーパッチ
        """
        monkeypatch.setattr(
            "reversi_trainer.pvnet.dataset.process_map",
            lambda fn, args, **_kwargs: [fn(arg) for arg in args],
        )
        creator = SelfPlayDatasetCreator(
            board_size=4, evaluator=_DummyEvaluator(), n_game=1
        )
        old_dataset = _make_sample_dataset(n=8, size=4, offset=100.0)
        expected_new = creator.build(n_jobs=1, seed=0)

        compounder = DatasetCompounder(old_ratio=0.75)
        combined = compounder.compound(creator, dataset=old_dataset, n_jobs=1, seed=0)

        # old_N=8, old_ratio=0.75 -> cut_old_N = int(8 * 0.25) = 2 -> 先頭2件削除で6件残る
        assert len(combined) == 6 + len(expected_new)
        _, _, values = combined.get_all_data()
        assert float(values[0].item()) == 102.0
        assert float(values[5].item()) == 107.0

    def test_compound_from_file_with_and_without_existing_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """過去データファイルの有無に応じた挙動を確認する

        Parameters
        ----------
        tmp_path : Path
            一時ディレクトリ
        monkeypatch : pytest.MonkeyPatch
            テスト用モンキーパッチ
        """
        monkeypatch.setattr(
            "reversi_trainer.pvnet.dataset.process_map",
            lambda fn, args, **_kwargs: [fn(arg) for arg in args],
        )
        creator = SelfPlayDatasetCreator(
            board_size=4, evaluator=_DummyEvaluator(), n_game=1
        )
        compounder = DatasetCompounder(old_ratio=0.5)

        missing_path = tmp_path / "missing.pkl"
        without_old = compounder.compound_from_file(
            missing_path, creator, n_jobs=1, seed=0
        )

        old_dataset = _make_sample_dataset(n=4, size=4, offset=10.0)
        old_path = tmp_path / "old.pkl"
        old_dataset.save(old_path)
        with_old = compounder.compound_from_file(old_path, creator, n_jobs=1, seed=0)

        # old_N=4, old_ratio=0.5 -> cut_old_N=2 -> 2件残る
        assert len(with_old) == len(without_old) + 2
