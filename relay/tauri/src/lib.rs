//! Tauri ライブラリ
//!
//! # Command
//!
//! * `get_state` - 現在のゲーム状態を取得
//! * `new_game` - 新しいゲームの開始
//! * `put_disc` - 石を置く
//! * `undo` - 1手戻る
//! * `put_by_ai` - AIに打たせる
//! * `get_history` - 初手から現在までの全局面の履歴を取得
//! * `fork_at` - 指定した手数の盤面から分岐対局を開始
//! * `reset_to_main` - 分岐を破棄して本譜の分岐元盤面に復帰

use reversi::{BoardSize, GameSession, GameStateDto, Point, ai};
use std::sync::{Arc, Mutex, MutexGuard};
use tauri::State;

const SESSION_LOCK_POISONED_MSG: &str = "Session lock poisoned";

/// セッションのMutexロックを取得し、poison時はエラーメッセージへ変換する
///
/// # Arguments
///
/// * `session` - ゲームセッションを保持するMutexの参照
///
/// # Returns
///
/// * `Result<MutexGuard<'_, GameSession>, String>` - ロックガードまたはエラーメッセージ
fn lock_session(session: &Mutex<GameSession>) -> Result<MutexGuard<'_, GameSession>, String> {
    session
        .lock()
        .map_err(|_| SESSION_LOCK_POISONED_MSG.to_owned())
}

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

/// アプリケーション全体で共有するゲームセッション(共有可能なデータ)
///
/// # Attributes
///
/// * `session` - ゲームセッション
pub struct AppState {
    pub session: Arc<Mutex<GameSession>>,
}

impl AppState {
    /// 保持するセッションのMutexロックを取得する
    ///
    /// # Returns
    ///
    /// * `Result<MutexGuard<'_, GameSession>, String>` - ロックガードまたはエラーメッセージ
    fn lock_session(&self) -> Result<MutexGuard<'_, GameSession>, String> {
        lock_session(&self.session)
    }

    /// 現在のゲーム状態を取得する
    ///
    /// # Returns
    ///
    /// * `Result<GameStateDto, String>` - ゲーム状態DTOまたはエラーメッセージ
    fn get_state(&self) -> Result<GameStateDto, String> {
        let session = self.lock_session()?;
        Ok(session.get_state())
    }

    /// 指定サイズで新しいゲームを開始する
    ///
    /// # Arguments
    ///
    /// * `size` - ゲーム盤のサイズ
    ///
    /// # Returns
    ///
    /// * `Result<GameStateDto, String>` - 初期ゲーム状態DTOまたはエラーメッセージ
    fn new_game(&self, size: usize) -> Result<GameStateDto, String> {
        let board_size = match size {
            4 => BoardSize::Size4,
            6 => BoardSize::Size6,
            8 => BoardSize::Size8,
            _ => return Err("Invalid board size".to_owned()),
        };

        let mut session = self.lock_session()?;
        session.new_game(board_size);

        Ok(session.get_state())
    }

    /// 指定座標に石を置く
    ///
    /// # Arguments
    ///
    /// * `row` - 行
    /// * `col` - 列
    ///
    /// # Returns
    ///
    /// * `Result<GameStateDto, String>` - 更新後のゲーム状態DTOまたはエラーメッセージ
    fn put_disc(&self, row: usize, col: usize) -> Result<GameStateDto, String> {
        let mut session = self.lock_session()?;
        let point = Point::new(row, col);
        session.put_disc(point).map_err(|e| e.to_string())
    }

    /// 1手戻る
    ///
    /// # Returns
    ///
    /// * `Result<GameStateDto, String>` - 巻き戻し後のゲーム状態DTOまたはエラーメッセージ
    fn undo(&self) -> Result<GameStateDto, String> {
        let mut session = self.lock_session()?;
        session.undo().map_err(|e| e.to_string())
    }

    /// ブロッキングスレッド上でAIの手を選択し盤面に反映する
    ///
    /// # Arguments
    ///
    /// * `session` - ゲームセッションを保持するMutexの参照
    /// * `level` - AIの思考力文字列
    ///
    /// # Returns
    ///
    /// * `Result<GameStateDto, String>` - 更新後のゲーム状態DTOまたはエラーメッセージ
    fn put_by_ai_blocking(
        session: &Mutex<GameSession>,
        level: &str,
    ) -> Result<GameStateDto, String> {
        let level = level.parse::<ai::facade::IntelligenceLevel>()?;
        let mut session = lock_session(session)?;
        let point = ai::facade::select_hand(&mut session.main_state, level)?;

        apply_ai_point(&mut session, point)
    }

    /// 全局面の履歴DTOリストを取得する
    ///
    /// # Returns
    ///
    /// * `Result<Vec<GameStateDto>, String>` - 履歴DTOリストまたはエラーメッセージ
    fn get_history(&self) -> Result<Vec<GameStateDto>, String> {
        let session = self.lock_session()?;
        Ok(session.get_history())
    }

    /// 指定した手数の盤面から分岐対局を開始する
    ///
    /// # Arguments
    ///
    /// * `step` - 分岐元の手数
    ///
    /// # Returns
    ///
    /// * `Result<GameStateDto, String>` - 分岐後のゲーム状態DTOまたはエラーメッセージ
    fn fork_at(&self, step: usize) -> Result<GameStateDto, String> {
        let mut session = self.lock_session()?;
        session.fork_at(step).map_err(|e| e.to_string())
    }

    /// 分岐を破棄して本譜の分岐元盤面に復帰する
    ///
    /// # Returns
    ///
    /// * `Result<usize, String>` - 分岐元手数またはエラーメッセージ
    fn reset_to_main(&self) -> Result<usize, String> {
        let mut session = self.lock_session()?;
        session.reset_to_main().map_err(|e| e.to_string())
    }
}

