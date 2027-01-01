"""reversi_trainer.pvnet.mcts モジュールのテスト"""

from typing import cast

import numpy as np
import pytest
from reversi_core import GameState
from reversi_trainer.pvnet.mcts import PVMCTS, MCTSNode
from reversi_trainer.pvnet.nn import ReversiNet


class _ConstantEvaluator:
    """一定の Policy / Value を返すテスト用評価器"""

    def __init__(
        self, board_size: int, policy_value: float = 0.0, value: float = 0.25
    ) -> None:
        """初期化する

        Parameters
        ----------
        board_size : int
            盤面サイズ
        policy_value : float, optional
            全マスに設定する Policy 値, by default 0.0
        value : float, optional
            返す Value 値, by default 0.25
        """
        self._board_size = board_size
        self._policy_value = policy_value
        self._value = value

    @property
    def board_size(self) -> int:
        """盤面サイズを返す"""
        return self._board_size

    def evaluate(self, board: np.ndarray, turn: int) -> tuple[np.ndarray, float]:
        """固定の Policy 配列と Value を返す

        Parameters
        ----------
        board : np.ndarray
            盤面配列
        turn : int
            手番

        Returns
        -------
        tuple[np.ndarray, float]
            Policy と Value のタプル
        """
        _ = (board, turn)
        policy = np.full(
            (self._board_size, self._board_size), self._policy_value, dtype=np.float32
        )
        return policy, self._value


def _make_one_move_before_game_over_4x4() -> GameState:
    """4x4 で次の1手で終局する局面を作成する"""
    state = GameState(4)
    # 終局1手前まで合法手の先頭を打ち進める
    for _ in range(16):
        legal = state.get_legal_points()
        if len(legal) == 1:
            copy_state = state.copy()
            r, c = legal[0]
            copy_state.put_disc(r, c)
            if copy_state.is_game_over():
                return state
        if not legal:
            break
        r, c = legal[0]
        state.put_disc(r, c)
        if state.is_game_over():
            break
    raise AssertionError("終局1手前の局面を作成できませんでした")


def _make_terminal_state_4x4() -> GameState:
    """4x4 で終局済みの局面を作成する"""
    state = GameState(4)
    while not state.is_game_over():
        legal = state.get_legal_points()
        assert legal
        r, c = legal[0]
        state.put_disc(r, c)
    return state


class TestMCTSNode:
    """MCTSNode のテスト"""

    def test_initial_properties_and_q_value(self) -> None:
        """初期状態のプロパティと未訪問時の q_value を確認する"""
        node = MCTSNode(prior=0.5, turn=1)

        assert node.is_root
        assert node.parent is None
        assert node.is_leaf
        assert node.prior == 0.5
        assert node.turn == 1
        assert node.n_visits == 0
        assert node.q_value == 0.0
        assert node.children_n_visits == {}

    def test_expand_respects_default_and_explicit_child_turns(self) -> None:
        """Expand で手番指定および既存子ノード非上書きを確認する"""
        root = MCTSNode(prior=1.0, turn=1)
        root.expand({(0, 1): 0.4, (1, 0): 0.6})

        assert not root.is_leaf
        _, c1 = root.select_hand(c_puct=1.0)
        assert c1.turn == -1

        # 既存ノードは上書きされず、新規ノードには child_turns が適用される
        root.expand({(0, 1): 0.9, (2, 3): 0.8}, child_turns={(0, 1): 1, (2, 3): 1})
        assert root.children_n_visits == {(0, 1): 0, (1, 0): 0, (2, 3): 0}
        same_turn_child = root._children[(2, 3)]
        existing_child = root._children[(0, 1)]
        assert same_turn_child.turn == 1
        assert existing_child.turn == -1
        assert existing_child.prior == 0.4

    def test_backpropagate_handles_alternating_and_same_turns(self) -> None:
        """Backpropagate が手番の一致・不一致に応じて符号を反転することを確認する"""
        root = MCTSNode(prior=1.0, turn=1)
        root.expand({(0, 0): 0.5, (0, 1): 0.5}, child_turns={(0, 0): -1, (0, 1): 1})

        opp_child = root._children[(0, 0)]
        opp_child.backpropagate(0.8)

        assert opp_child.n_visits == 1
        assert opp_child.q_value == pytest.approx(0.8)
        assert root.n_visits == 1
        assert root.q_value == pytest.approx(-0.8)

        same_child = root._children[(0, 1)]
        same_child.backpropagate(0.4)

        assert same_child.n_visits == 1
        assert same_child.q_value == pytest.approx(0.4)
        assert root.n_visits == 2
        assert root.q_value == pytest.approx((-0.8 + 0.4) / 2)

    def test_select_hand_raises_on_leaf_and_uses_turn_sign(self) -> None:
        """葉ノードでの例外と手番視点の Q 値符号を考慮した選択を確認する"""
        leaf = MCTSNode(prior=1.0, turn=1)
        with pytest.raises(RuntimeError, match="Doesn't have Child Nodes."):
            leaf.select_hand(c_puct=1.0)

        root = MCTSNode(prior=1.0, turn=1)
        root.expand({(0, 0): 0.5, (0, 1): 0.5}, child_turns={(0, 0): -1, (0, 1): 1})
        # (0, 0) は相手手番で q=-0.9 -> 親視点 +0.9
        root._children[(0, 0)].visit()
        root._children[(0, 0)].add_value(-0.9)
        # (0, 1) は同手番で q=+0.2 -> 親視点 +0.2
        root._children[(0, 1)].visit()
        root._children[(0, 1)].add_value(0.2)

        action, _ = root.select_hand(c_puct=0.0)
        assert action == (0, 0)


