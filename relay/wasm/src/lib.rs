/// WASMから操作できるゲームの状態を提供します。
///
/// # Structs
///
/// * `WasmGameEngine` - ゲームの状態
use reversi::{BoardSize, GameSession, GameStateDto, Point, ai};
use wasm_bindgen::prelude::*;

/// AIが選択した手を盤面へ反映し、最新状態を返す
///
/// # Arguments
///
/// * `session` - ゲームセッションの可変参照
/// * `point` - AIが選択した座標（パス時は`None`）
///
/// # Returns
///
/// * `Result<GameStateDto, String>` - 更新後のゲーム状態DTOまたはエラーメッセージ
fn apply_ai_point(session: &mut GameSession, point: Option<Point>) -> Result<GameStateDto, String> {
    match point {
        Some(p) => session.put_disc(p).map_err(|e| e.to_string()),
        None => Ok(session.get_state()),
    }
}

/// WASMから操作できるゲーム
///
/// # Arguments
///
/// * `session` - ゲームセッション
#[wasm_bindgen]
pub struct WasmGameEngine {
    session: GameSession,
}

impl WasmGameEngine {
    /// AIに打たせてゲーム状態をDTOで返す
    ///
    /// # Arguments
    ///
    /// * `level` - AIの思考力文字列
    ///
    /// # Returns
    ///
    /// * `Result<GameStateDto, String>` - 更新後のゲーム状態DTOまたはエラーメッセージ
    fn put_by_ai_inner(&mut self, level: &str) -> Result<GameStateDto, String> {
        let level = level.parse::<ai::facade::IntelligenceLevel>()?;
        let point = ai::facade::select_hand(&mut self.session.main_state, level)?;

        apply_ai_point(&mut self.session, point)
    }
}

#[wasm_bindgen]
impl WasmGameEngine {
    /// 新しいゲームを作成する
    ///
    /// # Arguments
    ///
    /// * `size` - 盤面のサイズ
    ///
    /// # Returns
    ///
    /// * `Result<WasmGameEngine, JsValue>`
    #[wasm_bindgen(constructor)]
    pub fn new(size: usize) -> Result<WasmGameEngine, JsValue> {
        let board_size = match size {
            4 => BoardSize::Size4,
            6 => BoardSize::Size6,
            8 => BoardSize::Size8,
            _ => return Err(JsValue::from_str("Invalid board size")),
        };
        Ok(Self {
            session: GameSession::new(board_size),
        })
    }

    /// ゲームの状態を取得する
    ///
    /// # Returns
    ///
    /// * `Result<JsValue, JsValue>`
    pub fn get_state(&self) -> Result<JsValue, JsValue> {
        let dto = self.session.get_state();
        Ok(serde_wasm_bindgen::to_value(&dto)?)
    }

    /// 石を置く
    ///
    /// # Arguments
    ///
    /// * `row` - 行番号
    /// * `col` - 列番号
    ///
    /// # Returns
    ///
    /// * `Result<JsValue, JsValue>`
    pub fn put_disc(&mut self, row: usize, col: usize) -> Result<JsValue, JsValue> {
        let dto = self
            .session
            .put_disc(Point::new(row, col))
            .map_err(JsValue::from_str)?;
        Ok(serde_wasm_bindgen::to_value(&dto)?)
    }

    /// 1手戻す
    ///
    /// # Returns
    ///
    /// * `Result<JsValue, JsValue>`
    pub fn undo(&mut self) -> Result<JsValue, JsValue> {
        let dto = self.session.undo().map_err(JsValue::from_str)?;
        Ok(serde_wasm_bindgen::to_value(&dto)?)
    }

    /// AIに打たせる
    ///
    /// # Arguments
    ///
    /// * `level` - AIの思考力
    ///
    /// # Return
    ///
    /// * `Result<JsValue, JsValue>`
    pub fn put_by_ai(&mut self, level: &str) -> Result<JsValue, JsValue> {
        let dto = self
            .put_by_ai_inner(level)
            .map_err(|e| JsValue::from_str(&e))?;
        Ok(serde_wasm_bindgen::to_value(&dto)?)
    }

    /// 全局面の履歴DTOリストを取得する
    ///
    /// # Returns
    ///
    /// * `Result<JsValue, JsValue>`
    pub fn get_history(&self) -> Result<JsValue, JsValue> {
        let history = self.session.get_history();
        Ok(serde_wasm_bindgen::to_value(&history)?)
    }

    /// 指定した手数の盤面から分岐対局を開始する
    ///
    /// # Arguments
    ///
    /// * `step` - 分岐元の手数
    ///
    /// # Returns
    ///
    /// * `Result<JsValue, JsValue>`
    pub fn fork_at(&mut self, step: usize) -> Result<JsValue, JsValue> {
        let dto = self.session.fork_at(step).map_err(JsValue::from_str)?;
        Ok(serde_wasm_bindgen::to_value(&dto)?)
    }

    /// 分岐を破棄して本譜の分岐元盤面に復帰する
    ///
    /// # Returns
    ///
    /// * `Result<JsValue, JsValue>`
    pub fn reset_to_main(&mut self) -> Result<JsValue, JsValue> {
        let step = self.session.reset_to_main().map_err(JsValue::from_str)?;
        Ok(serde_wasm_bindgen::to_value(&step)?)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use reversi::{Board, Disc};

    #[test]
    fn test_put_by_ai_invalid_level_returns_error() {
        let mut engine = WasmGameEngine {
            session: GameSession::new(BoardSize::Size4),
        };

        let err = engine.put_by_ai_inner("invalid").unwrap_err();
        assert!(err.contains("Unknown option"), "unexpected error: {err}");
    }

    #[test]
    fn test_put_by_ai_game_over_returns_error() {
        let mut engine = WasmGameEngine {
            session: GameSession::new(BoardSize::Size4),
        };
        engine.session.main_state.board = Board::new(BoardSize::Size4, 0, 0);

        let err = engine.put_by_ai_inner("low").unwrap_err();
        assert_eq!(err, "Game is already over");
    }

    #[test]
    fn test_put_by_ai_valid_move_updates_board() {
        let mut engine = WasmGameEngine {
            session: GameSession::new(BoardSize::Size4),
        };

        let dto = engine.put_by_ai_inner("low").unwrap();
        assert_eq!(dto.n_black + dto.n_white, 5);
    }

    #[test]
    fn test_put_by_ai_no_legal_move_returns_current_state() {
        let mut engine = WasmGameEngine {
            session: GameSession::new(BoardSize::Size4),
        };
        engine.session.main_state.board = Board::new(
            BoardSize::Size4,
            0x0000_0000_0000_0001,
            0x0000_0000_0000_0002,
        );
        engine.session.main_state.turn = Disc::White;

        let dto = engine.put_by_ai_inner("low").unwrap();
        assert_eq!(dto.n_black, 1);
        assert_eq!(dto.n_white, 1);
    }

    #[test]
    fn test_apply_ai_point_propagates_put_disc_error() {
        let mut engine = WasmGameEngine {
            session: GameSession::new(BoardSize::Size4),
        };

        let err = apply_ai_point(&mut engine.session, Some(Point::new(0, 0))).unwrap_err();
        assert_eq!(err, "Invalid move.");
    }
}
