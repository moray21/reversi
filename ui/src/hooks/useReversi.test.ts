import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { IReversiBackend } from '../services/backend';
import type { GameStateDto } from '../types/reversi';
import { createMockState } from '../utils/reversi';
import { useReversi } from './useReversi';

const mockBackend: {
  init: ReturnType<typeof vi.fn<IReversiBackend['init']>>;
  newGame: ReturnType<typeof vi.fn<IReversiBackend['newGame']>>;
  putDisc: ReturnType<typeof vi.fn<IReversiBackend['putDisc']>>;
  undo: ReturnType<typeof vi.fn<IReversiBackend['undo']>>;
  putByAi: ReturnType<typeof vi.fn<IReversiBackend['putByAi']>>;
  getHistory: ReturnType<typeof vi.fn<IReversiBackend['getHistory']>>;
  forkAt: ReturnType<typeof vi.fn<IReversiBackend['forkAt']>>;
  resetToMain: ReturnType<typeof vi.fn<IReversiBackend['resetToMain']>>;
} = {
  init: vi.fn<IReversiBackend['init']>(),
  newGame: vi.fn<IReversiBackend['newGame']>(),
  putDisc: vi.fn<IReversiBackend['putDisc']>(),
  undo: vi.fn<IReversiBackend['undo']>(),
  putByAi: vi.fn<IReversiBackend['putByAi']>(),
  getHistory: vi.fn<IReversiBackend['getHistory']>(),
  forkAt: vi.fn<IReversiBackend['forkAt']>(),
  resetToMain: vi.fn<IReversiBackend['resetToMain']>(),
};

vi.mock('../services/backend', () => ({
  createBackend: () => mockBackend,
}));

function makeWhiteTurnState(overrides: Partial<GameStateDto> = {}): GameStateDto {
  return {
    ...createMockState(8),
    turn: -1,
    n_black: 4,
    n_white: 1,
    ...overrides,
  };
}

