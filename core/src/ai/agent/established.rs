//! 組み込み済みの定石を利用するAIを管理するモジュール
//!
//! # Structs
//!
//! * `EstablishedProcedureAgent` - 組み込み済みの定石を利用するAI

use super::AiAgent;
use crate::board::{Board, BoardSize, Disc, Point};
use crate::state::GameState;
use serde::Deserialize;
use std::borrow::Cow;
use std::collections::HashMap;
use std::sync::OnceLock;

/// 定石辞書の型エイリアス
type EstablishedDictionary = HashMap<(BoardSize, Disc, Board), Point>;

/// 組み込み定石辞書のプロセス内キャッシュ
static INCLUDED_DICTIONARY: OnceLock<EstablishedDictionary> = OnceLock::new();

/// 定石を利用するAI
///
/// 定石に載っている手なら定石の手を打ち、載っていなければ別のAIの手を打つ。
///
/// # Attributes
///
/// * `dictionary` - 定石を保存するハッシュマップ（組み込み辞書はキャッシュへの参照を保持）
/// * `alternative_agent` - 定石に載っていない手のときに使うAI
pub struct EstablishedProcedureAgent<A: AiAgent> {
    dictionary: Cow<'static, EstablishedDictionary>,
    alternative_agent: A,
}

impl<A: AiAgent> AiAgent for EstablishedProcedureAgent<A> {
    /// 現在のゲーム状態から次の手（Point）を選択する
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
    /// use reversi::{BoardSize, GameState, Point, Disc};
    /// use reversi::ai::{AiAgent, RandomAgent, EstablishedProcedureAgent};
    ///
    /// let mut state = GameState::new(BoardSize::Size4);
    /// let alternative_ai = RandomAgent::new(0);
    /// let mut ai = EstablishedProcedureAgent::from_included(alternative_ai);
    /// assert_eq!(ai.select_hand(&state), Some(Point::new(0, 1)));
    /// ```
    fn select_hand(&mut self, state: &GameState) -> Option<Point> {
        let size = state.board.size;
        let turn = state.turn;
        for (board, sym) in state.board.get_all_symmetries() {
            if let Some(&book_hand) = self.dictionary.get(&(size, turn, board)) {
                let hand = book_hand.inverse_transform(sym, size);
                return Some(hand);
            }
        }
        self.alternative_agent.select_hand(state)
    }
}

impl<A: AiAgent> EstablishedProcedureAgent<A> {
    /// EstablishedProcedureAgentを作成する
    ///
    /// # Arguments
    ///
    /// * `dictionary` - 定石を保存するハッシュマップ
    /// * `alternative_agent` - 定石に載っていない手のときに使うAI
    ///
    /// # Returns
    ///
    /// * `EstablishedProcedureAgent`
    ///
    /// # Examples
    ///
    /// ```rust
    /// use reversi::{BoardSize, GameState, Point, Disc};
    /// use reversi::ai::{AiAgent, RandomAgent, EstablishedProcedureAgent};
    /// use std::collections::HashMap;
    ///
    /// let mut state = GameState::new(BoardSize::Size4);
    /// let dictionary = HashMap::from(
    ///     [
    ///         ((BoardSize::Size4, Disc::Black, state.board.clone()), Point::new(0, 1),)
    ///     ]
    /// );
    /// let alternative_ai = RandomAgent::new(0);
    /// let mut ai = EstablishedProcedureAgent::new(dictionary, alternative_ai);
    /// assert_eq!(ai.select_hand(&state), Some(Point::new(0, 1)));
    /// ```
    pub fn new(dictionary: HashMap<(BoardSize, Disc, Board), Point>, alternative_agent: A) -> Self {
        Self {
            dictionary: Cow::Owned(dictionary),
            alternative_agent,
        }
    }

    /// 組み込む辞書ファイル
    const ESTABLISHED_HANDS_TOML: &str = include_str!("./data/established_hands.toml");

    /// キャッシュ済みの組み込み定石辞書への参照を取得する
    ///
    /// 初回呼び出し時のみ埋め込みTOMLをパースしてキャッシュし、以降は同じ参照を返す。
    ///
    /// # Returns
    ///
    /// * `&'static EstablishedDictionary` - 組み込み定石辞書への静的参照
    fn included_dictionary() -> &'static EstablishedDictionary {
        INCLUDED_DICTIONARY.get_or_init(|| {
            Self::load_dictionary_from_toml(Self::ESTABLISHED_HANDS_TOML)
                .expect("Failed to parse embedded established_hands.toml")
        })
    }

    /// 組み込み済みの辞書からEstablishedProcedureAgentを作成する
    ///
    /// # Arguments
    ///
    /// * `alternative_agent` - 定石に載っていない手のときに使うAI
    ///
    /// # Returns
    ///
    /// * `EstablishedProcedureAgent`
    ///
    /// # Examples
    ///
    /// ```rust
    /// use reversi::{BoardSize, GameState, Point};
    /// use reversi::ai::{AiAgent, RandomAgent, EstablishedProcedureAgent};
    ///
    /// let mut state = GameState::new(BoardSize::Size4);
    /// let alternative_ai = RandomAgent::new(0);
    /// let mut ai = EstablishedProcedureAgent::<RandomAgent>::from_included(alternative_ai);
    /// assert_eq!(ai.select_hand(&state), Some(Point::new(0, 1)));
    /// ```
    pub fn from_included(alternative_agent: A) -> Self {
        Self {
            dictionary: Cow::Borrowed(Self::included_dictionary()),
            alternative_agent,
        }
    }

    /// tomlファイル内の定石の一覧を読んで返す
    ///
    /// # Arguments
    ///
    /// * `toml_str` - 文字列として読み込んだtomlファイル
    ///
    /// # Returns
    ///
    /// * `Result<EstablishedDictionary, String>`
    fn load_dictionary_from_toml(toml_str: &str) -> Result<EstablishedDictionary, String> {
        let parsed: EstablishedFile = toml::from_str(toml_str).map_err(|e| e.to_string())?;

        let mut dictionary = HashMap::with_capacity(parsed.entries.len());
        for entry in parsed.entries {
            // 盤面
            let size = BoardSize::from_value(entry.size).unwrap();
            let turn = Disc::from_value(entry.turn).unwrap();
            let board = Board::from_vec(entry.board);
            // point
            let (row, col) = entry.hand;
            let hand = Point::new(row, col);
            dictionary.insert((size, turn, board), hand);
        }
        Ok(dictionary)
    }
}

