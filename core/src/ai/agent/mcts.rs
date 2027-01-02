//! モンテカルロ木探索を用いたエージェントを管理するモジュール
//!
//! # Types
//!
//! * `MctsSearchResult` - MCTS探索の結果型
//!
//! # Traits
//!
//! * `PolicyValueEstimator` - Policy-Valueの推定器のトレイト
//!
//! # Structs
//!
//! * `OnnxEstimator` - onnxからburnに変換したモデルを扱う推定器
//! * `MctsConfig` - モンテカルロ木探索の設定
//! * `MctsAgent` - モンテカルロ木探索を行うAIエージェント

use super::AiAgent;
use super::models;
use crate::board::{BoardSize, Disc, Point};
use crate::state::{GameSnapshot, GameState};
use burn::tensor::{Device, Tensor, TensorData};
use ndarray::Array2;
use rand::prelude::*;
use rand::rngs::StdRng;
use std::collections::HashMap;
use std::error::Error;
use std::f64::consts::PI;

/// MCTS探索の結果型（選択された手と方策分布のペア）
pub type MctsSearchResult = (Option<Point>, HashMap<Point, f32>);

/// 推定器による合法手評価結果の型（合法手ごとの確率リストと盤面評価値）
type EvaluatedMoves = (Vec<(Point, f32)>, f32);

/// Policy-Valueの推定器のトレイト
pub trait PolicyValueEstimator {
    /// 現在のゲーム状態から方策と盤面の評価値を推定する
    ///
    /// # Arguments
    /// * `state` - 現在のゲーム状態
    ///
    /// # Returns
    /// * `Result<(Array2<f32>, f32), Box<dyn std::error::Error>>` - 方策と盤面の評価値
    fn estimate(&mut self, state: &GameState) -> Result<(Array2<f32>, f32), Box<dyn Error>>;
}

// ------------------------------ ONNX ------------------------------

/// onnxからburnに変換したモデルを扱う推定器
pub struct OnnxEstimator {
    model: &'static dyn models::OnnxModel,
    device: Device,
}

impl OnnxEstimator {
    /// 盤面のサイズからインスタンスを作成する
    ///
    /// 内部のONNXモデルは盤面サイズごとにキャッシュされ、再利用される。
    ///
    /// # Arguments
    ///
    /// * `size` - 盤面のサイズ
    ///
    /// # Returns
    ///
    /// * `Self` - インスタンス
    ///
    /// # Examples
    ///
    /// ```rust
    /// use reversi::BoardSize;
    /// use reversi::ai::agent::mcts::OnnxEstimator;
    ///
    /// // 4×4
    /// let _estimator4 = OnnxEstimator::from_size(BoardSize::Size4);
    ///
    /// // 6×6
    /// let _estimator6 = OnnxEstimator::from_size(BoardSize::Size6);
    ///
    /// // 8×8
    /// let _estimator8 = OnnxEstimator::from_size(BoardSize::Size8);
    /// ```
    pub fn from_size(size: BoardSize) -> Self {
        Self {
            model: models::cached_model(size),
            device: Device::flex(),
        }
    }
}

impl PolicyValueEstimator for OnnxEstimator {
    /// 現在のゲーム状態から方策と盤面の評価値を推定する
    ///
    /// # Arguments
    ///
    /// * `state` - 現在のゲーム状態
    ///
    /// # Returns
    ///
    /// * `Result<(Array2<f32>, f32), Box<dyn std::error::Error>>` - 方策と盤面の評価値
    fn estimate(&mut self, state: &GameState) -> Result<(Array2<f32>, f32), Box<dyn Error>> {
        let disc = state.turn;
        let board = state.board.to_tensor(disc);
        let size = state.board.size as usize;

        let (channels, rows, cols) = board.dim();
        let data_f32: Vec<f32> = board.iter().map(|&v| v as f32).collect();

        let tensor_data = TensorData::new(data_f32, [channels, rows, cols]);
        let input = Tensor::<3>::from_data(tensor_data, &self.device).unsqueeze_dim(0);

        // 推定
        let (policy_tensor, value_tensor) = self.model.forward_wrapper(input);

        // 変換
        let value = value_tensor.into_data().try_to_vec::<f32>()?[0];
        let policy_data = policy_tensor.into_data().try_to_vec::<f32>()?;
        let policy = Array2::from_shape_vec((size, size), policy_data)?;

        Ok((policy, value))
    }
}

// ------------------------------ MCTS Config ------------------------------

