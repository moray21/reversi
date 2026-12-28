#!/usr/bin/env bash
set -euo pipefail

export PATH="$HOME/.cargo/bin:$HOME/.local/bin:$PATH"

# Rust ツールチェーンの導入と依存関係の取得
if ! command -v cargo >/dev/null 2>&1; then
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
  export PATH="$HOME/.cargo/bin:$PATH"
fi

if command -v rustup >/dev/null 2>&1; then
  rustup component add rustfmt clippy
  rustup toolchain install nightly
  rustup component add llvm-tools-preview --toolchain nightly
  rustup target add wasm32-unknown-unknown --toolchain nightly
fi

# 未導入の cargo サブコマンドのみインストールする
for tool in cargo-llvm-cov cargo-make wasm-pack; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    cargo install "$tool"
  fi
done

if [[ -f "Cargo.lock" ]]; then
  cargo fetch --locked
else
  cargo fetch
fi

# Python (uv) の導入と依存関係の同期（relay/pyo ビルドに Rust が必要）
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi

if [[ -f "uv.lock" ]]; then
  uv sync --all-groups --frozen
else
  uv sync --all-groups
fi

# フロントエンド (ui/) の依存関係インストール
if ! command -v node >/dev/null 2>&1; then
  echo "ERROR: node is not installed in this environment." >&2
  exit 1
fi

(
  cd ui
  if [[ -f "package-lock.json" ]]; then
    npm ci
  else
    npm install
  fi
)
