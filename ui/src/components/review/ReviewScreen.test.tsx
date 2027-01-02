import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { createMockState } from '../../utils/reversi';
import { ReviewScreen } from './ReviewScreen';

afterEach(() => {
  cleanup();
});

function renderReviewScreen(lastMove: [number, number] | null, reviewStep: number) {
  return render(
    <ReviewScreen
      reviewGameState={createMockState(8)}
      historyLength={61}
      reviewStep={reviewStep}
      isForked={false}
      forkedStep={null}
      isAiThinking={false}
      isAnimatingMove={false}
      lastMove={lastMove}
      flippingDiscs={new Map()}
      message=""
      onCellClick={vi.fn()}
      onStepChange={vi.fn()}
      onAiMove={vi.fn()}
      onUndo={vi.fn()}
      onResetToReview={vi.fn()}
      onBackToStart={vi.fn()}
      onPlayAgain={vi.fn()}
    />
  );
}

describe('ReviewScreen', () => {
  it('直前手がある場合は上部バッジとスライダー表示に座標を併記する', () => {
    renderReviewScreen([4, 5], 12);

    expect(screen.getByText('本譜閲覧中 (12 / 60 手目 · F5)')).toBeDefined();
    expect(screen.getByText('12 / 60 手目 (F5)')).toBeDefined();
  });

  it('初期局面など直前手がない場合は座標を表示しない', () => {
    renderReviewScreen(null, 0);

    expect(screen.getByText('本譜閲覧中 (0 / 60 手目)')).toBeDefined();
    expect(screen.getByText('0 / 60 手目')).toBeDefined();
  });
});
