//! Python (PyO3) から Rust のオセロコアを操作するためのブリッジモジュール
//!
//! # Structs
//!
//! * `PyGameState` - GameStateのラッパークラス
//! * `PyRandomAgent` - RandomAgentのラッパークラス
//! * `PyNegamaxAgent` - NegamaxAgentのラッパークラス

use numpy::ndarray::s;
use numpy::{IntoPyArray, PyArray2, PyArray3, PyArrayMethods};
use pyo3::prelude::*;
use reversi::ai::{AiAgent, NegamaxAgent, RandomAgent, RuleBaseEvaluator};
use reversi::{BoardSize, BoardSymmetry, Disc, GameState, Point};
use std::num::NonZeroU32;

/// Pythonから操作するオセロ環境のラッパー
///
/// # Attributes
///
/// * `inner` - GameState
#[pyclass(name = "GameState")]
pub struct PyGameState {
    inner: GameState,
}

#[pymethods]
impl PyGameState {
    /// 新しいオセロのインスタンスを作成する
    ///
    /// # Arguments
    ///
    /// * `size` - オセロの盤面のサイズ (4, 6, 8)
    ///
    /// # Returns
    ///
    /// * `PyGameState` - 新しいオセロのインスタンス
    #[new]
    fn new(size: usize) -> PyResult<Self> {
        let size = match size {
            4 => BoardSize::Size4,
            6 => BoardSize::Size6,
            8 => BoardSize::Size8,
            _ => {
                return Err(pyo3::exceptions::PyValueError::new_err(
                    "Invalid board size. Use 4, 6, or 8.",
                ));
            }
        };
        Ok(Self {
            inner: GameState::new(size),
        })
    }

    /// コピーする
    fn copy(&mut self) -> Self {
        Self {
            inner: self.inner.clone(),
        }
    }

    /// ゲームをリセットする
    fn reset(&mut self) {
        self.inner.reset();
    }

    /// 現在の手番の色を取得 (1: 黒, -1: 白)
    fn get_turn(&self) -> i8 {
        match self.inner.turn {
            Disc::Black => 1,
            Disc::White => -1,
        }
    }

    /// 盤面を返す
    fn get_board_data<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyArray2<i8>>> {
        let ary = self.inner.board.to_numpy();
        Ok(ary.into_pyarray(py))
    }

    /// 対称な盤面を全て返す
    fn get_symmetry_board_data<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyArray3<i8>>> {
        let size = self.inner.board.size as usize;
        let ary = PyArray3::<i8>::zeros(py, [BoardSymmetry::ALL.len(), size, size], false);

        {
            let mut rw = ary.readwrite();
            let mut view = rw.as_array_mut();

            for (i, (board, _)) in self.inner.board.get_all_symmetries().enumerate() {
                view.slice_mut(s![i, .., ..]).assign(&board.to_numpy());
            }
        }

        Ok(ary)
    }

    /// 合法手の一覧を (row, col) のタプルのリストで返す
    fn get_legal_points(&self) -> Vec<(usize, usize)> {
        self.inner
            .get_legal_points()
            .iter()
            .map(|p| (p.row, p.col))
            .collect()
    }

    /// 次の盤面の正規化を行い対称ではない合法手のみのリストを返す
    fn get_canonical_legal_points(&self) -> Vec<(usize, usize)> {
        self.inner
            .get_canonical_legal_points()
            .iter()
            .map(|p| (p.row, p.col))
            .collect()
    }

    /// 指定した座標に石を置く (成功したらOk(パスが発生したかどうかをboolで返す), 不正な手ならErr)
    ///
    /// # Arguments
    ///
    /// * `row` - 石を置く行
    /// * `col` - 石を置く列
    ///
    /// # Returns
    ///
    /// * `PyResult<bool>` - パスが発生したかどうかをboolで返す
    fn put_disc(&mut self, row: usize, col: usize) -> PyResult<bool> {
        let point = Point::new(row, col);
        match self.inner.put_disc(point) {
            Ok(passed) => Ok(passed),
            Err(e) => Err(pyo3::exceptions::PyValueError::new_err(e)),
        }
    }

