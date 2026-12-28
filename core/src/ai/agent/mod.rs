//! AIエージェントを管理するモジュール
//!
//! # Modules
//!
//! * `models` - モデルに関するモジュール
//!
//! # Traits
//!
//! * `AiAgent` - AIエージェントのトレイト
//! * `PolicyValueEstimator` - Policy-Valueの推定器のトレイト
//!
//! # Structs
//!
//! * `RandomAgent` - 合法手からランダムに選択するAI
//! * `NegamaxAgent` - ネガマックス法 ＋ αβ枝刈りを行うAI
//! * `EstablishedProcedureAgent` - 定石を利用するAI
//! * `EmptyCountSwitcher` - 残りの空きマスの数に応じて使うAIを切り替えるAI
//! * `MctsAgent` - モンテカルロ木探索を行うAI
//! * `MctsConfig` - モンテカルロ木探索の設定
//! * `OnnxEstimator` - ONNX変換モデルを用いた推定器

mod established;
pub mod mcts;
pub mod models;
mod negamax;
mod random;
mod switcher;

pub use established::EstablishedProcedureAgent;
pub use mcts::{MctsAgent, MctsConfig, MctsSearchResult, OnnxEstimator, PolicyValueEstimator};
pub use negamax::NegamaxAgent;
pub use random::RandomAgent;
pub use switcher::EmptyCountSwitcher;

use crate::board::Point;
use crate::state::GameState;

/// AIエージェントのトレイト
pub trait AiAgent {
    /// 現在のゲーム状態から次の手（Point）を選択する
    ///
    /// # Arguments
    ///
    /// * `state` - 現在のゲーム状態
    ///
    /// # Returns
    ///
    /// * `Option<Point>` - 選択した手。パスなどで打つ手がない場合は `None`
    fn select_hand(&mut self, state: &GameState) -> Option<Point>;
}