/// Tomlファイルの形式
///
/// # Attributes
///
/// * `entries` - 定石のリスト
#[derive(Debug, Deserialize)]
struct EstablishedFile {
    #[serde(default)]
    entries: Vec<RawEstablishedEntry>,
}

/// 定石の内容
///
/// # Arguments
///
/// * `board` - 盤面
/// * `hand` - 次の手
#[derive(Debug, Deserialize)]
struct RawEstablishedEntry {
    size: usize,
    turn: i8,
    board: Vec<Vec<i8>>,
    hand: (usize, usize),
}

#[cfg(test)]
mod tests {
    use super::super::RandomAgent;
    use super::*;

    #[test]
    fn included_established_hands_toml_is_valid() {
        // 読み込めること
        let dict = EstablishedProcedureAgent::<RandomAgent>::load_dictionary_from_toml(
            EstablishedProcedureAgent::<RandomAgent>::ESTABLISHED_HANDS_TOML,
        )
        .unwrap();

        // 空ではないこと
        assert!(!dict.is_empty());

        // 有効な手だけが登録されていること
        for ((size, disc, mut board), point) in dict {
            if !board.put_disc(point, disc) {
                println!("size: {:?}", size);
                println!("turn: {:?}", disc);
                println!("board: ");
                println!("{:?}", board.to_numpy());
                println!("{:?}", point);
                panic!("invalid hand is included.");
            }
        }
    }

    #[test]
    fn from_included_reuses_cached_dictionary() {
        let first = EstablishedProcedureAgent::from_included(RandomAgent::new(0));
        let second = EstablishedProcedureAgent::from_included(RandomAgent::new(1));

        assert!(matches!(first.dictionary, Cow::Borrowed(_)));
        assert!(matches!(second.dictionary, Cow::Borrowed(_)));
        assert!(std::ptr::eq(
            first.dictionary.as_ref(),
            second.dictionary.as_ref()
        ));
    }

    #[test]
    fn from_included_returns_book_hand_and_falls_back() {
        let initial_state = GameState::new(BoardSize::Size4);
        let mut agent = EstablishedProcedureAgent::from_included(RandomAgent::new(0));
        assert_eq!(agent.select_hand(&initial_state), Some(Point::new(0, 1)));

        let mut fallback_state = GameState::new(BoardSize::Size4);
        fallback_state.board = Board::new(BoardSize::Size4, 0b0001_0000, 0b0010_0000);
        fallback_state.turn = Disc::Black;
        let expected = RandomAgent::new(0).select_hand(&fallback_state);
        assert_eq!(agent.select_hand(&fallback_state), expected);
    }

    #[test]
    fn new_uses_owned_dictionary() {
        let state = GameState::new(BoardSize::Size4);
        let dictionary = HashMap::from([(
            (BoardSize::Size4, Disc::Black, state.board.clone()),
            Point::new(1, 0),
        )]);
        let mut agent = EstablishedProcedureAgent::new(dictionary, RandomAgent::new(0));

        assert!(matches!(agent.dictionary, Cow::Owned(_)));
        assert_eq!(agent.select_hand(&state), Some(Point::new(1, 0)));
    }

    #[test]
    fn from_included_follows_solved_8x8_game_to_draw() {
        const RECORD: &str = "F5D6C3D3C4F4F6F3E6E7D7C5B6D8C6C7D2B5A5A6A7G5E3B4C8G6G4C2E8D1F7E2G3H4F1E1F2G1B1F8G8B3H3B2H5B7A3A4A1A2C1H2H1G2B8A8G7H8H7H6";
        let bytes = RECORD.as_bytes();
        assert_eq!(bytes.len(), 120);

        struct PanicAgent;
        impl AiAgent for PanicAgent {
            fn select_hand(&mut self, _state: &GameState) -> Option<Point> {
                panic!("expected move to be found in embedded opening book");
            }
        }

        let mut agent = EstablishedProcedureAgent::from_included(PanicAgent);
        let mut state = GameState::new(BoardSize::Size8);

        let (pairs, remainder) = bytes.as_chunks::<2>();
        assert!(remainder.is_empty());

        for (i, pair) in pairs.iter().enumerate() {
            let col = (pair[0] - b'A') as usize;
            let row = (pair[1] - b'1') as usize;
            let expected = Point::new(row, col);
            let actual = agent.select_hand(&state);
            assert_eq!(actual, Some(expected), "unexpected hand at move {}", i + 1);
            let passed = state.put_disc(expected).unwrap();
            if i < 59 {
                assert!(!passed, "unexpected pass after move {}", i + 1);
            }
        }

        assert!(state.is_game_over());
        assert_eq!(state.board.n_black(), 32);
        assert_eq!(state.board.n_white(), 32);
        assert_eq!(state.get_winner(), None);
    }
}