/// モンテカルロ木探索（MCTS）の設定
///
/// # Attributes
///
/// * `n_simulations` - 1手あたりのシミュレーション回数
/// * `c_puct` - PUCTの探索定数
/// * `dirichlet_alpha` - ルートノードに追加するディリクレノイズのアルファ値
/// * `dirichlet_eps` - ルートノードに追加するディリクレノイズの混合率（`0.0`で無効）
/// * `temperature` - 行動選択時の温度パラメータ（`0.0`で決定論的選択）
/// * `seed` - 乱数生成器のシード（`None`の場合はランダムに初期化）
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct MctsConfig {
    pub n_simulations: usize,
    pub c_puct: f32,
    pub dirichlet_alpha: f32,
    pub dirichlet_eps: f32,
    pub temperature: f32,
    pub seed: Option<u64>,
}

impl Default for MctsConfig {
    /// 対局用のデフォルト設定を返す（ノイズなし・決定論的選択）
    ///
    /// # Examples
    ///
    /// ```rust
    /// use reversi::ai::MctsConfig;
    ///
    /// let config = MctsConfig::default();
    /// assert_eq!(config.n_simulations, 100);
    /// assert_eq!(config.dirichlet_eps, 0.0);
    /// assert_eq!(config.temperature, 0.0);
    /// ```
    fn default() -> Self {
        Self {
            n_simulations: 100,
            c_puct: std::f32::consts::SQRT_2,
            dirichlet_alpha: 0.3,
            dirichlet_eps: 0.0,
            temperature: 0.0,
            seed: None,
        }
    }
}

impl MctsConfig {
    /// シミュレーション回数を設定する
    ///
    /// # Arguments
    ///
    /// * `n_simulations` - シミュレーション回数
    pub fn with_n_simulations(mut self, n_simulations: usize) -> Self {
        self.n_simulations = n_simulations;
        self
    }

    /// PUCTの探索定数を設定する
    ///
    /// # Arguments
    ///
    /// * `c_puct` - PUCT定数
    pub fn with_c_puct(mut self, c_puct: f32) -> Self {
        self.c_puct = c_puct;
        self
    }

    /// ディリクレノイズのパラメータを設定する
    ///
    /// # Arguments
    ///
    /// * `alpha` - ディリクレ分布のアルファ値
    /// * `eps` - ノイズの混合率
    pub fn with_dirichlet(mut self, alpha: f32, eps: f32) -> Self {
        self.dirichlet_alpha = alpha;
        self.dirichlet_eps = eps;
        self
    }

    /// 行動選択時の温度パラメータを設定する
    ///
    /// # Arguments
    ///
    /// * `temperature` - 温度パラメータ（`0.0`以下で決定論的選択）
    pub fn with_temperature(mut self, temperature: f32) -> Self {
        self.temperature = temperature;
        self
    }

    /// 乱数生成器のシードを設定する
    ///
    /// # Arguments
    ///
    /// * `seed` - 乱数シード
    pub fn with_seed(mut self, seed: u64) -> Self {
        self.seed = Some(seed);
        self
    }
}

// ------------------------------ MCTS Node ------------------------------

/// MCTSの探索木ノード
///
/// # Attributes
///
/// * `prior` - 事前確率
/// * `turn` - このノードにおける手番
/// * `value_sum` - このノードの手番視点での累積評価値
/// * `n_visits` - 訪問回数
/// * `children` - 合法手と子ノードの組のリスト
struct MctsNode {
    prior: f32,
    turn: Disc,
    value_sum: f32,
    n_visits: u32,
    children: Vec<(Point, MctsNode)>,
}

impl MctsNode {
    /// 新しいノードを作成する
    ///
    /// # Arguments
    ///
    /// * `prior` - ノードの事前確率
    /// * `turn` - 手番
    ///
    /// # Returns
    ///
    /// * `MctsNode`
    fn new(prior: f32, turn: Disc) -> Self {
        Self {
            prior,
            turn,
            value_sum: 0.0,
            n_visits: 0,
            children: Vec::new(),
        }
    }

    /// 葉ノードかどうかを判定する
    fn is_leaf(&self) -> bool {
        self.children.is_empty()
    }

    /// このノードの手番視点のQ値を計算する
    fn q_value(&self) -> f32 {
        if self.n_visits == 0 {
            0.0
        } else {
            self.value_sum / (self.n_visits as f32)
        }
    }

    /// 合法手とその事前確率を元に子ノードを展開する
    fn expand(&mut self, action_probs: &[(Point, f32)], state: &GameState) {
        if !self.children.is_empty() {
            return;
        }
        self.children.reserve(action_probs.len());
        for &(point, prior) in action_probs {
            let mut next_state = state.clone();
            if next_state.put_disc(point).is_ok() {
                self.children
                    .push((point, MctsNode::new(prior, next_state.turn)));
            }
        }
    }

