import { describe, expect, it } from 'vitest';
import type { BoardSize } from '../types/reversi';
import {
  cloneBoard,
  createMockState,
  detectBoardChanges,
  formatCoordinate,
  getColumnLabel,
} from './reversi';

describe('getColumnLabel / formatCoordinate', () => {
  it('列インデックスを A〜H のラベルに変換できる', () => {
    expect(getColumnLabel(0)).toBe('A');
    expect(getColumnLabel(3)).toBe('D');
    expect(getColumnLabel(5)).toBe('F');
    expect(getColumnLabel(7)).toBe('H');
  });

  it('行・列インデックスをオセロ座標表記へ変換できる', () => {
    expect(formatCoordinate(0, 0)).toBe('A1');
    expect(formatCoordinate(4, 5)).toBe('F5');
    expect(formatCoordinate(7, 7)).toBe('H8');
  });
});

describe('createMockState', () => {
  it.each<BoardSize>([4, 6, 8])(
    '盤面サイズ %dx%d の初期盤面DTOを生成できる',
    (size) => {
      const state = createMockState(size);
      const mid = size / 2;

      expect(state.size).toBe(size);
      expect(state.board).toHaveLength(size);
      expect(state.board.every((row) => row.length === size)).toBe(true);
      expect(state.turn).toBe(1);
      expect(state.n_black).toBe(2);
      expect(state.n_white).toBe(2);
      expect(state.is_game_over).toBe(false);
      expect(state.winner).toBeNull();
      expect(state.consecutive_passes).toBe(0);

      expect(state.board[mid - 1][mid - 1]).toBe(-1);
      expect(state.board[mid][mid]).toBe(-1);
      expect(state.board[mid - 1][mid]).toBe(1);
      expect(state.board[mid][mid - 1]).toBe(1);
      expect(state.legal_points).toHaveLength(4);
    }
  );
});

describe('cloneBoard', () => {
  it('盤面配列をディープコピーし、元配列への変更に影響されない', () => {
    const original = [
      [0, 1],
      [-1, 0],
    ];
    const cloned = cloneBoard(original);

    expect(cloned).toEqual(original);
    cloned[0][0] = 1;
    expect(original[0][0]).toBe(0);
  });
});

describe('detectBoardChanges', () => {
  it('直前盤面が null またはサイズ不一致の場合は空結果を返す', () => {
    const curr = [
      [0, 1],
      [-1, 0],
    ];

    expect(detectBoardChanges(null, curr)).toEqual({
      placed: null,
      flippedSet: new Set(),
    });
    expect(detectBoardChanges([[0]], curr)).toEqual({
      placed: null,
      flippedSet: new Set(),
    });
  });

  it('新しく置かれたマスと反転したマスを特定できる', () => {
    const prev = [
      [0, 0, 0, 0],
      [0, -1, 1, 0],
      [0, 1, -1, 0],
      [0, 0, 0, 0],
    ];
    const curr = [
      [0, 0, 0, 0],
      [0, -1, 1, 0],
      [0, 1, 1, 1],
      [0, 0, 0, 0],
    ];

    const result = detectBoardChanges(prev, curr);
    expect(result.placed).toEqual([2, 3]);
    expect(result.flippedSet).toEqual(new Set(['2,2']));
  });
});
