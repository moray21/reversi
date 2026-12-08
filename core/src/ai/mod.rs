//! AIの思考ルーチン、評価関数、およびプレイヤーを管理するモジュール
//!
//! # Modules
//!
//! * `agent` - AIエージェントの定義
//! * `evaluator` - 盤面を評価する機能
//! * `facade` - AI関係のファサード処理
//!
//! # Traits
//!
//! * `AiAgent` - AIエージェントのトレイト
//! * `PolicyValueEstimator` - Policy-Valueの推定器のトレイト
//!
//! # Structs
//!
//! * `RandomAgent` - 合法手からランダムに選択するAIエージェント
//! * `RuleBaseEvaluator` - 複数のルールで評価を行う評価器
//! * `StoneCountEvaluator` - 石差で評価する評価器
//! * `NegamaxAgent` - ネガマックス法 ＋ αβ枝刈りを行うAIエージェント
//! * `EstablishedProcedureAgent` - 定石を使用して手を指すAIエージェント
//! * `EmptyCountSwitcher` - 残りの空きマスの数に応じて使うAIを切り替えるAI
//! * `MctsAgent` - モンテカルロ木探索を行うAIエージェント
//! * `MctsConfig` - モンテカルロ木探索の設定
//! * `OnnxEstimator` - ONNX変換モデルを用いた推定器

pub mod agent;
pub mod evaluator;
pub mod facade;
pub use agent::{
    AiAgent, EmptyCountSwitcher, EstablishedProcedureAgent, MctsAgent, MctsConfig,
    MctsSearchResult, NegamaxAgent, OnnxEstimator, PolicyValueEstimator, RandomAgent,
};
pub use evaluator::{RuleBaseEvaluator, StoneCountEvaluator};
