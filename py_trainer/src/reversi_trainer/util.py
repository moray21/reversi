"""ユーティリティメソッドを定義するモジュール"""

import time
from collections.abc import Generator
from contextlib import contextmanager

import numpy as np
import torch
from reversi_core import GameState


def game_state_to_tensor(game_state: GameState) -> torch.Tensor:
    """
    GameStateを3チャンネルのテンソルに変換して返す

    Args
    ----
    game_state : GameState
        ゲームの状態

    Returns
    -------
    torch.Tensor:
        テンソル (1, 3, size, size)
        size = {4, 6, 8}で、3channelは順に自分の石、相手の石、空きマスを1で表現
    """
    board = game_state.get_board_data()  # 1:黒, -1:白, 0:空
    turn = game_state.get_turn()  # 1 or -1
    return ary_to_tensor(board, turn)


def game_state_to_tensor_with_all_symmetries(game_state: GameState) -> torch.Tensor:
    """
    現状の盤面を含む等価な対称8盤面全てを3チャンネルのテンソルに変換して返す

    Args
    ----
    game_state : GameState
        ゲームの状態

    Returns
    -------
    torch.Tensor:
        テンソル (8, 3, size, size)
        size = {4, 6, 8}で、3channelは順に自分の石、相手の石、空きマスを1で表現
    """
    turn = game_state.get_turn()  # 1 or -1
    board = game_state.get_symmetry_board_data()  # 1:黒, -1:白, 0:空
    return ary_to_tensor(board, turn)


def ary_to_tensor(board: np.ndarray, turn: int) -> torch.Tensor:
    """
    2次元配列を3チャンネルのテンソルに変換して返す

    Parameters
    ----------
    board : np.ndarray
        行列 (size, size)
        黒は1、白は-1、空きマスを0で表現
    turn : int
        自分の手番の色 (1 or -1)

    Returns
    -------
    torch.Tensor:
        テンソル (1, 3, size, size)
        size = {4, 6, 8}で、3channelは順に自分の石、相手の石、空きマスを1で表現
    """
    shape = board.shape if board.ndim == 3 else (1, *board.shape)
    size = shape[-1]
    tensor = np.zeros((shape[0], 3, size, size), dtype=np.float32)

    tensor[:, 0, :, :] = (board == turn).astype(np.float32)  # 自分の石
    tensor[:, 1, :, :] = (board == -turn).astype(np.float32)  # 相手の石
    tensor[:, 2, :, :] = (board == 0).astype(np.float32)  # 空きマス

    return torch.tensor(tensor, dtype=torch.float32)


@contextmanager
def num_threads(n: int) -> Generator[None, None, None]:
    """
    行列演算時のスレッド数を制限する

    Parameters
    ----------
    n : int
        スレッド数

    Yields
    ------
    Generator[None, None, None]
    """
    prev = torch.get_num_threads()
    torch.set_num_threads(n)
    try:
        yield
    finally:
        torch.set_num_threads(prev)


@contextmanager
def count_elapsed() -> Generator[None, None, None]:
    """処理時間を計測する"""
    start = time.perf_counter()
    yield
    end = time.perf_counter()
    elapsed = end - start
    hours, rem = divmod(int(elapsed), 3600)
    minutes, seconds = divmod(rem, 60)

    print(f"elapsed time: {hours:02d}:{minutes:02d}:{seconds:02d}")
