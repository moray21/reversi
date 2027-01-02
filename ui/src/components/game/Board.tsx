import type { GameStateDto, FlippingDiscInfo } from '../../types/reversi';
import { formatCoordinate, getColumnLabel } from '../../utils/reversi';

/**
 * Boardで利用するプロパティ
 *
 * @param gameState ゲームの状態
 * @param lastMove  最後に置いた石の位置
 * @param flippingDiscs 反転アニメーション中の石の情報
 * @param canPlayerClick プレイヤーが石を置けるか
 * @param onCellClick セルをクリックしたときの処理
 */
interface BoardProps {
  gameState: GameStateDto;
  lastMove: [number, number] | null;
  flippingDiscs: Map<string, FlippingDiscInfo>;
  canPlayerClick: boolean;
  onCellClick: (row: number, col: number) => void;
}

/** 黒石と白石のスタイル */
const blackDiscClass =
  'rounded-full bg-gradient-to-br from-slate-700 via-slate-900 to-black shadow-lg border border-slate-700/50';
const whiteDiscClass =
  'rounded-full bg-gradient-to-br from-white via-slate-100 to-slate-300 shadow-lg border border-slate-200';

/** 8×8 盤面の星ドット座標（%表記: [left, top]） */
const STAR_DOT_POSITIONS: ReadonlyArray<readonly [number, number]> = [
  [25, 25],
  [75, 25],
  [25, 75],
  [75, 75],
];

/**
 * 盤面コンポーネント
 *
 * @param BoardProps Boardで利用するプロパティ
 */