    /// PUCTスコアが最大となる子ノードのインデックスを選択する
    fn select_child_index(&self, c_puct: f32) -> usize {
        debug_assert!(!self.children.is_empty());

        let total_visits_sqrt = (self.n_visits.max(1) as f32).sqrt();
        let mut best_score = f32::NEG_INFINITY;
        let mut best_idx = 0;

        for (idx, (_, child)) in self.children.iter().enumerate() {
            // 子ノードのQ値は子の手番視点であるため、手番が切り替わった場合は符号を反転する
            let sign = if child.turn == self.turn { 1.0 } else { -1.0 };
            let q = sign * child.q_value();
            let u = child.prior * total_visits_sqrt / (1.0 + child.n_visits as f32);
            let score = q + c_puct * u;

            if score > best_score {
                best_score = score;
                best_idx = idx;
            }
        }

        best_idx
    }

    /// 1回分のシミュレーション（選択・展開・評価・逆伝播）を再帰的に実行する
    fn simulate<E: PolicyValueEstimator>(
        &mut self,
        state: &mut GameState,
        estimator: &mut E,
        c_puct: f32,
    ) -> Result<(f32, Disc), Box<dyn Error>> {
        let (leaf_value, leaf_turn) = if self.is_leaf() {
            if state.is_game_over() {
                (terminal_value(state), state.turn)
            } else {
                let (child_action_probs, value) = evaluate_legal_moves(estimator, state)?;
                if !child_action_probs.is_empty() {
                    self.expand(&child_action_probs, state);
                }
                (value, state.turn)
            }
        } else {
            let idx = self.select_child_index(c_puct);
            let point = self.children[idx].0;
            state.put_disc(point).map_err(std::io::Error::other)?;
            self.children[idx].1.simulate(state, estimator, c_puct)?
        };

        self.n_visits += 1;
        let sign = if self.turn == leaf_turn { 1.0 } else { -1.0 };
        self.value_sum += sign * leaf_value;

        Ok((leaf_value, leaf_turn))
    }
}

// ------------------------------ MCTS Agent ------------------------------

/// モンテカルロ木探索（Policy-Value MCTS）を用いて手を選択するAIエージェント
///
/// # Attributes
///
/// * `estimator` - 方策と評価値を推定する推定器
/// * `config` - MCTSの探索設定
/// * `rng` - 乱数生成器
pub struct MctsAgent<E: PolicyValueEstimator> {
    estimator: E,
    config: MctsConfig,
    rng: StdRng,
}

impl<E: PolicyValueEstimator> MctsAgent<E> {
    /// MctsAgent を作成する
    ///
    /// # Arguments
    ///
    /// * `estimator` - Policy-Value推定器
    /// * `config` - 探索設定
    ///
    /// # Returns
    ///
    /// * `Self` - MctsAgent のインスタンス
    ///
    /// # Examples
    ///
    /// ```rust
    /// use ndarray::Array2;
    /// use reversi::ai::{MctsAgent, MctsConfig, PolicyValueEstimator};
    /// use reversi::GameState;
    ///
    /// struct UniformEstimator;
    /// impl PolicyValueEstimator for UniformEstimator {
    ///     fn estimate(
    ///         &mut self,
    ///         state: &GameState,
    ///     ) -> Result<(Array2<f32>, f32), Box<dyn std::error::Error>> {
    ///         let n = state.board.size as usize;
    ///         Ok((Array2::from_elem((n, n), 1.0), 0.0))
    ///     }
    /// }
    ///
    /// let config = MctsConfig::default().with_n_simulations(10).with_seed(0);
    /// let _ai = MctsAgent::new(UniformEstimator, config);
    /// ```
    pub fn new(estimator: E, config: MctsConfig) -> Self {
        let rng = match config.seed {
            Some(seed) => StdRng::seed_from_u64(seed),
            None => rand::make_rng(),
        };
        Self {
            estimator,
            config,
            rng,
        }
    }

    /// デフォルト設定で MctsAgent を作成する
    ///
    /// # Arguments
    ///
    /// * `estimator` - Policy-Value推定器
    ///
    /// # Returns
    ///
    /// * `Self` - MctsAgent のインスタンス
    pub fn with_default_config(estimator: E) -> Self {
        Self::new(estimator, MctsConfig::default())
    }

    /// 推定器への不変参照を取得する
    pub fn estimator(&self) -> &E {
        &self.estimator
    }

    /// 推定器への可変参照を取得する
    pub fn estimator_mut(&mut self) -> &mut E {
        &mut self.estimator
    }

    /// 探索設定への参照を取得する
    pub fn config(&self) -> &MctsConfig {
        &self.config
    }

