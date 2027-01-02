import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createMockState } from '../../utils/reversi';
import { WasmBackend } from './wasmBackend';

type WorkerMessage = { id: number; type: string; payload: Record<string, unknown> };

class MockWorker {
  static instances: MockWorker[] = [];
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: ErrorEvent) => void) | null = null;
  postMessage = vi.fn<(msg: WorkerMessage) => void>();
  terminate = vi.fn<() => void>();

  constructor() {
    MockWorker.instances.push(this);
  }

  emitResult(id: number, result: unknown) {
    this.onmessage?.({ data: { id, result, error: null } } as MessageEvent);
  }

  emitError(id: number, error: unknown) {
    this.onmessage?.({ data: { id, result: null, error } } as MessageEvent);
  }

  emitWorkerError(message: string) {
    this.onerror?.(new ErrorEvent('error', { message }));
  }
}

describe('WasmBackend', () => {
  beforeEach(() => {
    MockWorker.instances = [];
    vi.stubGlobal('Worker', MockWorker);
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('init() 失敗時は reject して Worker を破棄し、再試行で成功できる', async () => {
    const backend = new WasmBackend();

    const firstInit = backend.init();
    const firstWorker = MockWorker.instances[0];
    expect(firstWorker.postMessage).toHaveBeenCalledWith(
      expect.objectContaining({ id: 1, type: 'init' })
    );
    firstWorker.emitError(1, 'fetch failed');

    await expect(firstInit).rejects.toBe('fetch failed');
    expect(firstWorker.terminate).toHaveBeenCalledTimes(1);

    // 2 回目の init() で新規 Worker が生成され、成功後は再初期化しない
    const secondInit = backend.init();
    const secondWorker = MockWorker.instances[1];
    expect(MockWorker.instances).toHaveLength(2);
    secondWorker.emitResult(2, true);
    await expect(secondInit).resolves.toBeUndefined();

    await backend.init();
    expect(MockWorker.instances).toHaveLength(2);
  });

  it('並行して呼ばれた init() は同一 Worker に合流する', async () => {
    const backend = new WasmBackend();

    const p1 = backend.init();
    const p2 = backend.init();
    expect(MockWorker.instances).toHaveLength(1);

    const worker = MockWorker.instances[0];
    worker.emitResult(1, true);
    await expect(Promise.all([p1, p2])).resolves.toEqual([undefined, undefined]);
  });

  it('初期化中の worker.onerror で init() が reject され Worker が破棄される', async () => {
    const backend = new WasmBackend();

    const initPromise = backend.init();
    const worker = MockWorker.instances[0];
    worker.emitWorkerError('script load error');

    await expect(initPromise).rejects.toThrow('script load error');
    expect(worker.terminate).toHaveBeenCalledTimes(1);
  });

  it('terminate() で未完了リクエストが reject され、その後再初期化できる', async () => {
    const backend = new WasmBackend();

    const initPromise = backend.init();
    const firstWorker = MockWorker.instances[0];
    firstWorker.emitResult(1, true);
    await initPromise;

    const aiPromise = backend.putByAi('high');
    backend.terminate();

    await expect(aiPromise).rejects.toThrow('WASM Worker terminated');
    expect(firstWorker.terminate).toHaveBeenCalledTimes(1);

    const reinitPromise = backend.init();
    const secondWorker = MockWorker.instances[1];
    secondWorker.emitResult(3, true);
    await expect(reinitPromise).resolves.toBeUndefined();
  });

  it('init() 待機中に terminate() → 再 init() が走っても新 Worker を破棄しない', async () => {
    const backend = new WasmBackend();

    const firstInit = backend.init();
    const firstWorker = MockWorker.instances[0];

    // StrictMode のアンマウント → 再マウントを再現
    backend.terminate();
    const secondInit = backend.init();
    const secondWorker = MockWorker.instances[1];

    await expect(firstInit).rejects.toThrow('WASM Worker terminated');
    expect(firstWorker.terminate).toHaveBeenCalledTimes(1);
    expect(secondWorker.terminate).not.toHaveBeenCalled();

    secondWorker.emitResult(2, true);
    await expect(secondInit).resolves.toBeUndefined();
    expect(secondWorker.terminate).not.toHaveBeenCalled();
  });

  it('初回 init() 失敗後に newGame() を呼ぶと自動で再初期化する', async () => {
    const backend = new WasmBackend();

    const firstInit = backend.init();
    MockWorker.instances[0].emitError(1, 'offline');
    await expect(firstInit).rejects.toBe('offline');

    const newGamePromise = backend.newGame(8);
    const secondWorker = MockWorker.instances[1];
    secondWorker.emitResult(2, true);

    await vi.waitFor(() => {
      expect(secondWorker.postMessage).toHaveBeenCalledWith({
        id: 3,
        type: 'newGame',
        payload: { size: 8 },
      });
    });

    const expected = createMockState(8);
    secondWorker.emitResult(3, expected);
    await expect(newGamePromise).resolves.toEqual(expected);
  });
});