export function Board({
  gameState,
  lastMove,
  flippingDiscs,
  canPlayerClick,
  onCellClick,
}: BoardProps) {
  // 合法手を取得
  const legalSet = new Set(
    (gameState.legal_points || []).map(([r, c]) => `${r},${c}`)
  );

  const colLabels = Array.from({ length: gameState.size }, (_, i) =>
    getColumnLabel(i)
  );
  const rowLabels = Array.from({ length: gameState.size }, (_, i) => i + 1);
  const cellGap = gameState.size === 8 ? '4px' : '6px';

  return (
    <div className="bg-[#071a16] border-2 border-[#134e4a] rounded-2xl p-2.5 sm:p-3 shadow-2xl w-full select-none">
      {/* 盤面を中央に保つ 3×3 対称グリッド（上・左に座標、右・下に均等余白） */}
      <div
        className="grid gap-1"
        style={{
          gridTemplateColumns: '20px 1fr 20px',
          gridTemplateRows: '18px 1fr 18px',
        }}
      >
        {/* 上段: 左余白 / 列ラベル / 右均等余白 */}
        <div aria-hidden="true" />
        <div
          className="grid px-1"
          style={{
            gridTemplateColumns: `repeat(${gameState.size}, minmax(0, 1fr))`,
            gap: cellGap,
          }}
          aria-hidden="true"
        >
          {colLabels.map((label, colIndex) => {
            const isLastCol = lastMove !== null && lastMove[1] === colIndex;
            return (
              <div
                key={label}
                className={`flex items-center justify-center font-mono text-[10px] sm:text-xs transition-colors ${
                  isLastCol
                    ? 'text-[#fbbf24] font-bold'
                    : 'text-[#94a3b8] font-medium'
                }`}
              >
                {label}
              </div>
            );
          })}
        </div>
        <div aria-hidden="true" />

        {/* 中段: 行ラベル / 盤面グリッド / 右均等余白 */}
        <div
          className="grid py-1"
          style={{
            gridTemplateRows: `repeat(${gameState.size}, minmax(0, 1fr))`,
            gap: cellGap,
          }}
          aria-hidden="true"
        >
          {rowLabels.map((label, rowIndex) => {
            const isLastRow = lastMove !== null && lastMove[0] === rowIndex;
            return (
              <div
                key={label}
                className={`flex items-center justify-center font-mono text-[10px] sm:text-xs transition-colors ${
                  isLastRow
                    ? 'text-[#fbbf24] font-bold'
                    : 'text-[#94a3b8] font-medium'
                }`}
              >
                {label}
              </div>
            );
          })}
        </div>

        {/* 盤面グリッドコンテナ */}
        <div className="relative w-full aspect-square rounded-xl bg-[#06211b] p-1">
          <div
            className="grid w-full h-full aspect-square perspective-board"
            style={{
              gridTemplateColumns: `repeat(${gameState.size}, minmax(0, 1fr))`,
              gridTemplateRows: `repeat(${gameState.size}, minmax(0, 1fr))`,
              gap: cellGap,
            }}
          >
            {/* 1マスごとに描画 */}
            {gameState.board.map((rowArr, r) =>
              rowArr.map((discVal, c) => {
                const key = `${r},${c}`;
                const coordLabel = formatCoordinate(r, c);
                const isLegal = legalSet.has(key) && !gameState.is_game_over;
                const isLastMoveCell =
                  lastMove !== null && lastMove[0] === r && lastMove[1] === c;
                const flipInfo = flippingDiscs.get(key);

                return (
                  <button
                    key={key}
                    type="button"
                    aria-label={coordLabel}
                    disabled={!isLegal || !canPlayerClick}
                    onClick={() => onCellClick(r, c)}
                    className={`w-full h-full rounded-lg flex items-center justify-center relative transition-colors shadow-inner aspect-square bg-[#0f513d] ${
                      isLegal && canPlayerClick
                        ? 'border-2 border-[rgba(34,211,238,0.45)] before:absolute before:inset-0 before:rounded-[inherit] before:bg-[rgba(8,145,178,0.14)] hover:before:bg-[rgba(8,145,178,0.26)] before:pointer-events-none cursor-pointer'
                        : 'border border-[#0a3a2c] cursor-default'
                    } ${isLastMoveCell ? 'ring-2 ring-amber-400/80' : ''}`}
                  >
                    {/* 反転アニメーション中の石 */}
                    {flipInfo ? (
                      <div className="w-[82%] h-[82%] relative animate-jump-arc">
                        <div className="w-full h-full animate-spin-cw">
                          <div className="w-full h-full relative animate-jump-flip">
                            <div
                              className={`absolute inset-0 flip-front-face ${
                                flipInfo.fromColor === 1
                                  ? blackDiscClass
                                  : whiteDiscClass
                              }`}
                            />
                            <div
                              className={`absolute inset-0 flip-back-face ${
                                flipInfo.toColor === 1
                                  ? blackDiscClass
                                  : whiteDiscClass
                              }`}
                            />
                          </div>
                        </div>
                      </div>
                    ) : (
                      <>
                        {discVal === 1 && (
                          <div
                            className={`w-[82%] h-[82%] ${blackDiscClass} ${
                              isLastMoveCell ? 'animate-place-disc' : ''
                            }`}
                          />
                        )}
                        {discVal === -1 && (
                          <div
                            className={`w-[82%] h-[82%] ${whiteDiscClass} ${
                              isLastMoveCell ? 'animate-place-disc' : ''
                            }`}
                          />
                        )}
                      </>
                    )}
                    {discVal === 0 && isLegal && canPlayerClick && (
                      <div className="w-3 h-3 rounded-full bg-[rgba(103,232,249,0.65)] animate-ping shadow-sm" />
                    )}
                  </button>
                );
              })
            )}
          </div>

          {/* 8×8 盤面のみ星ドット（4点）を交点に配置 */}
          {gameState.size === 8 &&
            STAR_DOT_POSITIONS.map(([left, top]) => (
              <span
                key={`${left}-${top}`}
                aria-hidden="true"
                data-testid="star-dot"
                className="pointer-events-none absolute z-10 h-[7px] w-[7px] -translate-x-1/2 -translate-y-1/2 rounded-full bg-[rgba(2,24,18,0.85)] shadow-[0_0_0_1.5px_rgba(110,231,183,0.25)]"
                style={{ left: `${left}%`, top: `${top}%` }}
              />
            ))}
        </div>

        <div aria-hidden="true" />

        {/* 下段: 均等余白 */}
        <div aria-hidden="true" />
        <div aria-hidden="true" />
        <div aria-hidden="true" />
      </div>
    </div>
  );
}
