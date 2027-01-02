import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { BoardSize } from '../../types/reversi';
import { createMockState } from '../../utils/reversi';
import { Board } from './Board';

afterEach(() => {
  cleanup();
});

describe('Board', () => {
  it.each<{ size: BoardSize; expectedStarDots: number; lastCoord: string }>([
    { size: 4, expectedStarDots: 0, lastCoord: 'D4' },
    { size: 6, expectedStarDots: 0, lastCoord: 'F6' },
    { size: 8, expectedStarDots: 4, lastCoord: 'H8' },
  ])(
    '%dx%d 盤面で座標 aria-label と 8×8 専用星ドットを正しく描画する',
    ({ size, expectedStarDots, lastCoord }) => {
      render(
        <Board
          gameState={createMockState(size)}
          lastMove={null}
          flippingDiscs={new Map()}
          canPlayerClick={true}
          onCellClick={vi.fn()}
        />
      );

      expect(screen.getByRole('button', { name: 'A1' })).toBeDefined();
      expect(screen.getByRole('button', { name: lastCoord })).toBeDefined();
      expect(screen.queryAllByTestId('star-dot')).toHaveLength(expectedStarDots);
    }
  );

  it('直前手に対応する列・行の座標ラベルをアンバー色で強調する', () => {
    render(
      <Board
        gameState={createMockState(8)}
        lastMove={[4, 5]}
        flippingDiscs={new Map()}
        canPlayerClick={true}
        onCellClick={vi.fn()}
      />
    );

    expect(screen.getByText('F').className).toContain('text-[#fbbf24]');
    expect(screen.getByText('5').className).toContain('text-[#fbbf24]');
    expect(screen.getByText('A').className).toContain('text-[#94a3b8]');
    expect(screen.getByText('1').className).toContain('text-[#94a3b8]');
  });
});