// ------------------------------ Command ------------------------------

/// 現在の状態を取得
///
/// # Arguments
///
/// * `state` - AppStateの参照
///
/// # Returns
///
/// * `GameStateDto`
#[tauri::command]
fn get_state(state: State<'_, AppState>) -> Result<GameStateDto, String> {
    state.get_state()
}

/// 新しいゲームの開始
///
/// # Arguments
///
/// * `size` - ゲーム盤のサイズ
/// * `state` - AppStateの参照
///
/// # Returns
///
/// * `GameStateDto`
#[tauri::command]
fn new_game(size: usize, state: State<'_, AppState>) -> Result<GameStateDto, String> {
    state.new_game(size)
}

/// 石を置く
///
/// # Arguments
///
/// * `row` - 行
/// * `col` - 列
/// * `state` - AppStateの参照
///
/// # Returns
///
/// * `GameStateDto`
#[tauri::command]
fn put_disc(row: usize, col: usize, state: State<'_, AppState>) -> Result<GameStateDto, String> {
    state.put_disc(row, col)
}

/// 1手戻る
///
/// # Arguments
///
/// * `state` - AppStateの参照
///
/// # Returns
///
/// * `GameStateDto`
#[tauri::command]
fn undo(state: State<'_, AppState>) -> Result<GameStateDto, String> {
    state.undo()
}

/// AIに打たせる
///
/// # Arguments
///
/// * `level` - AIの思考力
/// * `state` - AppStateの参照
///
/// # Returns
///
/// * `GameStateDto`
#[tauri::command]
async fn put_by_ai(level: String, state: State<'_, AppState>) -> Result<GameStateDto, String> {
    let session = state.session.clone();
    tauri::async_runtime::spawn_blocking(move || AppState::put_by_ai_blocking(&session, &level))
        .await
        .map_err(|e| e.to_string())?
}

/// 全局面の履歴DTOリストを取得
///
/// # Arguments
///
/// * `state` - AppStateの参照
///
/// # Returns
///
/// * `Vec<GameStateDto>`
#[tauri::command]
fn get_history(state: State<'_, AppState>) -> Result<Vec<GameStateDto>, String> {
    state.get_history()
}

/// 指定した手数の盤面から分岐対局を開始
///
/// # Arguments
///
/// * `step` - 分岐元の手数
/// * `state` - AppStateの参照
///
/// # Returns
///
/// * `GameStateDto`
#[tauri::command]
fn fork_at(step: usize, state: State<'_, AppState>) -> Result<GameStateDto, String> {
    state.fork_at(step)
}