    /// モンテカルロ木探索を実行し、最善手と訪問回数に基づく方策分布を返す
    ///
    /// # Arguments
    ///
    /// * `state` - 現在のゲーム状態
    ///
    /// # Returns
    ///
    /// * `Result<(Option<Point>, HashMap<Point, f32>), Box<dyn std::error::Error>>`
    ///   最善手（合法手がない場合は `None`）と各合法手の訪問回数確率分布
    ///
    /// # Examples
    ///
    /// ```rust
    /// use ndarray::Array2;
    /// use reversi::ai::{MctsAgent, MctsConfig, PolicyValueEstimator};
    /// use reversi::{BoardSize, GameState};
    ///
    /// struct UniformEstimator;
    /// impl PolicyValueEstimator for UniformEstimator {
    ///     fn estimate(
    ///         &mut self,
    ///         state: &GameState,
    ///     ) -> Result<(Array2<f32>, f32), Box<dyn std::error::Error>> {
    ///         let n = state.board.size as usize;
    ///         Ok((Array2::from_elem((n, n), 1.0), 0.0))
    ///     }
    /// }
    ///
    /// let state = GameState::new(BoardSize::Size4);
    /// let config = MctsConfig::default().with_n_simulations(8).with_seed(0);
    /// let mut ai = MctsAgent::new(UniformEstimator, config);
    /// let (best, policy) = ai.search(&state).unwrap();
    /// assert!(best.is_some());
    /// assert_eq!(policy.len(), 4);
    /// ```
    pub fn search(&mut self, state: &GameState) -> Result<MctsSearchResult, Box<dyn Error>> {
        if state.is_game_over() {
            return Ok((None, HashMap::new()));
        }

        // ルートの事前確率と評価値を計算
        let (mut action_probs, root_value) = evaluate_legal_moves(&mut self.estimator, state)?;
        if action_probs.is_empty() {
            return Ok((None, HashMap::new()));
        }

        // シミュレーションなしならNNの結果をそのまま利用
        if self.config.n_simulations == 0 {
            let policy: HashMap<Point, f32> = action_probs.iter().map(|&(p, v)| (p, v)).collect();
            let best_action = policy
                .iter()
                .max_by(|(_, a), (_, b)| a.total_cmp(b))
                .map(|(k, _)| *k);
            return Ok((best_action, policy));
        }

        // ディリクレノイズの追加（自己対局・探索用）
        if self.config.dirichlet_eps > 0.0 && self.config.dirichlet_alpha > 0.0 {
            let noise = sample_dirichlet(
                &mut self.rng,
                self.config.dirichlet_alpha,
                action_probs.len(),
            );
            let eps = self.config.dirichlet_eps;
            for ((_, prob), n) in action_probs.iter_mut().zip(noise) {
                *prob = (1.0 - eps) * (*prob) + eps * n;
            }
        }

        // 履歴を持たない軽量なベース状態を作成し、シミュレーションごとのコピーコストを抑制する
        let sim_base = GameState::from(&GameSnapshot {
            board: state.board.clone(),
            turn: state.turn,
            consecutive_passes: state.consecutive_passes,
        });

        // ルートノードの初期化
        let mut root = MctsNode::new(1.0, sim_base.turn);
        root.expand(&action_probs, &sim_base);
        root.n_visits = 1;
        root.value_sum = root_value;

        // シミュレーションループ
        for _ in 0..self.config.n_simulations {
            let mut sim_state = sim_base.clone();
            root.simulate(&mut sim_state, &mut self.estimator, self.config.c_puct)?;
        }

        // 子ノードの訪問回数から方策分布と最善手を算出
        let total_visits: u32 = root.children.iter().map(|(_, c)| c.n_visits).sum();
        if total_visits == 0 {
            let uniform = 1.0 / (action_probs.len() as f32);
            let policy: HashMap<Point, f32> =
                action_probs.iter().map(|&(p, _)| (p, uniform)).collect();
            return Ok((Some(action_probs[0].0), policy));
        }

        let total_visits_f32 = total_visits as f32;
        let mut policy = HashMap::with_capacity(root.children.len());
        let mut best_action = root.children[0].0;
        let mut best_visits = 0;

        for &(point, ref child) in &root.children {
            policy.insert(point, (child.n_visits as f32) / total_visits_f32);
            if child.n_visits > best_visits {
                best_visits = child.n_visits;
                best_action = point;
            }
        }

        Ok((Some(best_action), policy))
    }

