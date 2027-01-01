import { useState, useEffect, useRef, useCallback } from 'react';
import type {
  BoardSize,
  GameMode,
  DiscColor,
  AILevel,
  GameStateDto,
  FlippingDiscInfo,
} from '../types/reversi';
import { createBackend, type IReversiBackend } from '../services/backend';
import {
  createMockState,
  cloneBoard,
  detectBoardChanges,
} from '../utils/reversi';

/**
 * リバーシのゲーム進行・ルール・AI・アニメーション制御を管理するカスタムフック
 */
export function useReversi() {
  const backendRef = useRef<IReversiBackend | null>(null);
  const getBackend = (): IReversiBackend => {
    if (!backendRef.current) {
      backendRef.current = createBackend();
    }
    return backendRef.current;
  };

  // ゲーム設定ステート
  const [currentSize, setCurrentSize] = useState<BoardSize>(8);
  const [gameMode, setGameMode] = useState<GameMode>('pve');
  const [playerColor, setPlayerColor] = useState<DiscColor>(1);
  const [aiLevel, setAiLevel] = useState<AILevel>('high');

  // 進行・盤面ステート
  const [gameState, setGameState] = useState<GameStateDto>(() =>
    createMockState(8)
  );
  const [isAiThinking, setIsAiThinking] = useState<boolean>(false);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isAnimatingMove, setIsAnimatingMove] = useState<boolean>(false);
  const [lastMove, setLastMove] = useState<[number, number] | null>(null);
  const [flippingDiscs, setFlippingDiscs] = useState<
    Map<string, FlippingDiscInfo>
  >(new Map());

  // UI・通知ステート
  const [message, setMessage] = useState<string>('');
  const [passInfo, setPassInfo] = useState<{ visible: boolean; text: string }>({
    visible: false,
    text: '',
  });
  const [showGameOver, setShowGameOver] = useState<boolean>(false);
  const messageTimerRef = useRef<number | null>(null);

  // 感想戦ステート
  const [historyList, setHistoryList] = useState<GameStateDto[]>([]);
  const [reviewStep, setReviewStep] = useState<number>(0);
  const [isForked, setIsForked] = useState<boolean>(false);
  const [forkedStep, setForkedStep] = useState<number | null>(null);

  // 非同期処理ループで常に最新の状態を参照するためのRef
  const stateRef = useRef({
    currentSize,
    gameMode,
    playerColor,
    aiLevel,
    gameState,
    isAiThinking,
  });

  useEffect(() => {
    stateRef.current = {
      currentSize,
      gameMode,
      playerColor,
      aiLevel,
      gameState,
      isAiThinking,
    };
  }, [currentSize, gameMode, playerColor, aiLevel, gameState, isAiThinking]);

  // 進行中の非同期処理を無効化するための世代トークンとタイマー管理
  const generationRef = useRef<number>(0);
  const pendingTimersRef = useRef<Set<() => void>>(new Set());

  const clearPendingTimers = useCallback(() => {
    const cancellers = Array.from(pendingTimersRef.current);
    pendingTimersRef.current.clear();
    cancellers.forEach((cancel) => cancel());
  }, []);

  const waitMs = useCallback((ms: number): Promise<boolean> => {
    return new Promise((resolve) => {
      const cancel = () => {
        window.clearTimeout(timerId);
        pendingTimersRef.current.delete(cancel);
        resolve(false);
      };
      const timerId = window.setTimeout(() => {
        pendingTimersRef.current.delete(cancel);
        resolve(true);
      }, ms);
      pendingTimersRef.current.add(cancel);
    });
  }, []);

  const waitFrameThenMs = useCallback((ms: number): Promise<boolean> => {
    return new Promise((resolve) => {
      let frameId: number | null = null;
      let timerId: number | null = null;
      let cancelled = false;

      const cancel = () => {
        cancelled = true;
        if (frameId !== null) {
          cancelAnimationFrame(frameId);
          frameId = null;
        }
        if (timerId !== null) {
          window.clearTimeout(timerId);
          timerId = null;
        }
        pendingTimersRef.current.delete(cancel);
        resolve(false);
      };

      pendingTimersRef.current.add(cancel);
      frameId = requestAnimationFrame(() => {
        frameId = null;
        if (cancelled) return;
        timerId = window.setTimeout(() => {
          timerId = null;
          pendingTimersRef.current.delete(cancel);
          resolve(true);
        }, ms);
      });
    });
  }, []);

  const clearMessageTimer = useCallback(() => {
    if (messageTimerRef.current !== null) {
      window.clearTimeout(messageTimerRef.current);
      messageTimerRef.current = null;
    }
  }, []);

  const nextGeneration = useCallback(() => {
    generationRef.current += 1;
    clearPendingTimers();
    return generationRef.current;
  }, [clearPendingTimers]);

  const isStaleGeneration = useCallback((gen: number) => {
    return generationRef.current !== gen;
  }, []);

  const resetTransientState = useCallback(() => {
    setIsAiThinking(false);
    stateRef.current.isAiThinking = false;
    setIsAnimatingMove(false);
    setFlippingDiscs(new Map());
    setPassInfo({ visible: false, text: '' });
    setShowGameOver(false);
  }, []);

  // トーストメッセージ表示
  const showToastMessage = useCallback(
    (text: string, autoClear = true) => {
      clearMessageTimer();
      setMessage(text);
      if (text && autoClear) {
        messageTimerRef.current = window.setTimeout(() => {
          setMessage('');
          messageTimerRef.current = null;
        }, 3500);
      }
    },
    [clearMessageTimer]
  );

  // 進行中の非同期処理・一時演出を無効化して初期化する
  const cancelPendingActions = useCallback(() => {
    nextGeneration();
    resetTransientState();
    setIsLoading(false);
    showToastMessage('', true);
  }, [nextGeneration, resetTransientState, showToastMessage]);

  // パスオーバーレイ演出
  const triggerPassOverlay = useCallback(
    async (
      passedColor: DiscColor,
      mode: GameMode,
      pColor: DiscColor,
      gen: number = generationRef.current
    ): Promise<boolean> => {
      if (isStaleGeneration(gen)) return false;

      const colorStr = passedColor === 1 ? '黒' : '白';
      let roleStr = '';
      if (mode === 'pvp') {
        roleStr = passedColor === pColor ? '（Player1）' : '（Player2）';
      } else if (mode === 'pve') {
        roleStr = passedColor === pColor ? '（あなた）' : '（AI）';
      }
      const stoneEmoji = passedColor === 1 ? '⚫' : '⚪';
      const passText = `${stoneEmoji} ${colorStr}${roleStr}は打てる場所がないためパスします`;

      showToastMessage(`${stoneEmoji} ${colorStr}${roleStr}がパスしました`, true);
      const waitedShow = await waitMs(250);
      if (!waitedShow || isStaleGeneration(gen)) return false;

      setPassInfo({ visible: true, text: passText });
      const waitedHide = await waitMs(1200);
      if (!waitedHide || isStaleGeneration(gen)) return false;

      setPassInfo({ visible: false, text: '' });
      return true;
    },
    [isStaleGeneration, showToastMessage, waitMs]
  );

  // 盤面更新と石の反転アニメーション適用
  const applyNewStateWithAnimation = useCallback(
    async (
      nextState: GameStateDto,
      prevBoardSnapshot: number[][] | null,
      suppressGameOverModal = false,
      gen: number = generationRef.current
    ): Promise<boolean> => {
      if (isStaleGeneration(gen)) return false;

      const { placed, flippedSet } = detectBoardChanges(
        prevBoardSnapshot,
        nextState.board
      );
      if (placed) {
        setLastMove(placed);
      }

      if (prevBoardSnapshot && flippedSet.size > 0) {
        setIsAnimatingMove(true);

        // 第1段階: 置いた石のみ反映し、挟まれた石は元の色で待機
        const intermediateBoard = cloneBoard(prevBoardSnapshot);
        if (placed) {
          intermediateBoard[placed[0]][placed[1]] =
            nextState.board[placed[0]][placed[1]];
        }

        const intermediateState: GameStateDto = {
          ...nextState,
          board: intermediateBoard,
          legal_points: [],
        };

        setFlippingDiscs(new Map());
        setGameState(intermediateState);
        stateRef.current.gameState = nextState;

        const waitedFirst = await waitMs(300);
        if (!waitedFirst || isStaleGeneration(gen)) return false;

        // 第2段階: 反転アニメーションを開始
        const flipMap = new Map<string, FlippingDiscInfo>();
        flippedSet.forEach((key) => {
          const [rStr, cStr] = key.split(',');
          const r = Number(rStr);
          const c = Number(cStr);
          flipMap.set(key, {
            fromColor: prevBoardSnapshot[r][c] as DiscColor,
            toColor: nextState.board[r][c] as DiscColor,
          });
        });

        setFlippingDiscs(flipMap);
        setGameState(nextState);

        const waitedSecond = await waitMs(550);
        if (!waitedSecond || isStaleGeneration(gen)) return false;

        setFlippingDiscs(new Map());
        setIsAnimatingMove(false);
      } else {
        setFlippingDiscs(new Map());
        setGameState(nextState);
        stateRef.current.gameState = nextState;
      }

      if (nextState.is_game_over && !suppressGameOverModal) {
        setShowGameOver(true);
      }
      return true;
    },
    [isStaleGeneration, waitMs]
  );

  // AIの自動着手ループ（連続パス時も継続）
  const runAiTurnLoop = useCallback(
    async (gen: number = generationRef.current) => {
      if (isStaleGeneration(gen) || stateRef.current.isAiThinking) return;
      const backend = getBackend();
      if (!backend) return;

      try {
        while (
          !isStaleGeneration(gen) &&
          stateRef.current.gameMode === 'pve' &&
          !stateRef.current.gameState.is_game_over &&
          stateRef.current.gameState.turn !== stateRef.current.playerColor
        ) {
          setIsAiThinking(true);
          stateRef.current.isAiThinking = true;

          const aiColorName =
            stateRef.current.gameState.turn === 1 ? '黒' : '白';
          showToastMessage(
            `🤖 AI (${aiColorName}) が次の手を計算しています...`,
            false
          );

          const waitedFrame = await waitFrameThenMs(120);
          if (!waitedFrame || isStaleGeneration(gen)) return;

          const prevSnap = cloneBoard(stateRef.current.gameState.board);

          const minThinkMs = 500;
          const startTime = performance.now();
          const res = await backend.putByAi(stateRef.current.aiLevel);
          if (isStaleGeneration(gen)) return;

          const elapsed = performance.now() - startTime;
          if (elapsed < minThinkMs) {
            const waitedThink = await waitMs(minThinkMs - elapsed);
            if (!waitedThink || isStaleGeneration(gen)) return;
          }

          setIsAiThinking(false);
          stateRef.current.isAiThinking = false;
          showToastMessage('', true);

          const applied = await applyNewStateWithAnimation(
            res,
            prevSnap,
            false,
            gen
          );
          if (!applied || isStaleGeneration(gen)) return;

          if (res.consecutive_passes === 1 && !res.is_game_over) {
            const passedColor = (-res.turn) as DiscColor;
            const completed = await triggerPassOverlay(
              passedColor,
              stateRef.current.gameMode,
              stateRef.current.playerColor,
              gen
            );
            if (!completed || isStaleGeneration(gen)) return;
          }
        }
      } catch (e) {
        if (isStaleGeneration(gen)) return;
        setIsAiThinking(false);
        stateRef.current.isAiThinking = false;
        showToastMessage(String(e), true);
      }
    },
    [
      applyNewStateWithAnimation,
      isStaleGeneration,
      showToastMessage,
      triggerPassOverlay,
      waitFrameThenMs,
      waitMs,
    ]
  );

  // 新規ゲームの開始
  const startNewGame = useCallback(
    async (
      size: BoardSize = stateRef.current.currentSize,
      overrideMode?: GameMode,
      overridePlayerColor?: DiscColor,
      overrideAiLevel?: AILevel
    ) => {
      const backend = getBackend();
      if (!backend) return;

      const gen = nextGeneration();
      const activeMode = overrideMode ?? stateRef.current.gameMode;
      const activePlayerColor =
        overridePlayerColor ?? stateRef.current.playerColor;
      const activeAiLevel = overrideAiLevel ?? stateRef.current.aiLevel;

      setCurrentSize(size);
      if (overrideMode) setGameMode(overrideMode);
      if (overridePlayerColor) setPlayerColor(overridePlayerColor);
      if (overrideAiLevel) setAiLevel(overrideAiLevel);

      stateRef.current.currentSize = size;
      stateRef.current.gameMode = activeMode;
      stateRef.current.playerColor = activePlayerColor;
      stateRef.current.aiLevel = activeAiLevel;

      resetTransientState();
      setLastMove(null);
      showToastMessage('', true);

      try {
        setIsLoading(true);
        const res = await backend.newGame(size);
        if (isStaleGeneration(gen)) return;

        setGameState(res);
        stateRef.current.gameState = res;
        showToastMessage(`${size}x${size} の新規ゲームを開始しました`, true);

        if (
          activeMode === 'pve' &&
          !res.is_game_over &&
          res.turn !== activePlayerColor
        ) {
          setIsLoading(false);
          void runAiTurnLoop(gen);
        }
      } catch (e) {
        if (isStaleGeneration(gen)) return;
        showToastMessage(String(e), true);
      } finally {
        if (!isStaleGeneration(gen)) {
          setIsLoading(false);
        }
      }
    },
    [
      isStaleGeneration,
      nextGeneration,
      resetTransientState,
      runAiTurnLoop,
      showToastMessage,
    ]
  );

  // マスクリック時の着手処理
  const handleCellClick = async (row: number, col: number) => {
    if (isAiThinking || isAnimatingMove || gameState.is_game_over) return;
    if (gameMode === 'pve' && gameState.turn !== playerColor) return;

    const backend = getBackend();
    if (!backend) return;

    const gen = nextGeneration();
    setPassInfo({ visible: false, text: '' });

    try {
      const prevSnap = cloneBoard(gameState.board);
      const res = await backend.putDisc(row, col);
      if (isStaleGeneration(gen)) return;

      const applied = await applyNewStateWithAnimation(
        res,
        prevSnap,
        false,
        gen
      );
      if (!applied || isStaleGeneration(gen)) return;

      if (res.consecutive_passes === 1 && !res.is_game_over) {
        const passedColor = (-res.turn) as DiscColor;
        const completed = await triggerPassOverlay(
          passedColor,
          gameMode,
          playerColor,
          gen
        );
        if (!completed || isStaleGeneration(gen)) return;
      }

      if (gameMode === 'pve' && !res.is_game_over && res.turn !== playerColor) {
        await runAiTurnLoop(gen);
      }
    } catch (e) {
      if (isStaleGeneration(gen)) return;
      showToastMessage(String(e), true);
    }
  };

  // 1手戻る（Undo）処理
  const handleUndo = async () => {
    if (isAiThinking || isAnimatingMove) return;
    const backend = getBackend();
    if (!backend) return;

    const gen = nextGeneration();
    setPassInfo({ visible: false, text: '' });

    try {
      let res = await backend.undo();
      if (isStaleGeneration(gen)) return;

      if (gameMode === 'pve' && res.consecutive_passes !== 1) {
        try {
          const res2 = await backend.undo();
          if (isStaleGeneration(gen)) return;
          if (res2) res = res2;
        } catch {
          if (isStaleGeneration(gen)) return;
          // 1手しか履歴がない場合は1手戻しで確定
        }
        showToastMessage('2手戻しました', true);
      } else {
        showToastMessage('1手戻しました', true);
      }

      setLastMove(null);
      setFlippingDiscs(new Map());
      setShowGameOver(false);
      setGameState(res);
      stateRef.current.gameState = res;
    } catch {
      if (isStaleGeneration(gen)) return;
      showToastMessage('これ以上戻れません', true);
    }
  };

  // 手動でAIに1手打たせる（Let AI Play）処理
  const handleManualAiMove = async () => {
    if (isAiThinking || isAnimatingMove || gameState.is_game_over) return;
    const backend = getBackend();
    if (!backend) return;

    const gen = nextGeneration();
    setPassInfo({ visible: false, text: '' });

    try {
      setIsAiThinking(true);
      stateRef.current.isAiThinking = true;
      const colorName = gameState.turn === 1 ? '黒' : '白';
      showToastMessage(`🤖 AI (${colorName}) が次の手を計算しています...`, false);

      const waitedFrame = await waitFrameThenMs(80);
      if (!waitedFrame || isStaleGeneration(gen)) return;

      const prevSnap = cloneBoard(gameState.board);

      const minThinkMs = 500;
      const startTime = performance.now();
      const res = await backend.putByAi('high');  // 常に最強で補助
      if (isStaleGeneration(gen)) return;

      const elapsed = performance.now() - startTime;
      if (elapsed < minThinkMs) {
        const waitedThink = await waitMs(minThinkMs - elapsed);
        if (!waitedThink || isStaleGeneration(gen)) return;
      }

      setIsAiThinking(false);
      stateRef.current.isAiThinking = false;
      showToastMessage('', true);

      const applied = await applyNewStateWithAnimation(
        res,
        prevSnap,
        false,
        gen
      );
      if (!applied || isStaleGeneration(gen)) return;

      if (res.consecutive_passes === 1 && !res.is_game_over) {
        const passedColor = (-res.turn) as DiscColor;
        const completed = await triggerPassOverlay(
          passedColor,
          gameMode,
          playerColor,
          gen
        );
        if (!completed || isStaleGeneration(gen)) return;
      }

      void runAiTurnLoop(gen);
    } catch (e) {
      if (isStaleGeneration(gen)) return;
      setIsAiThinking(false);
      stateRef.current.isAiThinking = false;
      showToastMessage(String(e), true);
    }
  };

  // 感想戦モードへの移行
  const enterReviewMode = useCallback(async () => {
    const backend = getBackend();
    if (!backend) return;

    const gen = nextGeneration();
    resetTransientState();
    setLastMove(null);
    showToastMessage('', true);

    try {
      setIsLoading(true);
      const history = await backend.getHistory();
      if (isStaleGeneration(gen)) return;

      setHistoryList(history);
      const lastIndex = history.length > 0 ? history.length - 1 : 0;
      setReviewStep(lastIndex);
      setIsForked(false);
      setForkedStep(null);
      setLastMove(null);
      setFlippingDiscs(new Map());
      setShowGameOver(false);
    } catch (e) {
      if (isStaleGeneration(gen)) return;
      showToastMessage(String(e), true);
    } finally {
      if (!isStaleGeneration(gen)) {
        setIsLoading(false);
      }
    }
  }, [
    isStaleGeneration,
    nextGeneration,
    resetTransientState,
    showToastMessage,
  ]);

  // 感想戦での手数移動（未分岐時のみ）
  const goToReviewStep = useCallback(
    (step: number) => {
      if (isForked || isAiThinking || isAnimatingMove) return;
      nextGeneration();
      setPassInfo({ visible: false, text: '' });
      const clamped = Math.max(0, Math.min(step, historyList.length - 1));
      setReviewStep(clamped);
      setLastMove(null);
      setFlippingDiscs(new Map());
    },
    [
      isForked,
      isAiThinking,
      isAnimatingMove,
      historyList.length,
      nextGeneration,
    ]
  );

  // 感想戦でのマスクリック処理（分岐開始または分岐中の一手）
  const handleReviewCellClick = useCallback(
    async (row: number, col: number) => {
      if (stateRef.current.isAiThinking || isAiThinking || isAnimatingMove) return;
      const backend = getBackend();
      if (!backend) return;

      const targetState = isForked
        ? gameState
        : (historyList[reviewStep] ?? gameState);
      if (targetState.is_game_over) return;
      const isLegal = (targetState.legal_points || []).some(
        ([r, c]) => r === row && c === col
      );
      if (!isLegal) return;

      const gen = nextGeneration();
      setPassInfo({ visible: false, text: '' });

      try {
        let prevSnap: number[][];
        if (!isForked) {
          setIsLoading(true);
          const forkedState = await backend.forkAt(reviewStep);
          if (isStaleGeneration(gen)) return;

          setGameState(forkedState);
          stateRef.current.gameState = forkedState;
          setIsForked(true);
          setForkedStep(reviewStep);
          setLastMove(null);
          prevSnap = cloneBoard(forkedState.board);
        } else {
          prevSnap = cloneBoard(gameState.board);
        }

        const res = await backend.putDisc(row, col);
        if (isStaleGeneration(gen)) return;

        if (!isForked) {
          setIsLoading(false);
        }
        const applied = await applyNewStateWithAnimation(
          res,
          prevSnap,
          true,
          gen
        );
        if (!applied || isStaleGeneration(gen)) return;

        if (res.consecutive_passes === 1 && !res.is_game_over) {
          const passedColor = (-res.turn) as DiscColor;
          await triggerPassOverlay(passedColor, 'pvp', 1, gen);
        }
      } catch (e) {
        if (isStaleGeneration(gen)) return;
        showToastMessage(String(e), true);
      } finally {
        if (!isStaleGeneration(gen)) {
          setIsLoading(false);
        }
      }
    },
    [
      isAiThinking,
      isAnimatingMove,
      isForked,
      historyList,
      reviewStep,
      gameState,
      isStaleGeneration,
      nextGeneration,
      applyNewStateWithAnimation,
      triggerPassOverlay,
      showToastMessage,
    ]
  );

  // 感想戦でのAI着手処理（分岐開始または分岐中の一手）
  const handleReviewAiMove = useCallback(async () => {
    if (stateRef.current.isAiThinking || isAiThinking || isAnimatingMove) return;
    const backend = getBackend();
    if (!backend) return;

    const targetState = isForked
      ? gameState
      : (historyList[reviewStep] ?? gameState);
    if (targetState.is_game_over || !targetState.legal_points?.length) return;

    const gen = nextGeneration();
    setPassInfo({ visible: false, text: '' });

    try {
      setIsAiThinking(true);
      stateRef.current.isAiThinking = true;
      const colorName = targetState.turn === 1 ? '黒' : '白';
      showToastMessage(`🤖 AI (${colorName}) が次の手を計算しています...`, false);

      const waitedFrame = await waitFrameThenMs(80);
      if (!waitedFrame || isStaleGeneration(gen)) return;

      let prevSnap: number[][];
      if (!isForked) {
        const forkedState = await backend.forkAt(reviewStep);
        if (isStaleGeneration(gen)) return;

        setGameState(forkedState);
        stateRef.current.gameState = forkedState;
        setIsForked(true);
        setForkedStep(reviewStep);
        setLastMove(null);
        prevSnap = cloneBoard(forkedState.board);
      } else {
        prevSnap = cloneBoard(gameState.board);
      }

      const minThinkMs = 400;
      const startTime = performance.now();
      const res = await backend.putByAi('high');
      if (isStaleGeneration(gen)) return;

      const elapsed = performance.now() - startTime;
      if (elapsed < minThinkMs) {
        const waitedThink = await waitMs(minThinkMs - elapsed);
        if (!waitedThink || isStaleGeneration(gen)) return;
      }

      setIsAiThinking(false);
      stateRef.current.isAiThinking = false;
      showToastMessage('', true);

      const applied = await applyNewStateWithAnimation(
        res,
        prevSnap,
        true,
        gen
      );
      if (!applied || isStaleGeneration(gen)) return;

      if (res.consecutive_passes === 1 && !res.is_game_over) {
        const passedColor = (-res.turn) as DiscColor;
        await triggerPassOverlay(passedColor, 'pvp', 1, gen);
      }
    } catch (e) {
      if (isStaleGeneration(gen)) return;
      setIsAiThinking(false);
      stateRef.current.isAiThinking = false;
      showToastMessage(String(e), true);
    }
  }, [
    isAiThinking,
    isAnimatingMove,
    isForked,
    historyList,
    reviewStep,
    gameState,
    isStaleGeneration,
    nextGeneration,
    showToastMessage,
    applyNewStateWithAnimation,
    triggerPassOverlay,
    waitFrameThenMs,
    waitMs,
  ]);

  // 感想戦での1手戻る（Undo）処理
  const handleReviewUndo = useCallback(async () => {
    if (!isForked || isAiThinking || isAnimatingMove) return;
    const backend = getBackend();
    if (!backend) return;

    const gen = nextGeneration();
    setPassInfo({ visible: false, text: '' });

    try {
      const res = await backend.undo();
      if (isStaleGeneration(gen)) return;

      setLastMove(null);
      setFlippingDiscs(new Map());
      setGameState(res);
      stateRef.current.gameState = res;
      showToastMessage('1手戻しました', true);
    } catch {
      if (isStaleGeneration(gen)) return;
      showToastMessage('分岐起点局面です（これ以上戻れません）', true);
    }
  }, [
    isForked,
    isAiThinking,
    isAnimatingMove,
    isStaleGeneration,
    nextGeneration,
    showToastMessage,
  ]);

  // 分岐シミュレーションから本譜へ戻る（Reset to Main）
  const handleResetToReview = useCallback(async () => {
    if (!isForked || isAiThinking || isAnimatingMove) return;
    const backend = getBackend();
    if (!backend) return;

    const gen = nextGeneration();
    setPassInfo({ visible: false, text: '' });

    try {
      setIsLoading(true);
      const resetStep = await backend.resetToMain();
      if (isStaleGeneration(gen)) return;

      setIsForked(false);
      setForkedStep(null);
      setReviewStep(resetStep);
      setLastMove(null);
      setFlippingDiscs(new Map());
      showToastMessage(`本譜（${resetStep}手目）に戻りました`, true);
    } catch (e) {
      if (isStaleGeneration(gen)) return;
      showToastMessage(String(e), true);
    } finally {
      if (!isStaleGeneration(gen)) {
        setIsLoading(false);
      }
    }
  }, [
    isForked,
    isAiThinking,
    isAnimatingMove,
    isStaleGeneration,
    nextGeneration,
    showToastMessage,
  ]);

  // 感想戦で現在表示すべき局面
  const currentReviewGameState = isForked
    ? gameState
    : (historyList[reviewStep] ?? gameState);

  // 感想戦で現在表示すべき着手位置
  const currentReviewLastMove = isForked
    ? lastMove
    : reviewStep > 0 && historyList[reviewStep - 1] && historyList[reviewStep]
      ? detectBoardChanges(
        historyList[reviewStep - 1].board,
        historyList[reviewStep].board
      ).placed
      : null;

  // 初回マウント時のバックエンド初期化とアンマウント時のクリーンアップ
  useEffect(() => {
    let disposed = false;
    const backend = getBackend();
    (async () => {
      try {
        await backend?.init();
      } catch (e) {
        if (!disposed) {
          console.warn('Backend initialization failed:', e);
        }
      }
    })();

    return () => {
      disposed = true;
      nextGeneration();
      clearMessageTimer();
      backend?.terminate?.();
    };
  }, [clearMessageTimer, nextGeneration]);

  return {
    // 状態
    currentSize,
    gameMode,
    playerColor,
    aiLevel,
    gameState,
    isAiThinking,
    isLoading,
    isAnimatingMove,
    lastMove,
    flippingDiscs,
    message,
    passInfo,
    showGameOver,
    // 感想戦状態
    historyList,
    reviewStep,
    isForked,
    forkedStep,
    currentReviewGameState,
    currentReviewLastMove,
    // 更新アクション
    setCurrentSize,
    setGameMode,
    setPlayerColor,
    setAiLevel,
    setShowGameOver,
    cancelPendingActions,
    startNewGame,
    handleCellClick,
    handleUndo,
    handleManualAiMove,
    // 感想戦アクション
    enterReviewMode,
    goToReviewStep,
    handleReviewCellClick,
    handleReviewAiMove,
    handleReviewUndo,
    handleResetToReview,
  };
}