def _make_mcts(
    board_size: int = 4,
    policy_value: float = 1.0,
    value: float = 0.0,
    n_simulations: int = 4,
    dirichlet_eps: float = 0.0,
) -> PVMCTS:
    """テスト用評価器を注入した PVMCTS を生成する

    Parameters
    ----------
    board_size : int, optional
        盤面サイズ, by default 4
    policy_value : float, optional
        全マスの Policy 値, by default 1.0
    value : float, optional
        Value 値, by default 0.0
    n_simulations : int, optional
        シミュレーション回数, by default 4
    dirichlet_eps : float, optional
        ディリクレノイズ係数, by default 0.0

    Returns
    -------
    PVMCTS
        生成した探索器
    """
    evaluator = _ConstantEvaluator(
        board_size=board_size, policy_value=policy_value, value=value
    )
    return PVMCTS(
        cast(ReversiNet, evaluator),
        n_simulations=n_simulations,
        dirichlet_eps=dirichlet_eps,
    )


class TestPVMCTS:
    """PVMCTS の現仕様テスト"""

    def test_create_and_compute_child_turns(self) -> None:
        """Config 経由の初期化と _compute_child_turns を確認する"""
        model = ReversiNet(board_size=4)
        config = PVMCTS.Config(
            n_simulations=2, c_puct=1.414, dirichlet_alpha=0.3, dirichlet_eps=0.25
        )
        mcts = PVMCTS.create(model, config)

        state = GameState(4)
        legal = state.get_legal_points()
        turns = mcts._compute_child_turns(state, {a: 1.0 / len(legal) for a in legal})

        assert set(turns.keys()) == set(legal)
        assert all(t in (1, -1) for t in turns.values())

    def test_evaluate_game_state_normalization_and_uniform_fallback(self) -> None:
        """合法手正規化・全確率0の一様分布・合法手なし時の挙動を確認する"""
        zero_mcts = _make_mcts(
            board_size=4,
            policy_value=0.0,
            value=0.2,
            n_simulations=1,
            dirichlet_eps=0.0,
        )
        state = GameState(4)
        legal, probs, value = zero_mcts._evaluate_game_state(state)

        assert len(legal) == len(probs)
        assert value == pytest.approx(0.2)
        for p in probs.values():
            assert p == pytest.approx(1.0 / len(legal))

        terminal = _make_terminal_state_4x4()
        t_legal, t_probs, t_value = zero_mcts._evaluate_game_state(terminal)
        assert t_legal == []
        assert t_probs == {}
        assert t_value == 0.0

    @pytest.mark.parametrize("size", [4, 6, 8])
    def test_search_returns_legal_action_and_normalized_policy(self, size: int) -> None:
        """盤面サイズ別に search が合法手と合計1の方策を返すことを確認する

        Parameters
        ----------
        size : int
            盤面サイズ
        """
        np.random.seed(0)
        mcts = _make_mcts(
            board_size=size,
            policy_value=1.0,
            value=0.1,
            n_simulations=4,
            dirichlet_eps=0.25,
        )
        state = GameState(size)
        best_action, policy = mcts.search(state)

        assert best_action is not None
        assert best_action in state.get_canonical_legal_points()
        assert sum(policy.values()) == pytest.approx(1.0)

    def test_search_zero_simulations_returns_uniform_policy(self) -> None:
        """n_simulations=0 時に未訪問フォールバックの一様分布を返すことを確認する"""
        mcts = _make_mcts(
            board_size=4,
            policy_value=1.0,
            value=0.0,
            n_simulations=0,
            dirichlet_eps=0.0,
        )
        state = GameState(4)
        legal = state.get_canonical_legal_points()

        best_action, policy = mcts.search(state)

        assert best_action == legal[0]
        for p in policy.values():
            assert p == pytest.approx(1.0 / len(legal))

    def test_search_terminal_state_and_one_move_to_game_over(self) -> None:
        """終局局面では None/{} を返し、終局1手前でも探索が完了することを確認する"""
        mcts = _make_mcts(
            board_size=4,
            policy_value=1.0,
            value=0.0,
            n_simulations=2,
            dirichlet_eps=0.0,
        )

        terminal = _make_terminal_state_4x4()
        assert mcts.search(terminal) == (None, {})
        assert mcts.evaluate(terminal, temperature=0.0) == (None, {})
        assert mcts.select_hand(terminal) is None

        almost_done = _make_one_move_before_game_over_4x4()
        best_action, policy = mcts.search(almost_done)
        assert best_action in almost_done.get_canonical_legal_points()
        assert sum(policy.values()) == pytest.approx(1.0)

    def test_evaluate_temperature_zero_returns_one_hot(self) -> None:
        """現仕様で temperature=0 が One-Hot 分布を返すことを確認する"""
        np.random.seed(0)
        mcts = _make_mcts(
            board_size=4,
            policy_value=1.0,
            value=0.0,
            n_simulations=4,
            dirichlet_eps=0.0,
        )
        state = GameState(4)

        action, probs = mcts.evaluate(state, temperature=0.0)

        assert action is not None
        assert probs[action] == 1.0
        assert sum(probs.values()) == pytest.approx(1.0)
        assert all(p == 0.0 for a, p in probs.items() if a != action)

    def test_evaluate_positive_temperature_and_select_hand(self) -> None:
        """Temperature > 0 の確率サンプリングと select_hand を確認する"""
        np.random.seed(1)
        mcts = _make_mcts(
            board_size=4,
            policy_value=1.0,
            value=0.0,
            n_simulations=4,
            dirichlet_eps=0.0,
        )
        state = GameState(4)

        action, probs = mcts.evaluate(state, temperature=1.0)
        assert action is not None
        assert action in probs
        assert sum(probs.values()) == pytest.approx(1.0)

        selected = mcts.select_hand(state)
        assert selected in state.get_canonical_legal_points()