    /// ゲームが終了しているか判定する
    fn is_game_over(&self) -> bool {
        self.inner.is_game_over()
    }

    /// 勝者を取得 (1: 黒, -1: 白, 0: 引き分け, None: ゲーム終了前)
    fn get_winner(&self) -> Option<i8> {
        match self.inner.get_winner() {
            Some(Disc::Black) => Some(Disc::Black as i8),
            Some(Disc::White) => Some(Disc::White as i8),
            None => {
                if self.inner.is_game_over() {
                    Some(0)
                } else {
                    None
                }
            }
        }
    }

    /// 黒の石の数を取得
    fn n_black(&self) -> u8 {
        self.inner.board.n_black()
    }

    /// 白の石の数を取得
    fn n_white(&self) -> u8 {
        self.inner.board.n_white()
    }

    /// 打てる手の数を取得
    fn n_legal_points(&self) -> usize {
        self.inner.get_legal_points().len()
    }

    /// 1手戻る (Undo)
    fn undo(&mut self) -> bool {
        self.inner.undo()
    }

    /// ゲームの状態を文字列で表示する
    fn __repr__(&self) -> String {
        format!(
            "GameState(size={:?}, turn={:?}, black={}, white={})",
            self.inner.board.size,
            self.inner.turn,
            self.inner.board.n_black(),
            self.inner.board.n_white()
        )
    }
}

/// ランダムエージェントのラッパー
#[pyclass(name = "RandomAgent")]
pub struct PyRandomAgent {
    inner: RandomAgent,
}

#[pymethods]
impl PyRandomAgent {
    /// 新しいランダムAgentのインスタンスを作成する
    ///
    /// # Arguments
    ///
    /// * `seed` - 乱数のシード
    ///
    /// # Returns
    ///
    /// * `PyRandomAgent` - ランダムエージェントのインスタンス
    #[new]
    fn new(seed: u64) -> Self {
        Self {
            inner: RandomAgent::new(seed),
        }
    }

    /// 次の一手を返す
    ///
    /// # Arguments
    ///
    /// * `game_state` - ゲームの状態
    ///
    /// # Returns
    ///
    /// * `Option<(usize, usize)>` - 次の一手
    fn select_hand(&mut self, game_state: &PyGameState) -> PyResult<Option<(usize, usize)>> {
        let point = self.inner.select_hand(&game_state.inner);
        match point {
            Some(p) => Ok(Some((p.row, p.col))),
            None => Ok(None),
        }
    }
}

/// NegamaxAgentのラッパー
#[pyclass(name = "NegamaxAgent")]
pub struct PyNegamaxAgent {
    inner: NegamaxAgent<RuleBaseEvaluator>,
}

#[pymethods]
impl PyNegamaxAgent {
    /// 新しいNegamaxAgentのインスタンスを作成する
    ///
    /// # Arguments
    /// * `depth` - 探索の深さ（1以上）
    ///
    /// # Returns
    ///
    /// * `PyResult<PyNegamaxAgent>` - NegamaxAgentのインスタンス（`depth` が 0 の場合は `ValueError`）
    #[new]
    fn new(depth: u32) -> PyResult<Self> {
        let depth = NonZeroU32::new(depth)
            .ok_or_else(|| pyo3::exceptions::PyValueError::new_err("depth must be at least 1."))?;
        Ok(Self {
            inner: NegamaxAgent::from_rulebased(depth),
        })
    }

    /// 次の一手を返す
    ///
    /// # Arguments
    ///
    /// * `game_state` - ゲームの状態
    ///
    /// # Returns
    ///
    /// * `Option<(usize, usize)>` - 次の一手
    fn select_hand(&mut self, game_state: &PyGameState) -> PyResult<Option<(usize, usize)>> {
        let point = self.inner.select_hand(&game_state.inner);
        match point {
            Some(p) => Ok(Some((p.row, p.col))),
            None => Ok(None),
        }
    }
}

/// PyO3 モジュールの定義
#[pymodule]
fn reversi_core(_py: Python, m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<PyGameState>()?;
    m.add_class::<PyRandomAgent>()?;
    m.add_class::<PyNegamaxAgent>()?;
    Ok(())
}
