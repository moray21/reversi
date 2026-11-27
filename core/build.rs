//! ONNXモデルからBurnモデルを生成する
use burn_onnx::{LoadStrategy, ModelGen};

fn main() {
    // WASM環境などファイルシステムを参照できない環境でも動作するよう重みを埋め込む
    let model_paths = [
        "src/ai/agent/models/pvnet4x4.onnx",
        "src/ai/agent/models/pvnet6x6.onnx",
        "src/ai/agent/models/pvnet8x8.onnx",
    ];

    for input in model_paths {
        ModelGen::new()
            .input(input)
            .out_dir("ai/agent/models/")
            .load_strategy(LoadStrategy::Embedded)
            .run_from_script();
    }
}
