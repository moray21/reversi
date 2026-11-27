"""モンテカルロ木探索のモジュール"""

import numpy as np
from pydantic import BaseModel, ConfigDict
from reversi_core import GameState

from ..agent import ActionEvaluator, AiAgent
from ..util import num_threads
from .nn import ReversiNet


class MCTSNode:
    """MCTSのノード"""

    def __init__(
        self, prior: float, turn: int = 1, parent: MCTSNode | None = None
    ) -> None:
        """
        初期化

        Parameters
        ----------
        prior : float
            事前確率
        turn : int, optional
            このノードにおける手番 (1: 黒, -1: 白), by default 1
        parent : MCTSNode, optional
            親ノード, by default None
        """
        self._prior = prior
        self._turn = turn
        self._parent = parent

        self._value_sum = 0.0
        self._n_visits = 0
        self._children: dict[tuple[int, int], MCTSNode] = {}

    @property
    def is_root(self) -> bool:
        """
        ルートノードかどうか

        Returns
        -------
        bool
            ルートノードかどうか
        """
        return self._parent is None

    @property
    def parent(self) -> MCTSNode | None:
        """
        親ノードの取得

        Returns
        -------
        MCTSNode | None
            親ノード
        """
        return self._parent

    @property
    def is_leaf(self) -> bool:
        """
        葉ノードかどうか

        Returns
        -------
        bool
            葉ノードかどうか
        """
        return len(self._children) == 0

    @property
    def prior(self) -> float:
        """
        事前確率の取得

        Returns
        -------
        float
            事前確率
        """
        return self._prior

    @property
    def turn(self) -> int:
        """
        手番の取得

        Returns
        -------
        int
            手番 (1: 黒, -1: 白)
        """
        return self._turn

    @property
    def q_value(self) -> float:
        """
        Q値の計算

        Returns
        -------
        float
            Q値
        """
        if self.n_visits == 0:
            return 0.0
        return self._value_sum / self.n_visits

    @property
    def n_visits(self) -> int:
        """
        訪問回数の取得

        Returns
        -------
        int
            訪問回数
        """
        return self._n_visits

    @property
    def children_n_visits(self) -> dict[tuple[int, int], int]:
        """
        子ノードの訪問回数の辞書を返す

        Returns
        -------
        dict[tuple[int, int], int]
            合法手がキーで、訪問回数が値の辞書
        """
        return {a: c.n_visits for a, c in self._children.items()}

    def expand(
        self,
        action_probs: dict[tuple[int, int], float],
        child_turns: dict[tuple[int, int], int] | None = None,
    ) -> None:
        """
        合法手とその事前確率を元に子ノードを作成して展開する

        Parameters
        ----------
        action_probs : dict[tuple[int, int], float]
            合法手をキー、事前確率を値とする辞書
        child_turns : dict[tuple[int, int], int] | None, optional
            各着手後の手番の辞書。未指定時は親ノードの反対手番を使用する
        """
        for action, p in action_probs.items():
            if action not in self._children:
                next_turn = (
                    child_turns[action] if child_turns is not None else -self._turn
                )
                self._children[action] = MCTSNode(prior=p, turn=next_turn, parent=self)

    def visit(self) -> None:
        """訪問数を1増やす"""
        self._n_visits += 1

    def add_value(self, value: float) -> None:
        """valueを足し合わせる"""
        self._value_sum += value

    def backpropagate(self, value: float) -> None:
        """
        評価値をルートに向かって逆伝播する

        Parameters
        ----------
        value: float
            葉ノードの手番から見た盤面の評価値

        Notes
        -----
        - パスによる連続手番を考慮し、各ノードの手番が葉ノードと同じなら加算、異なれば符号を反転して加算する
        """
        node: MCTSNode | None = self
        leaf_turn = self._turn
        while node is not None:
            node.visit()
            val = value if node.turn == leaf_turn else -value
            node.add_value(val)
            node = node.parent

    def select_hand(self, c_puct: float) -> tuple[tuple[int, int], MCTSNode]:
        """
        PUCTに基づき最もスコアの高い子ノードとその手を選択する

        Parameters
        ----------
        c_puct : float
            UCTの定数

        Returns
        -------
        tuple[tuple[int, int], MCTSNode]
            手、子ノードのタプル

        Raises
        ------
        RuntimeError
            葉ノードの場合
        """
        if self.is_leaf:
            raise RuntimeError("Doesn't have Child Nodes.")

        best_score = -np.inf
        best_action: tuple[int, int] | None = None
        best_child: MCTSNode | None = None

        total_visits_sqrt = np.sqrt(max(1, self._n_visits))
        for action, child in self._children.items():
            # 子ノードのQ値は子の手番視点であるため、親と手番が異なる場合は符号を反転する
            sign = 1.0 if child.turn == self._turn else -1.0
            q = sign * child.q_value
            u = child.prior * total_visits_sqrt / (1 + child.n_visits)
            score = q + c_puct * u

            if score > best_score:
                best_score = score
                best_action = action
                best_child = child

        assert best_action is not None
        assert best_child is not None

        return best_action, best_child