    /// 温度パラメータを適用して指し手と選択確率分布を取得する
    ///
    /// # Arguments
    ///
    /// * `state` - 現在のゲーム状態
    /// * `temperature` - 温度パラメータ（`0.0`以下で決定論的選択、`> 0.0`で確率的サンプリング）
    ///
    /// # Returns
    ///
    /// * `Result<(Option<Point>, HashMap<Point, f32>), Box<dyn std::error::Error>>`
    ///   選択された手（合法手がない場合は `None`）と温度適用後の確率分布
    pub fn get_hand_probs(
        &mut self,
        state: &GameState,
        temperature: f32,
    ) -> Result<MctsSearchResult, Box<dyn Error>> {
        let (best_action, policy) = self.search(state)?;
        let Some(best) = best_action else {
            return Ok((None, HashMap::new()));
        };

        if temperature <= 0.0 {
            let mut action_probs = HashMap::with_capacity(policy.len());
            for &point in policy.keys() {
                action_probs.insert(point, if point == best { 1.0 } else { 0.0 });
            }
            return Ok((Some(best), action_probs));
        }

        let mut actions = Vec::with_capacity(policy.len());
        let mut probs = Vec::with_capacity(policy.len());
        for (&point, &prob) in &policy {
            actions.push(point);
            probs.push(prob);
        }

        let scaled_probs = apply_temperature(&probs, temperature);
        let sampled_idx = sample_categorical(&mut self.rng, &scaled_probs);
        let sampled_action = actions[sampled_idx];

        let prob_dict: HashMap<Point, f32> = actions.into_iter().zip(scaled_probs).collect();

        Ok((Some(sampled_action), prob_dict))
    }
}

impl MctsAgent<OnnxEstimator> {
    /// 組み込み済みONNXモデルを利用して MctsAgent を作成する
    ///
    /// # Arguments
    ///
    /// * `size` - 盤面のサイズ
    /// * `config` - MCTSの探索設定
    ///
    /// # Returns
    ///
    /// * `Self` - MctsAgent のインスタンス
    ///
    /// # Examples
    ///
    /// ```rust
    /// use reversi::{BoardSize, GameState};
    /// use reversi::ai::{AiAgent, MctsAgent, MctsConfig};
    ///
    /// let state = GameState::new(BoardSize::Size4);
    /// let config = MctsConfig::default().with_n_simulations(5).with_seed(0);
    /// let mut ai = MctsAgent::from_onnx(BoardSize::Size4, config);
    /// assert!(ai.select_hand(&state).is_some());
    /// ```
    pub fn from_onnx(size: BoardSize, config: MctsConfig) -> Self {
        Self::new(OnnxEstimator::from_size(size), config)
    }
}

impl<E: PolicyValueEstimator> AiAgent for MctsAgent<E> {
    /// モンテカルロ木探索を用いて最良の手を選択する
    ///
    /// # Arguments
    ///
    /// * `state` - 現在のゲーム状態
    ///
    /// # Returns
    ///
    /// * `Option<Point>` - 選択した手。パスなどで打つ手がない場合は `None`
    ///
    /// # Examples
    ///
    /// ```rust
    /// use ndarray::Array2;
    /// use reversi::ai::{AiAgent, MctsAgent, MctsConfig, PolicyValueEstimator};
    /// use reversi::{BoardSize, GameState};
    ///
    /// struct UniformEstimator;
    /// impl PolicyValueEstimator for UniformEstimator {
    ///     fn estimate(
    ///         &mut self,
    ///         state: &GameState,
    ///     ) -> Result<(Array2<f32>, f32), Box<dyn std::error::Error>> {
    ///         let n = state.board.size as usize;
    ///         Ok((Array2::from_elem((n, n), 1.0), 0.0))
    ///     }
    /// }
    ///
    /// let state = GameState::new(BoardSize::Size8);
    /// let config = MctsConfig::default().with_n_simulations(8).with_seed(0);
    /// let mut ai = MctsAgent::new(UniformEstimator, config);
    /// assert!(ai.select_hand(&state).is_some());
    /// ```
    fn select_hand(&mut self, state: &GameState) -> Option<Point> {
        self.get_hand_probs(state, self.config.temperature)
            .expect("MCTS estimation failed")
            .0
    }
}

// ------------------------------ Helpers ------------------------------

/// 終局盤面における現在手番視点の評価値を返す
fn terminal_value(state: &GameState) -> f32 {
    let delta_stone = state.board.n_black() as i32 - state.board.n_white() as i32;
    let square_size = (state.board.size as i32).pow(2);
    let turn_sign = state.turn as i8 as f32;
    let value = 2.0 * delta_stone as f32 / square_size as f32;
    value.tanh() * turn_sign
}

/// 推定器を使って合法手の正規化された事前確率と盤面評価値を計算する
fn evaluate_legal_moves<E: PolicyValueEstimator>(
    estimator: &mut E,
    state: &GameState,
) -> Result<EvaluatedMoves, Box<dyn Error>> {
    let legal_points = state.get_legal_points();
    if legal_points.is_empty() {
        return Ok((Vec::new(), 0.0));
    }

    let (policy, value) = estimator.estimate(state)?;

    let mut action_probs = Vec::with_capacity(legal_points.len());
    let mut sum_p = 0.0f32;
    for &point in &legal_points {
        let p = policy[[point.row, point.col]].max(0.0);
        action_probs.push((point, p));
        sum_p += p;
    }

    if sum_p > 0.0 {
        for (_, p) in &mut action_probs {
            *p /= sum_p;
        }
    } else {
        let uniform = 1.0 / (legal_points.len() as f32);
        for (_, p) in &mut action_probs {
            *p = uniform;
        }
    }

    Ok((action_probs, value))
}

