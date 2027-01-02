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
  terminate: ReturnType<typeof vi.fn<NonNullable<IReversiBackend['terminate']>>>;
} = {
  init: vi.fn<IReversiBackend['init']>(),
  newGame: vi.fn<IReversiBackend['newGame']>(),
  putDisc: vi.fn<IReversiBackend['putDisc']>(),
  undo: vi.fn<IReversiBackend['undo']>(),
  putByAi: vi.fn<IReversiBackend['putByAi']>(),
  getHistory: vi.fn<IReversiBackend['getHistory']>(),
  forkAt: vi.fn<IReversiBackend['forkAt']>(),
  resetToMain: vi.fn<IReversiBackend['resetToMain']>(),
  terminate: vi.fn<NonNullable<IReversiBackend['terminate']>>(),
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
    vi.stubGlobal('cancelAnimationFrame', (id: number) =>
      window.clearTimeout(id)
    );
    mockBackend.init.mockResolvedValue(undefined);
    mockBackend.newGame.mockImplementation(async (size) => createMockState(size));
    mockBackend.putDisc.mockResolvedValue(makeWhiteTurnState());
    mockBackend.undo.mockResolvedValue(createMockState(8));
    mockBackend.putByAi.mockResolvedValue(makeWhiteTurnState());
    mockBackend.getHistory.mockResolvedValue([createMockState(8), makeWhiteTurnState()]);
    mockBackend.forkAt.mockResolvedValue(createMockState(8));
    mockBackend.resetToMain.mockResolvedValue(1);
    mockBackend.terminate.mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.useRealTimers();
    vi.resetAllMocks();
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

  describe('世代トークンによるレースコンディション防止', () => {
    function createDeferred<T>() {
      let resolve!: (value: T) => void;
      let reject!: (reason?: unknown) => void;
      const promise = new Promise<T>((res, rej) => {
        resolve = res;
        reject = rej;
      });
      return { promise, resolve, reject };
    }

    function makeFlippedState(overrides: Partial<GameStateDto> = {}): GameStateDto {
      const base = createMockState(8);
      const board = base.board.map((row) => [...row]);
      // 黒が (2, 3) に置き、(3, 3) の白石を黒に反転させる
      board[2][3] = 1;
      board[3][3] = 1;
      return {
        ...base,
        board,
        turn: -1,
        n_black: 4,
        n_white: 1,
        ...overrides,
      };
    }

    it('AI 思考中に startNewGame を呼ぶと古い putByAi 結果で新対局を上書きしない', async () => {
      const firstAi = createDeferred<GameStateDto>();
      const secondAi = createDeferred<GameStateDto>();
      const newGameState = createMockState(6);

      mockBackend.putByAi
        .mockReturnValueOnce(firstAi.promise)
        .mockReturnValueOnce(secondAi.promise);

      const { result } = renderHook(() => useReversi());
      await act(async () => {
        await result.current.startNewGame(8, 'pve', -1, 'high');
        await vi.advanceTimersByTimeAsync(150);
      });
      expect(mockBackend.putByAi).toHaveBeenCalledTimes(1);
      expect(result.current.isAiThinking).toBe(true);

      // 思考中に新しい 6x6 PvE（AI 先手）を開始する
      mockBackend.newGame.mockResolvedValueOnce(newGameState);
      await act(async () => {
        await result.current.startNewGame(6, 'pve', -1, 'low');
        await vi.advanceTimersByTimeAsync(150);
      });
      expect(mockBackend.putByAi).toHaveBeenCalledTimes(2);
      expect(result.current.isAiThinking).toBe(true);
      expect(result.current.gameState).toEqual(newGameState);

      // 古い 8x8 の putByAi が後から完了しても、盤面・isAiThinking・lastMove を上書きしない
      await act(async () => {
        firstAi.resolve(makeFlippedState({ is_game_over: true, winner: 1 }));
        await vi.advanceTimersByTimeAsync(1500);
      });
      expect(result.current.gameState).toEqual(newGameState);
      expect(result.current.isAiThinking).toBe(true);
      expect(result.current.lastMove).toBeNull();
      expect(result.current.showGameOver).toBe(false);

      // 新しい 6x6 の putByAi が完了したら通常どおり反映される
      const secondResult = {
        ...createMockState(6),
        turn: -1 as const,
      };
      await act(async () => {
        secondAi.resolve(secondResult);
        await vi.advanceTimersByTimeAsync(600);
      });
      expect(result.current.isAiThinking).toBe(false);
      expect(result.current.gameState).toEqual(secondResult);
    });

    it('AI 思考の 120ms 待機中に cancelPendingActions を呼ぶと putByAi を発行しない', async () => {
      const { result } = renderHook(() => useReversi());

      await act(async () => {
        await result.current.startNewGame(8, 'pve', -1, 'high');
      });
      expect(result.current.isAiThinking).toBe(true);

      // 120ms 経過前に画面遷移相当のキャンセルを実行する
      act(() => {
        result.current.cancelPendingActions();
      });

      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000);
      });
      expect(mockBackend.putByAi).not.toHaveBeenCalled();
      expect(result.current.isAiThinking).toBe(false);
      expect(result.current.message).toBe('');
    });

    it('反転アニメーション中に startNewGame を呼ぶと古い盤面・flippingDiscs・showGameOver を反映しない', async () => {
      const freshState = createMockState(4);
      const { result } = renderHook(() => useReversi());
      await act(async () => {
        await result.current.startNewGame(8, 'pvp', 1);
      });

      const flippedGameOver = makeFlippedState({ is_game_over: true, winner: 1 });
      mockBackend.putDisc.mockResolvedValueOnce(flippedGameOver);

      // putDisc を発行して第1段階アニメーション（300ms 待機）中に止める
      let clickPromise!: Promise<void>;
      await act(async () => {
        clickPromise = result.current.handleCellClick(2, 3);
        await Promise.resolve();
      });
      expect(result.current.isAnimatingMove).toBe(true);

      // アニメーション中に 4x4 新規対局を開始する
      mockBackend.newGame.mockResolvedValueOnce(freshState);
      await act(async () => {
        await result.current.startNewGame(4, 'pvp', 1);
        await vi.advanceTimersByTimeAsync(1000);
        await clickPromise;
      });

      expect(result.current.gameState).toEqual(freshState);
      expect(result.current.isAnimatingMove).toBe(false);
      expect(result.current.flippingDiscs.size).toBe(0);
      expect(result.current.lastMove).toBeNull();
      expect(result.current.showGameOver).toBe(false);
    });

    it('パスオーバーレイ演出中に cancelPendingActions を呼ぶと古い passInfo が再表示されない', async () => {
      const { result } = renderHook(() => useReversi());
      await act(async () => {
        await result.current.startNewGame(8, 'pvp', 1);
      });

      mockBackend.putDisc.mockResolvedValueOnce(
        makeWhiteTurnState({ consecutive_passes: 1 })
      );

      let clickPromise!: Promise<void>;
      await act(async () => {
        clickPromise = result.current.handleCellClick(2, 3);
        await Promise.resolve();
      });

      // 250ms 待機中にキャンセルを実行する
      act(() => {
        result.current.cancelPendingActions();
      });

      await act(async () => {
        await vi.advanceTimersByTimeAsync(2000);
        await clickPromise;
      });

      expect(result.current.passInfo).toEqual({ visible: false, text: '' });
    });

    it('startNewGame を連続呼び出しすると古い newGame の結果や isLoading=false が無視される', async () => {
      const firstNew = createDeferred<GameStateDto>();
      const secondNew = createDeferred<GameStateDto>();
      mockBackend.newGame
        .mockReturnValueOnce(firstNew.promise)
        .mockReturnValueOnce(secondNew.promise);

      const { result } = renderHook(() => useReversi());

      let p1!: Promise<void>;
      let p2!: Promise<void>;
      await act(async () => {
        p1 = result.current.startNewGame(4, 'pvp', 1);
        p2 = result.current.startNewGame(6, 'pvp', 1);
      });
      expect(result.current.isLoading).toBe(true);

      // 古い 4x4 の応答が先に返っても isLoading は true のまま
      await act(async () => {
        firstNew.resolve(createMockState(4));
        await p1;
      });
      expect(result.current.isLoading).toBe(true);
      expect(result.current.gameState.size).toBe(8);

      // 新しい 6x6 の応答が返った時点で反映され isLoading が false になる
      const expected = createMockState(6);
      await act(async () => {
        secondNew.resolve(expected);
        await p2;
      });
      expect(result.current.isLoading).toBe(false);
      expect(result.current.gameState).toEqual(expected);
    });

    it('AI 思考中に enterReviewMode や startNewGame を呼ぶと古い handleManualAiMove・handleUndo の結果が無視される', async () => {
      const manualAi = createDeferred<GameStateDto>();
      const undoDeferred = createDeferred<GameStateDto>();
      const history = [createMockState(8), makeWhiteTurnState()];
      const { result } = renderHook(() => useReversi());

      await act(async () => {
        await result.current.startNewGame(8, 'pve', 1, 'high');
      });

      // handleManualAiMove 思考中に enterReviewMode を呼ぶ
      mockBackend.putByAi.mockReturnValueOnce(manualAi.promise);
      mockBackend.getHistory.mockResolvedValueOnce(history);
      let manualPromise!: Promise<void>;
      await act(async () => {
        manualPromise = result.current.handleManualAiMove();
        await vi.advanceTimersByTimeAsync(100);
      });
      expect(result.current.isAiThinking).toBe(true);

      await act(async () => {
        await result.current.enterReviewMode();
      });
      expect(result.current.isAiThinking).toBe(false);
      expect(result.current.historyList).toEqual(history);

      await act(async () => {
        manualAi.resolve(makeFlippedState());
        await vi.advanceTimersByTimeAsync(1000);
        await manualPromise;
      });
      expect(result.current.isAiThinking).toBe(false);
      expect(result.current.gameState).toEqual(createMockState(8));

      // handleUndo 待機中に startNewGame を呼ぶ
      const freshState = createMockState(6);
      mockBackend.undo.mockReturnValueOnce(undoDeferred.promise);
      let undoPromise!: Promise<void>;
      await act(async () => {
        undoPromise = result.current.handleUndo();
      });

      mockBackend.newGame.mockResolvedValueOnce(freshState);
      await act(async () => {
        await result.current.startNewGame(6, 'pvp', 1);
      });

      await act(async () => {
        undoDeferred.resolve(makeFlippedState());
        await undoPromise;
      });
      expect(result.current.gameState).toEqual(freshState);
    });
  });

  describe('アンマウント・タイマークリーンアップと初期化失敗処理', () => {
    it('アンマウント時に backend.terminate と進行中タイマーがクリアされる', async () => {
      const { result, unmount } = renderHook(() => useReversi());
      await act(async () => {
        await result.current.startNewGame(8, 'pve', -1, 'high');
      });
      // AI 待機用の rAF/setTimeout が残っていることを確認
      expect(vi.getTimerCount()).toBeGreaterThan(0);

      unmount();

      expect(mockBackend.terminate).toHaveBeenCalledTimes(1);
      expect(vi.getTimerCount()).toBe(0);
      expect(mockBackend.putByAi).not.toHaveBeenCalled();
    });

    it('cancelPendingActions 呼び出し時にアニメーション・AI 待機タイマーが即時破棄される', async () => {
      const { result } = renderHook(() => useReversi());
      await act(async () => {
        await result.current.startNewGame(8, 'pve', -1, 'high');
      });
      expect(vi.getTimerCount()).toBeGreaterThan(0);

      act(() => {
        result.current.cancelPendingActions();
      });

      expect(vi.getTimerCount()).toBe(0);
      expect(mockBackend.putByAi).not.toHaveBeenCalled();
    });

    it('マウント時の backend.init 失敗を捕捉して未処理 Rejection を出さない', async () => {
      const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {});
      mockBackend.init.mockRejectedValueOnce(new Error('network error'));

      renderHook(() => useReversi());
      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
      });

      expect(warnSpy).toHaveBeenCalledWith(
        'Backend initialization failed:',
        expect.any(Error)
      );
    });
  });
});
