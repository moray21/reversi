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

pub mod pvnet4x4 {
    include!(concat!(env!("OUT_DIR"), "/ai/agent/models/pvnet4x4.rs"));
}
pub mod pvnet6x6 {
    include!(concat!(env!("OUT_DIR"), "/ai/agent/models/pvnet6x6.rs"));
}
pub mod pvnet8x8 {
    include!(concat!(env!("OUT_DIR"), "/ai/agent/models/pvnet8x8.rs"));
}
use burn::tensor::Tensor;

pub trait OnnxModel {
    /// 盤面を表すテンソルからPolicyとValueを推定する
    ///
    /// # Arguments
    ///
    /// * `board` - 盤面を表すテンソル, 形状は (batch, 3, size, size)
    ///
    /// # Returns
    ///
    /// * `(Tensor<3>, Tensor<2>)` - PolicyとValueのテンソル, Policyの形状は (batch, size, size), Valueの形状は (batch, 1)
    fn forward_wrapper(&mut self, board: Tensor<4>) -> (Tensor<3>, Tensor<2>);
}

impl OnnxModel for pvnet4x4::Model {
    fn forward_wrapper(&mut self, board: Tensor<4>) -> (Tensor<3>, Tensor<2>) {
        self.forward(board)
    }
}

impl OnnxModel for pvnet6x6::Model {
    fn forward_wrapper(&mut self, board: Tensor<4>) -> (Tensor<3>, Tensor<2>) {
        self.forward(board)
    }
}

impl OnnxModel for pvnet8x8::Model {
    fn forward_wrapper(&mut self, board: Tensor<4>) -> (Tensor<3>, Tensor<2>) {
        self.forward(board)
    }
}