/// 温度パラメータを訪問回数確率分布に適用して再正規化する（未訪問の手は0.0を維持）
fn apply_temperature(probs: &[f32], temperature: f32) -> Vec<f32> {
    let mut scaled_logits = vec![f64::NEG_INFINITY; probs.len()];
    let mut max_logit = f64::NEG_INFINITY;

    for (idx, &p) in probs.iter().enumerate() {
        if p > 0.0 {
            let logit = (p as f64).ln() / (temperature as f64);
            scaled_logits[idx] = logit;
            if logit > max_logit {
                max_logit = logit;
            }
        }
    }

    if max_logit == f64::NEG_INFINITY {
        let uniform = 1.0 / (probs.len() as f32);
        return vec![uniform; probs.len()];
    }

    let mut result = vec![0.0f32; probs.len()];
    let mut sum = 0.0f64;
    for (idx, &logit) in scaled_logits.iter().enumerate() {
        if logit > f64::NEG_INFINITY {
            let exp_val = (logit - max_logit).exp();
            result[idx] = exp_val as f32;
            sum += exp_val;
        }
    }

    let sum_f32 = sum as f32;
    for p in &mut result {
        *p /= sum_f32;
    }
    result
}

/// 確率分布からカテゴリカル分布のインデックスを1つサンプリングする
fn sample_categorical(rng: &mut StdRng, probs: &[f32]) -> usize {
    let total: f32 = probs.iter().sum();
    let mut threshold = rng.random::<f32>() * total;
    for (idx, &p) in probs.iter().enumerate() {
        threshold -= p;
        if threshold <= 0.0 {
            return idx;
        }
    }
    probs.len() - 1
}

/// 対称ディリクレ分布 Dirichlet(alpha, ..., alpha) からサンプリングする
fn sample_dirichlet(rng: &mut StdRng, alpha: f32, len: usize) -> Vec<f32> {
    if len == 0 {
        return Vec::new();
    }

    let alpha_f64 = alpha as f64;
    let mut samples = Vec::with_capacity(len);
    let mut sum = 0.0f64;

    for _ in 0..len {
        let g = sample_gamma(rng, alpha_f64);
        samples.push(g);
        sum += g;
    }

    if sum <= 0.0 {
        return vec![1.0 / (len as f32); len];
    }

    samples.into_iter().map(|g| (g / sum) as f32).collect()
}

/// ガンマ分布 Gamma(alpha, 1.0) からサンプリングする（Marsaglia-Tsang法）
fn sample_gamma(rng: &mut StdRng, alpha: f64) -> f64 {
    if alpha < 1.0 {
        let u = sample_open_unit(rng);
        return sample_gamma(rng, alpha + 1.0) * u.powf(1.0 / alpha);
    }

    let d = alpha - 1.0 / 3.0;
    let c = 1.0 / (9.0 * d).sqrt();

    loop {
        let z = sample_standard_normal(rng);
        let v = 1.0 + c * z;
        if v <= 0.0 {
            continue;
        }
        let v3 = v * v * v;
        let u = sample_open_unit(rng);
        if u < 1.0 - 0.0331 * (z * z) * (z * z) {
            return d * v3;
        }
        if u.ln() < 0.5 * z * z + d * (1.0 - v3 + v3.ln()) {
            return d * v3;
        }
    }
}

/// 開区間 (0, 1) の一様乱数を生成する
fn sample_open_unit(rng: &mut StdRng) -> f64 {
    (1.0 - rng.random::<f64>()).max(f64::MIN_POSITIVE)
}

