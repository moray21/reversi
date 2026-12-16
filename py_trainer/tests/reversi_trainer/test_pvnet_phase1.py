"""Phase 1修正箇所（MCTS・データセット・学習プロセッサ）の単体テスト"""

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import torch
from reversi_core import GameState
from reversi_trainer.agent import ActionEvaluator
from reversi_trainer.pvnet.dataset import (
    DatasetCompounder,
    ReversiDataset,
    SelfPlayDatasetCreator,
)
from reversi_trainer.pvnet.mcts import PVMCTS
from reversi_trainer.pvnet.nn import ReversiNet
from reversi_trainer.pvnet.processor import TotalTrainProcessor
from reversi_trainer.pvnet.trainer import NetworkTrainer


class _UniformNet(ReversiNet):
    """均等な方策と評価値0を返すテスト用ネットワーク"""

    def __init__(self, board_size: int) -> None:
        super().__init__(board_size)

    def evaluate(self, board: np.ndarray, turn: int) -> tuple[np.ndarray, float]:
        """均等な方策と0.0を返す"""
        n = self._board_size
        return np.ones((n, n), dtype=np.float32), 0.0


def test_pvmcts_evaluates_terminal_sim_state_not_root() -> None:
    """終局ノードでルートではなく終局盤面(sim_state)の石差を評価すること"""
    # ルート時点で手番側(白)が5石負けているが、終局まで読み切れば(3,2)で逆転勝ち(+4)、(3,1)で負け(-4)になる局面
    state = GameState(4)
    for r, c in [
        (0, 1),
        (0, 2),
        (0, 3),
        (2, 0),
        (3, 0),
        (0, 0),
        (2, 3),
        (1, 3),
        (1, 0),
    ]:
        state.put_disc(r, c)

    mcts = PVMCTS(
        evaluator=_UniformNet(4), n_simulations=60, c_puct=1.414, dirichlet_eps=0.0
    )
    best_action, policy = mcts.search(state)
    assert best_action in {(3, 2), (3, 3)}
    assert policy[(3, 2)] > policy[(3, 1)]


def test_get_symmetry_generates_all_8_symmetries() -> None:
    """_get_symmetryがk=0を含む全8対称の盤面と方策を生成すること"""
    evaluator = MagicMock(spec=ActionEvaluator)
    creator = SelfPlayDatasetCreator(board_size=4, evaluator=evaluator)

    # 非対称な4x4盤面と、特定1マスだけ1.0の方策
    board = np.array(
        [[1, -1, 0, 0], [0, 1, 0, 0], [0, 0, -1, 1], [0, 0, 0, 0]], dtype=np.int8
    )
    policy = np.zeros((4, 4), dtype=np.float32)
    policy[0, 1] = 1.0  # board[0, 1] == -1 の位置に対応させる

    sym_boards, sym_policies = creator._get_symmetry(board, policy)

    assert len(sym_boards) == 8
    assert len(sym_policies) == 8

    # 全8盤面が互いに異なること
    unique_boards = {b.tobytes() for b in sym_boards}
    assert len(unique_boards) == 8

    # 元の盤面(k=0)と単純転置(board.T)が含まれること
    assert board.tobytes() in unique_boards
    assert board.T.tobytes() in unique_boards

    # 各対称変換で方策の1.0位置が盤面上の-1位置と一致すること
    for sym_b, sym_p in zip(sym_boards, sym_policies):
        r, c = np.unravel_index(np.argmax(sym_p), sym_p.shape)
        assert sym_b[r, c] == -1
        assert float(sym_p.sum()) == 1.0