/// 分岐を破棄して本譜の分岐元盤面に復帰
///
/// # Arguments
///
/// * `state` - AppStateの参照
///
/// # Returns
///
/// * `usize`
#[tauri::command]
fn reset_to_main(state: State<'_, AppState>) -> Result<usize, String> {
    state.reset_to_main()
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .manage(AppState {
            session: Arc::new(Mutex::new(GameSession::new(BoardSize::Size8))),
        })
        .invoke_handler(tauri::generate_handler![
            get_state,
            new_game,
            put_disc,
            undo,
            put_by_ai,
            get_history,
            fork_at,
            reset_to_main,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}

#[cfg(test)]
mod tests {
    use super::*;
    use reversi::{Board, Disc};

    fn poisoned_app_state() -> AppState {
        let session = Arc::new(Mutex::new(GameSession::new(BoardSize::Size4)));
        let session_for_thread = session.clone();
        let handle = std::thread::spawn(move || {
            let _guard = session_for_thread.lock().unwrap();
            panic!("poison lock for test");
        });
        let _ = handle.join();
        AppState { session }
    }

    #[test]
    fn test_poisoned_lock_returns_error_for_all_commands() {
        let state = poisoned_app_state();
        let expected = Err("Session lock poisoned".to_owned());

        assert_eq!(state.get_state(), expected);
        assert_eq!(state.new_game(4), expected);
        assert_eq!(state.put_disc(0, 1), expected);
        assert_eq!(state.undo(), expected);
        assert_eq!(
            AppState::put_by_ai_blocking(&state.session, "low"),
            expected
        );
        assert_eq!(state.get_history(), Err("Session lock poisoned".to_owned()));
        assert_eq!(state.fork_at(0), expected);
        assert_eq!(
            state.reset_to_main(),
            Err("Session lock poisoned".to_owned())
        );
    }

    #[test]
    fn test_put_by_ai_invalid_level_returns_error() {
        let state = AppState {
            session: Arc::new(Mutex::new(GameSession::new(BoardSize::Size4))),
        };

        let err = AppState::put_by_ai_blocking(&state.session, "invalid").unwrap_err();
        assert!(err.contains("Unknown option"), "unexpected error: {err}");
    }

    #[test]
    fn test_put_by_ai_game_over_returns_error() {
        let state = AppState {
            session: Arc::new(Mutex::new(GameSession::new(BoardSize::Size4))),
        };
        state.session.lock().unwrap().main_state.board = Board::new(BoardSize::Size4, 0, 0);

        let err = AppState::put_by_ai_blocking(&state.session, "low").unwrap_err();
        assert_eq!(err, "Game is already over");
    }

    #[test]
    fn test_put_by_ai_valid_move_updates_board() {
        let state = AppState {
            session: Arc::new(Mutex::new(GameSession::new(BoardSize::Size4))),
        };

        let dto = AppState::put_by_ai_blocking(&state.session, "low").unwrap();
        assert_eq!(dto.n_black + dto.n_white, 5);
    }

    #[test]
    fn test_put_by_ai_no_legal_move_returns_current_state() {
        let state = AppState {
            session: Arc::new(Mutex::new(GameSession::new(BoardSize::Size4))),
        };
        {
            let mut session = state.session.lock().unwrap();
            session.main_state.board = Board::new(
                BoardSize::Size4,
                0x0000_0000_0000_0001,
                0x0000_0000_0000_0002,
            );
            session.main_state.turn = Disc::White;
        }

        let dto = AppState::put_by_ai_blocking(&state.session, "low").unwrap();
        assert_eq!(dto.n_black, 1);
        assert_eq!(dto.n_white, 1);
    }

    #[test]
    fn test_apply_ai_point_propagates_put_disc_error() {
        let mut session = GameSession::new(BoardSize::Size4);

        let err = apply_ai_point(&mut session, Some(Point::new(0, 0))).unwrap_err();
        assert_eq!(err, "Invalid move.");
    }
}
