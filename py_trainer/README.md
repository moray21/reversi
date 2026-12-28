# Reversi AI Trainer

AIの強化学習を行うためのモジュール


## セットアップ

1. RustのPyO3モジュール（reversi_core）のビルド

    ```console
    $ (cd ../relay/pyo && uv run maturin build --release)
    $ uv sync --reinstall-package reversi-core
    ```


## 学習の実行

```console
$ uv run train /path/to/config.toml
```


## onnxモデルにエクスポート

```console
$ uv run export /path/to/model.pth
```