describe('useReversi', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) =>
      window.setTimeout(() => cb(performance.now()), 0)
    );
    mockBackend.init.mockResolvedValue(undefined);
    mockBackend.newGame.mockImplementation(async (size) => createMockState(size));
    mockBackend.putDisc.mockResolvedValue(makeWhiteTurnState());
    mockBackend.undo.mockResolvedValue(createMockState(8));
    mockBackend.putByAi.mockResolvedValue(makeWhiteTurnState());
    mockBackend.getHistory.mockResolvedValue([createMockState(8), makeWhiteTurnState()]);
    mockBackend.forkAt.mockResolvedValue(createMockState(8));
    mockBackend.resetToMain.mockResolvedValue(1);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
    vi.clearAllMocks();
  });

  it('初回マウント時に backend.init を呼び出す', async () => {
    renderHook(() => useReversi());
    await act(async () => {
      await Promise.resolve();
    });

    expect(mockBackend.init).toHaveBeenCalledTimes(1);
  });

  it('startNewGame の override 設定が AI 先手 1 手目の putByAi に同期反映される', async () => {
    const { result } = renderHook(() => useReversi());
    await act(async () => {
      await Promise.resolve();
    });

    // デフォルトは gameMode='pve', playerColor=1, aiLevel='high'
    // 白番プレイヤー（AI 先手）かつ aiLevel='average' へ同時に切り替える
    await act(async () => {
      await result.current.startNewGame(8, 'pve', -1, 'average');
      await vi.runAllTimersAsync();
    });

    expect(result.current.gameMode).toBe('pve');
    expect(result.current.playerColor).toBe(-1);
    expect(result.current.aiLevel).toBe('average');
    expect(mockBackend.newGame).toHaveBeenCalledWith(8);
    expect(mockBackend.putByAi).toHaveBeenCalledTimes(1);
    expect(mockBackend.putByAi).toHaveBeenCalledWith('average');
  });

  it('PvP で合法手をクリックすると putDisc が呼ばれ盤面が更新される', async () => {
    const { result } = renderHook(() => useReversi());
    await act(async () => {
      await result.current.startNewGame(8, 'pvp', 1);
    });

    const nextState = makeWhiteTurnState();
    mockBackend.putDisc.mockResolvedValueOnce(nextState);

    await act(async () => {
      await result.current.handleCellClick(2, 3);
    });

    expect(mockBackend.putDisc).toHaveBeenCalledWith(2, 3);
    expect(result.current.gameState).toEqual(nextState);
    expect(mockBackend.putByAi).not.toHaveBeenCalled();
  });

  it('PvE でプレイヤー手番外または終局時は handleCellClick を無視する', async () => {
    const { result } = renderHook(() => useReversi());

    // 白番（プレイヤー）に対して黒番の局面を返すことで手番外状態を作る
    mockBackend.newGame.mockResolvedValueOnce(createMockState(8));
    // putByAi が終わっても黒番のままにする
    mockBackend.putByAi.mockResolvedValueOnce(createMockState(8));
    await act(async () => {
      await result.current.startNewGame(8, 'pve', -1, 'low');
    });
    // AI思考中でも手番外でもクリックは無視される
    await act(async () => {
      await result.current.handleCellClick(2, 3);
    });
    expect(mockBackend.putDisc).not.toHaveBeenCalled();

    // 終局局面を作ってクリック無効を確認
    await act(async () => {
      await result.current.startNewGame(8, 'pvp', 1);
      await vi.runAllTimersAsync();
    });
    mockBackend.putDisc.mockResolvedValueOnce(
      makeWhiteTurnState({ is_game_over: true, winner: 1 })
    );
    await act(async () => {
      await result.current.handleCellClick(2, 3);
    });
    mockBackend.putDisc.mockClear();

    await act(async () => {
      await result.current.handleCellClick(2, 4);
    });
    expect(mockBackend.putDisc).not.toHaveBeenCalled();
  });

  it('handleUndo は PvP で 1 回、PvE（非パス）で 2 回、パス時は 1 回 undo を呼ぶ', async () => {
    const { result } = renderHook(() => useReversi());

    // PvP: 1 回
    await act(async () => {
      await result.current.startNewGame(8, 'pvp', 1);
    });
    await act(async () => {
      await result.current.handleUndo();
    });
    expect(mockBackend.undo).toHaveBeenCalledTimes(1);
    expect(result.current.message).toBe('1手戻しました');

    // PvE（consecutive_passes !== 1）: 2 回
    mockBackend.undo.mockClear();
    await act(async () => {
      await result.current.startNewGame(8, 'pve', 1, 'high');
    });
    mockBackend.undo.mockResolvedValue(createMockState(8));
    await act(async () => {
      await result.current.handleUndo();
    });
    expect(mockBackend.undo).toHaveBeenCalledTimes(2);
    expect(result.current.message).toBe('2手戻しました');

    // PvE（consecutive_passes === 1）: 1 回
    mockBackend.undo.mockClear();
    mockBackend.undo.mockResolvedValueOnce(
      makeWhiteTurnState({ consecutive_passes: 1 })
    );
    await act(async () => {
      await result.current.handleUndo();
    });
    expect(mockBackend.undo).toHaveBeenCalledTimes(1);
    expect(result.current.message).toBe('1手戻しました');

    // undo 失敗時
    mockBackend.undo.mockRejectedValueOnce(new Error('empty'));
    await act(async () => {
      await result.current.handleUndo();
    });
    expect(result.current.message).toBe('これ以上戻れません');
  });

  it('感想戦モードの履歴移動・分岐・Undo・本譜復帰が動作する', async () => {
    const history = [
      createMockState(8),
      makeWhiteTurnState({ n_black: 4, n_white: 1 }),
      makeWhiteTurnState({ turn: 1, n_black: 3, n_white: 3 }),
    ];
    mockBackend.getHistory.mockResolvedValueOnce(history);
    mockBackend.forkAt.mockResolvedValueOnce(history[1]);
    const forkedAfterMove = makeWhiteTurnState({ turn: 1, n_black: 2, n_white: 4 });
    mockBackend.putDisc.mockResolvedValueOnce(forkedAfterMove);
    mockBackend.undo.mockResolvedValueOnce(history[1]);
    mockBackend.resetToMain.mockResolvedValueOnce(1);

    const { result } = renderHook(() => useReversi());
    await act(async () => {
      await result.current.enterReviewMode();
    });

    expect(result.current.historyList).toHaveLength(3);
    expect(result.current.reviewStep).toBe(2);
    expect(result.current.isForked).toBe(false);

    // 範囲外はクランプされる
    act(() => {
      result.current.goToReviewStep(99);
    });
    expect(result.current.reviewStep).toBe(2);
    act(() => {
      result.current.goToReviewStep(1);
    });
    expect(result.current.reviewStep).toBe(1);

    // 未分岐で合法手クリックすると forkAt -> putDisc が呼ばれ分岐状態になる
    const [r, c] = history[1].legal_points[0];
    await act(async () => {
      await result.current.handleReviewCellClick(r, c);
    });
    expect(mockBackend.forkAt).toHaveBeenCalledWith(1);
    expect(mockBackend.putDisc).toHaveBeenCalledWith(r, c);
    expect(result.current.isForked).toBe(true);
    expect(result.current.forkedStep).toBe(1);
    expect(result.current.currentReviewGameState).toEqual(forkedAfterMove);

    // 分岐中の Undo
    await act(async () => {
      await result.current.handleReviewUndo();
    });
    expect(mockBackend.undo).toHaveBeenCalledTimes(1);
    expect(result.current.currentReviewGameState).toEqual(history[1]);

    // 本譜復帰
    await act(async () => {
      await result.current.handleResetToReview();
    });
    expect(mockBackend.resetToMain).toHaveBeenCalledTimes(1);
    expect(result.current.isForked).toBe(false);
    expect(result.current.forkedStep).toBeNull();
    expect(result.current.reviewStep).toBe(1);
  });
});