class PVMCTS(AiAgent, ActionEvaluator):
    """モンテカルロ木探索（Policy-Value Monte Carlo Tree Search）"""

    class Config(BaseModel):
        """
        設定値

        Attributes
        ----------
        n_simulations : int
            シミュレーションの回数
        c_puct : float
            UCTの定数
        dirichlet_alpha : float
            ルートに追加するノイズを生成する際のディレクトリ分布のアルファ
        dirichlet_eps : float
            ルートにノイズを追加する際の圧縮率
        """

        n_simulations: int
        c_puct: float
        dirichlet_alpha: float
        dirichlet_eps: float

        model_config = ConfigDict(frozen=True, extra="forbid")

    @classmethod
    def create(cls, evaluator: ReversiNet, config: Config) -> PVMCTS:
        """
        評価値と設定を受け取りインスタンスを作成して返す

        Parameters
        ----------
        evaluator : ReversiNet
            PolicyとValueの評価器
        config : Config
            設定値

        Returns
        -------
        PVMCTS
        """
        return cls(evaluator, **config.model_dump())

    def __init__(
        self,
        evaluator: ReversiNet,
        n_simulations: int = 100,
        c_puct: float = 1.414,
        dirichlet_alpha: float = 0.3,
        dirichlet_eps: float = 0.25,
    ) -> None:
        """
        初期化

        Parameters
        ----------
        evaluator : ReversiNet
            PolicyとValueの評価器
        n_simulations : int, optional
            シミュレーションの回数, by default 100
        c_puct : float, optional
            UCTの定数, by default 1.414
        dirichlet_alpha : float
            ルートに追加するノイズを生成する際のディレクトリ分布のアルファ, default 0.3
        dirichlet_eps : float
            ルートにノイズを追加する際の圧縮率, default 0.25
        """
        self._evaluator = evaluator
        self._board_size = evaluator.board_size
        self._n_simulations = n_simulations
        self._c_puct = c_puct
        self._dirichlet_alpha = dirichlet_alpha
        self._dirichlet_eps = dirichlet_eps

    @staticmethod
    def _compute_child_turns(
        game_state: GameState, action_probs: dict[tuple[int, int], float]
    ) -> dict[tuple[int, int], int]:
        """
        各合法手を打った後の手番を計算する

        Parameters
        ----------
        game_state : GameState
            現在のゲーム状態
        action_probs : dict[tuple[int, int], float]
            合法手と事前確率の辞書

        Returns
        -------
        dict[tuple[int, int], int]
            各合法手を打った後の手番 (1: 黒, -1: 白)
        """
        child_turns: dict[tuple[int, int], int] = {}
        for r, c in action_probs.keys():
            next_state = game_state.copy()
            next_state.put_disc(r, c)
            child_turns[(r, c)] = next_state.get_turn()
        return child_turns

    @num_threads(1)
    def search(
        self, game_state: GameState
    ) -> tuple[tuple[int, int] | None, dict[tuple[int, int], float]]:
        """
        モンテカルロ木探索を実行して、最善手と探索方策を返す

        Parameters
        ----------
        game_state : GameState
            ゲームの状態

        Returns
        -------
        tuple[
            tuple[int, int] | None,
            dict[tuple[int, int], float],
        ]
            action: 最も訪問回数が多かった手（Noneの場合はパス）
            policy: 各手の訪問回数に基づいた確率分布
        """
        # 事前確率の初期化
        actions, action_probs, value = self._evaluate_game_state(game_state)
        if len(action_probs) == 0:
            return None, {}

        # 自己対局探索時に適切な探求を促すためディレクレノイズを追加
        if self._dirichlet_eps > 0 and len(action_probs) > 0:
            noise = np.random.dirichlet([self._dirichlet_alpha] * len(action_probs))
            for i, action in enumerate(action_probs.keys()):
                action_probs[action] = (1 - self._dirichlet_eps) * action_probs[
                    action
                ] + self._dirichlet_eps * float(noise[i])

        # ルートノードの初期化
        root = MCTSNode(prior=1.0, turn=game_state.get_turn())
        root.expand(action_probs, self._compute_child_turns(game_state, action_probs))
        root.visit()
        root.add_value(value)

        # MCTS シミュレーションループ
        for _ in range(self._n_simulations):
            sim_state = game_state.copy()

            node = root
            while not node.is_leaf:
                # 行動を選択
                action, node = node.select_hand(self._c_puct)
                sim_state.put_disc(action[0], action[1])

            # 終局判定
            if sim_state.is_game_over():
                # ゲーム終了時の石の数
                delta_stone = sim_state.n_black() - sim_state.n_white()
                delta_stone = np.tanh(2 * delta_stone / (self._board_size**2))
                winner = sim_state.get_winner()
                assert winner is not None
                leaf_value = float(delta_stone * winner)

            # 終局でないなら再度手を進める
            else:
                _, child_action_probs, leaf_value = self._evaluate_game_state(sim_state)
                if len(child_action_probs) != 0:
                    node.expand(
                        child_action_probs,
                        self._compute_child_turns(sim_state, child_action_probs),
                    )

            # --- Backpropagation ---
            node.backpropagate(leaf_value)

        # 訪問回数に基づいた確率分布（行動選択用）を計算
        action_visits = root.children_n_visits
        total_visits = sum(action_visits.values())

        # 万が一未訪問なら均等
        if total_visits == 0:
            uniform = 1.0 / len(actions)
            return actions[0], {a: uniform for a in actions}

        policy = {a: v / total_visits for a, v in action_visits.items()}
        best_action: tuple[int, int] = max(action_visits, key=action_visits.__getitem__)

        return best_action, policy

    def _evaluate_game_state(
        self, game_state: GameState
    ) -> tuple[list[tuple[int, int]], dict[tuple[int, int], float], float]:
        """
        合法手やそれらの事前確率, 評価値を計算する

        Parameters
        ----------
        game_state : GameState
            ゲームの状態

        Returns
        -------
        list[tuple[int, int]]
            合法手のリスト
        dict[tuple[int, int], float]
            各手の事前確率
        float
            盤面の評価値
        """
        # 合法手がない場合は探索しない
        legal_points = game_state.get_canonical_legal_points()
        if len(legal_points) == 0:
            return [], {}, 0.0

        board = game_state.get_board_data()
        turn = game_state.get_turn()
        policy, value = self._evaluator.evaluate(board, turn)

        # 合法手の事前確率をセット
        action_probs: dict[tuple[int, int], float] = {}
        sum_p = 0.0
        for r, c in legal_points:
            p = float(policy[r, c])
            action_probs[(r, c)] = p
            sum_p += p

        # 合法手だけで正規化
        if sum_p > 0:
            action_probs = {a: v / sum_p for a, v in action_probs.items()}

        # 全ての事前確率が0の場合、一様分布
        else:
            uniform = 1.0 / len(legal_points)
            action_probs = {a: uniform for a in legal_points}

        return legal_points, action_probs, value

    def select_hand(self, state: GameState) -> tuple[int, int] | None:
        """
        指し手を取得する

        Parameters
        ----------
        state : GameState
            ゲームの状態

        Returns
        -------
        tuple[int, int] | None
            指し手。Noneの場合はパス。
        """
        return self.evaluate(state, temperature=0.0)[0]

    def evaluate(
        self, state: GameState, temperature: float = 1.0
    ) -> tuple[tuple[int, int] | None, dict[tuple[int, int], float]]:
        """
        次の手を評価する

        Parameters
        ----------
        state : GameState
            ゲームの状態
        temperature : float
            温度パラメータ, default 1.0

        Returns
        -------
        tuple[tuple[int, int], dict[tuple[int, int], float]]
            最善手と思われる手と全合法手の評価値の辞書 (合計は1)

        Notes
        -----
        - temperature == 0: 訪問回数が最も多い手を決定論的に選択 (評価・対局時)
        - temperature > 0: 確率的に手をサンプリング (強化学習の探索用)
        """
        best_action, policy = self.search(state)
        if best_action is None:
            return None, {}

        if temperature <= 0:
            action_probs = {action: 0.0 for action in policy}
            action_probs[best_action] = 1.0

            return best_action, action_probs

        # 温度パラメータを掛け合わせて再計算
        else:
            actions = list(policy.keys())
            probs = np.array([policy[a] for a in actions], dtype=np.float64)
            positive_mask = probs > 0.0

            if not np.any(positive_mask):
                probs = np.full(len(actions), 1.0 / len(actions), dtype=np.float64)
            else:
                scaled_probs = np.zeros_like(probs)
                logits = np.log(probs[positive_mask]) / temperature
                exp_logits = np.exp(logits - np.max(logits))
                scaled_probs[positive_mask] = exp_logits / np.sum(exp_logits)
                probs = scaled_probs

            sampled_idx = int(np.random.choice(len(actions), p=probs))
            sampled_action = actions[sampled_idx]

            prob_dict = {actions[i]: float(probs[i]) for i in range(len(actions))}

            return sampled_action, prob_dict