def test_dataset_compounder_evicts_oldest_and_keeps_newest() -> None:
    """DatasetCompounderが古いデータを先頭から捨てて新データを末尾に残すこと"""
    old_boards = torch.arange(4, dtype=torch.float32).reshape(4, 1, 1, 1)
    old_policies = torch.arange(4, dtype=torch.float32).reshape(4, 1, 1)
    old_values = torch.arange(4, dtype=torch.float32).reshape(4, 1)
    old_dataset = ReversiDataset(old_boards, old_policies, old_values)

    new_boards = torch.tensor([10.0, 11.0], dtype=torch.float32).reshape(2, 1, 1, 1)
    new_policies = torch.tensor([10.0, 11.0], dtype=torch.float32).reshape(2, 1, 1)
    new_values = torch.tensor([10.0, 11.0], dtype=torch.float32).reshape(2, 1)
    new_dataset = ReversiDataset(new_boards, new_policies, new_values)

    creator = MagicMock(spec=SelfPlayDatasetCreator)
    creator.build.return_value = new_dataset

    compounder = DatasetCompounder(old_ratio=0.5)
    merged = compounder.compound(creator, old_dataset, n_jobs=1, seed=0)
    boards, _, values = merged.get_all_data()

    # old(0,1,2,3)の先頭50%(0,1)が捨てられ、残った(2,3)の末尾にnew(10,11)が結合される
    assert boards.flatten().tolist() == [2.0, 3.0, 10.0, 11.0]
    assert values.flatten().tolist() == [2.0, 3.0, 10.0, 11.0]


def test_processor_eval_has_no_dirichlet_and_retries_use_distinct_seeds(
    tmp_path: Path,
) -> None:
    """評価対局ではディリクレノイズが無効化され、リトライごとにシードが変わること"""
    processor = TotalTrainProcessor(
        output_dir=tmp_path,
        board_size=4,
        agent_config=PVMCTS.Config(
            n_simulations=4, c_puct=1.414, dirichlet_alpha=0.3, dirichlet_eps=0.25
        ),
        dataset_creator_config=SelfPlayDatasetCreator.Config(
            n_game=2, random_area_ratio=0.5
        ),
        model_train_config=NetworkTrainer.Config(
            n_epoch=1,
            batch_size=4,
            lr=1e-3,
            weight_decay=0.0,
            patience=1,
            min_delta=0.0,
            print_step=1,
        ),
        use_old_dataset_ratio=0.5,
        th_win_ratio=1.1,  # 必ずリトライさせる
        n_max_update_loop=3,
        n_jobs=1,
        seed=42,
    )

    from reversi_trainer.pvnet.processor import TrainHistory

    history = TrainHistory.get_latest(tmp_path)
    _, dataset_builder, _, cvc_manager = processor._set_latest_object(history)
    assert isinstance(dataset_builder._evaluator, PVMCTS)
    assert dataset_builder._evaluator._dirichlet_eps == 0.25
    assert isinstance(cvc_manager._players[1], PVMCTS)
    assert isinstance(cvc_manager._players[-1], PVMCTS)
    assert cvc_manager._players[1]._dirichlet_eps == 0.0
    assert cvc_manager._players[-1]._dirichlet_eps == 0.0

    # リトライ時に渡されるシードが毎回異なることを検証
    recorded_build_seeds: list[int | None] = []
    recorded_eval_seeds: list[int | None] = []

    dummy_ds = ReversiDataset(
        torch.zeros((4, 3, 4, 4), dtype=torch.float32),
        torch.full((4, 4, 4), 1.0 / 16.0, dtype=torch.float32),
        torch.zeros((4, 1), dtype=torch.float32),
    )

    def fake_build(n_jobs: int = 1, seed: int | None = None) -> ReversiDataset:
        recorded_build_seeds.append(seed)
        return dummy_ds

    def fake_play(n_match: int, n_jobs: int = 1, seed: int | None = None) -> float:
        recorded_eval_seeds.append(seed)
        return 0.0

    # _set_latest_object を差し替えてシード変化だけ確認
    model = ReversiNet(4)
    fake_builder = MagicMock(spec=SelfPlayDatasetCreator)
    fake_builder.build.side_effect = fake_build
    fake_trainer = NetworkTrainer.create(model, processor._model_train_config)
    fake_cvc = MagicMock()
    fake_cvc.play.side_effect = fake_play
    processor._set_latest_object = MagicMock(  # type: ignore[method-assign]
        return_value=(model, fake_builder, fake_trainer, fake_cvc)
    )

    _, updated = processor.train_1step(tmp_path, n_eval_match=2)
    assert updated is False
    assert len(recorded_build_seeds) == 3
    assert len(set(recorded_build_seeds)) == 3
    assert len(recorded_eval_seeds) == 3
    assert len(set(recorded_eval_seeds)) == 3
