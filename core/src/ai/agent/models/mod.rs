//! Burnで扱うモデルを管理するモジュール
//!
//! # Modules
//!
//! * `pvnet4x4` - 4x4盤面用のPVNet
//! * `pvnet6x6` - 6x6盤面用のPVNet
//! * `pvnet8x8` - 8x8盤面用のPVNet
//!
//! # Traits
//!
//! * `OnnxModel` - 各モデルを表すトレイト
//!
//! # Functions
//!
//! * `cached_model` - 盤面サイズに対応するキャッシュ済みモデルへの静的参照を返す

pub mod pvnet4x4 {
    include!(concat!(env!("OUT_DIR"), "/ai/agent/models/pvnet4x4.rs"));
}
pub mod pvnet6x6 {
    include!(concat!(env!("OUT_DIR"), "/ai/agent/models/pvnet6x6.rs"));
}
pub mod pvnet8x8 {
    include!(concat!(env!("OUT_DIR"), "/ai/agent/models/pvnet8x8.rs"));
}

use crate::BoardSize;
use burn::tensor::{Device, Tensor};
use std::sync::OnceLock;

/// 4x4盤面用PVNetのプロセス内キャッシュ
static MODEL_4X4: OnceLock<pvnet4x4::Model> = OnceLock::new();
/// 6x6盤面用PVNetのプロセス内キャッシュ
static MODEL_6X6: OnceLock<pvnet6x6::Model> = OnceLock::new();
/// 8x8盤面用PVNetのプロセス内キャッシュ
static MODEL_8X8: OnceLock<pvnet8x8::Model> = OnceLock::new();

pub trait OnnxModel: Send + Sync {
    /// 盤面を表すテンソルからPolicyとValueを推定する
    ///
    /// # Arguments
    ///
    /// * `board` - 盤面を表すテンソル, 形状は (batch, 3, size, size)
    ///
    /// # Returns
    ///
    /// * `(Tensor<3>, Tensor<2>)` - PolicyとValueのテンソル, Policyの形状は (batch, size, size), Valueの形状は (batch, 1)
    fn forward_wrapper(&self, board: Tensor<4>) -> (Tensor<3>, Tensor<2>);
}

impl OnnxModel for pvnet4x4::Model {
    fn forward_wrapper(&self, board: Tensor<4>) -> (Tensor<3>, Tensor<2>) {
        self.forward(board)
    }
}

impl OnnxModel for pvnet6x6::Model {
    fn forward_wrapper(&self, board: Tensor<4>) -> (Tensor<3>, Tensor<2>) {
        self.forward(board)
    }
}

impl OnnxModel for pvnet8x8::Model {
    fn forward_wrapper(&self, board: Tensor<4>) -> (Tensor<3>, Tensor<2>) {
        self.forward(board)
    }
}

/// 盤面サイズに対応するキャッシュ済みONNXモデルへの静的参照を返す
///
/// 初回呼び出し時のみ埋め込みBurnpackからモデルを初期化し、以降は同じ参照を返す。
///
/// # Arguments
///
/// * `size` - 盤面のサイズ
///
/// # Returns
///
/// * `&'static dyn OnnxModel` - キャッシュ済みモデルへの静的参照
pub fn cached_model(size: BoardSize) -> &'static dyn OnnxModel {
    match size {
        BoardSize::Size4 => {
            MODEL_4X4.get_or_init(|| pvnet4x4::Model::from_embedded(&Device::flex()))
        }
        BoardSize::Size6 => {
            MODEL_6X6.get_or_init(|| pvnet6x6::Model::from_embedded(&Device::flex()))
        }
        BoardSize::Size8 => {
            MODEL_8X8.get_or_init(|| pvnet8x8::Model::from_embedded(&Device::flex()))
        }
    }
}