/// Box-Muller法により標準正規分布 N(0, 1) からサンプリングする
fn sample_standard_normal(rng: &mut StdRng) -> f64 {
    let u1 = sample_open_unit(rng);
    let u2 = rng.random::<f64>();
    (-2.0 * u1.ln()).sqrt() * (2.0 * PI * u2).cos()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::board::Board;

    /// OnnxEstimatorのテスト
    mod onnx_estimator {
        use super::*;

        /// エラーなくインスタンスが生成できること
        #[test]
        fn test_from_size() {
            let _estimator = OnnxEstimator::from_size(BoardSize::Size4);
            let _estimator = OnnxEstimator::from_size(BoardSize::Size6);
            let _estimator = OnnxEstimator::from_size(BoardSize::Size8);
        }

        /// 同一盤面サイズではキャッシュ済みのモデル参照を再利用し、別サイズとは異なる参照を返すこと
        #[test]
        fn test_from_size_reuses_cached_model() {
            let e4_first = OnnxEstimator::from_size(BoardSize::Size4);
            let e4_second = OnnxEstimator::from_size(BoardSize::Size4);
            assert!(std::ptr::addr_eq(e4_first.model, e4_second.model));

            let e6_first = OnnxEstimator::from_size(BoardSize::Size6);
            let e6_second = OnnxEstimator::from_size(BoardSize::Size6);
            assert!(std::ptr::addr_eq(e6_first.model, e6_second.model));

            let e8_first = OnnxEstimator::from_size(BoardSize::Size8);
            let e8_second = OnnxEstimator::from_size(BoardSize::Size8);
            assert!(std::ptr::addr_eq(e8_first.model, e8_second.model));

            assert!(!std::ptr::addr_eq(e4_first.model, e6_first.model));
            assert!(!std::ptr::addr_eq(e6_first.model, e8_first.model));
            assert!(!std::ptr::addr_eq(e4_first.model, e8_first.model));
        }

        /// 各盤面サイズで推論がエラーなく実行でき、出力の形状と値域が妥当であること
        #[test]
        fn test_estimate() {
            for size in BoardSize::variants() {
                let mut estimator = OnnxEstimator::from_size(size);
                let state = GameState::new(size);
                let (policy, value) = estimator.estimate(&state).unwrap();

                let n = size as usize;
                assert_eq!(policy.dim(), (n, n));
                assert!(policy.iter().all(|v| v.is_finite() && *v >= 0.0));
                assert!(value.is_finite() && (-1.0..=1.0).contains(&value));
            }
        }
    }

    /// 特定の盤面に固定の評価値を返すモック推定器
    struct TargetBoardEstimator {
        target_board: Option<Board>,
        target_value: f32,
        preferred_point: Option<Point>,
    }

    impl TargetBoardEstimator {
        fn new(
            target_board: Option<Board>,
            target_value: f32,
            preferred_point: Option<Point>,
        ) -> Self {
            Self {
                target_board,
                target_value,
                preferred_point,
            }
        }
    }

    impl PolicyValueEstimator for TargetBoardEstimator {
        fn estimate(&mut self, state: &GameState) -> Result<(Array2<f32>, f32), Box<dyn Error>> {
            let n = state.board.size as usize;
            let mut policy = Array2::from_elem((n, n), 1.0);
            if let Some(p) = self.preferred_point {
                policy[[p.row, p.col]] = 10.0;
            }
            let value = match &self.target_board {
                Some(b) if *b == state.board => self.target_value,
                _ => 0.0,
            };
            Ok((policy, value))
        }
    }

    /// MctsNodeのPUCT・逆伝播のテスト
    mod mcts_node {
        use super::*;

        /// 通常の手番交代時、親ノードは子ノードのQ値を符号反転して選択すること
        #[test]
        fn test_select_child_negates_opponent_q_value() {
            let mut root = MctsNode::new(1.0, Disc::Black);
            root.n_visits = 3;
            let mut child_bad_for_black = MctsNode::new(0.5, Disc::White);
            child_bad_for_black.n_visits = 1;
            child_bad_for_black.value_sum = 0.9; // 白視点で+0.9（黒にとって不利）

            let mut child_good_for_black = MctsNode::new(0.5, Disc::White);
            child_good_for_black.n_visits = 1;
            child_good_for_black.value_sum = -0.8; // 白視点で-0.8（黒にとって有利）

            root.children = vec![
                (Point::new(0, 1), child_bad_for_black),
                (Point::new(1, 0), child_good_for_black),
            ];

            let idx = root.select_child_index(0.0);
            assert_eq!(idx, 1);
        }

        /// パスにより親子が同じ手番の場合、Q値の符号を反転しないこと
        #[test]
        fn test_select_child_preserves_q_value_on_pass() {
            let mut root = MctsNode::new(1.0, Disc::Black);
            root.n_visits = 3;

            let mut child_good = MctsNode::new(0.5, Disc::Black);
            child_good.n_visits = 1;
            child_good.value_sum = 0.9; // 同じ黒視点で+0.9

            let mut child_bad = MctsNode::new(0.5, Disc::Black);
            child_bad.n_visits = 1;
            child_bad.value_sum = -0.8; // 同じ黒視点で-0.8

            root.children = vec![
                (Point::new(0, 1), child_good),
                (Point::new(1, 0), child_bad),
            ];

            let idx = root.select_child_index(0.0);
            assert_eq!(idx, 0);
        }
    }

    /// MctsAgentのテスト
    mod mcts_agent {
        use super::*;

        /// 相手にとって不利（自分にとって有利）な局面へ導く手を選択すること
        #[test]
        fn test_search_prefers_winning_move() {
            let state = GameState::new(BoardSize::Size4);
            let legal = state.get_legal_points();
            let preferred = legal[2];

            let mut next_state = state.clone();
            next_state.put_disc(preferred).unwrap();

            let estimator = TargetBoardEstimator::new(Some(next_state.board), -0.9, None);
            let config = MctsConfig::default()
                .with_n_simulations(20)
                .with_c_puct(1.0)
                .with_seed(42);
            let mut ai = MctsAgent::new(estimator, config);

            let (best, policy) = ai.search(&state).unwrap();
            assert_eq!(best, Some(preferred));

            let sum: f32 = policy.values().sum();
            assert!((sum - 1.0).abs() < 1e-5);
            assert!(policy[&preferred] > 1.0 / (legal.len() as f32));
        }

        /// 終局済みの盤面ではNoneと空マップを返すこと
        #[test]
        fn test_returns_none_on_game_over() {
            let mut state = GameState::new(BoardSize::Size4);
            state.board = Board::new(BoardSize::Size4, 0x0000_0000_0000_FFFF, 0);
            assert!(state.is_game_over());

            let estimator = TargetBoardEstimator::new(None, 0.0, None);
            let config = MctsConfig::default().with_n_simulations(5).with_seed(0);
            let mut ai = MctsAgent::new(estimator, config);

            let (best, policy) = ai.search(&state).unwrap();
            assert_eq!(best, None);
            assert!(policy.is_empty());
            assert_eq!(ai.select_hand(&state), None);
        }

        /// パスが発生して手番が維持される局面でも正しくシミュレーションできること
        #[test]
        fn test_handles_pass_during_simulation() {
            // (0, 3)に黒が置くと白に合法手がなくなりパス、続けて黒が(3, 3)に置ける非終局パス盤面
            let mut state = GameState::new(BoardSize::Size4);
            state.board = Board::from_vec(vec![
                vec![1, -1, -1, 0],
                vec![1, 1, 1, 0],
                vec![0, 0, 1, 0],
                vec![1, 1, -1, 0],
            ]);
            state.turn = Disc::Black;

            let estimator = TargetBoardEstimator::new(None, 0.0, None);
            let config = MctsConfig::default().with_n_simulations(10).with_seed(0);
            let mut ai = MctsAgent::new(estimator, config);

            // (0, 3)は白をパスさせて次の手で(3, 3)で勝てる手、(3, 3)は即白全滅で勝ち
            let hand = ai.select_hand(&state);
            assert!(hand.is_some());
            assert!(state.get_legal_points().contains(&hand.unwrap()));
        }

        /// 温度パラメータとディリクレノイズが有効な場合でも確率分布の和が1になること
        #[test]
        fn test_temperature_and_dirichlet_noise() {
            let state = GameState::new(BoardSize::Size4);
            let estimator = TargetBoardEstimator::new(None, 0.0, Some(Point::new(0, 1)));
            let config = MctsConfig::default()
                .with_n_simulations(16)
                .with_dirichlet(0.3, 0.25)
                .with_temperature(1.0)
                .with_seed(123);
            let mut ai = MctsAgent::new(estimator, config);

            let (action, probs) = ai.get_hand_probs(&state, 1.0).unwrap();
            assert!(action.is_some());
            assert!(state.get_legal_points().contains(&action.unwrap()));
            let sum: f32 = probs.values().sum();
            assert!((sum - 1.0).abs() < 1e-5);
            assert!(probs.values().all(|&p| p >= 0.0));

            let (det_action, det_probs) = ai.get_hand_probs(&state, 0.0).unwrap();
            assert!(det_action.is_some());
            assert_eq!(det_probs[&det_action.unwrap()], 1.0);
        }

        /// OnnxEstimatorを用いたMctsAgentで1手選択できること
        #[test]
        fn test_mcts_agent_with_onnx_estimator() {
            let state = GameState::new(BoardSize::Size4);
            let config = MctsConfig::default().with_n_simulations(5).with_seed(0);
            let mut ai = MctsAgent::from_onnx(BoardSize::Size4, config);

            let hand = ai.select_hand(&state);
            assert!(hand.is_some());
            assert!(state.get_legal_points().contains(&hand.unwrap()));
        }

        /// 白石が多い終局盤面でもu8アンダーフローせず手番視点の符号で評価すること
        #[test]
        fn test_terminal_value_respects_turn_without_underflow() {
            let mut state = GameState::new(BoardSize::Size4);
            state.board = Board::new(
                BoardSize::Size4,
                0x0000_0000_0000_0003,
                0x0000_0000_0000_FFFC,
            );
            assert!(state.is_game_over());

            state.turn = Disc::Black;
            assert!(terminal_value(&state) < 0.0);

            state.turn = Disc::White;
            assert!(terminal_value(&state) > 0.0);

            // 同数の場合は0.0
            state.board = Board::new(
                BoardSize::Size4,
                0x0000_0000_0000_00FF,
                0x0000_0000_0000_FF00,
            );
            assert_eq!(terminal_value(&state), 0.0);
        }
    }
}
