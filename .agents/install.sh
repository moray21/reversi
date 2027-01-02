#!/usr/bin/env bash
set -euo pipefail

export PATH="${CARGO_HOME:-$HOME/.cargo}/bin:$HOME/.local/bin:$PATH"

# Linux (Debian / Ubuntu) 環境向けに Tauri ビルド依存ライブラリを導入
if [[ "$(uname -s)" == "Linux" ]] && command -v apt-get >/dev/null 2>&1; then
  tauri_apt_packages=(
    pkg-config
    libwebkit2gtk-4.1-dev
    libgtk-3-dev
    libayatana-appindicator3-dev
    librsvg2-dev
    patchelf
  )
  missing_apt_packages=()
  for pkg in "${tauri_apt_packages[@]}"; do
    pkg_status="$(dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null || true)"
    if [[ "$pkg_status" != "install ok installed" ]]; then
      missing_apt_packages+=("$pkg")
    fi
  done

  if [[ ${#missing_apt_packages[@]} -gt 0 ]]; then
    if [[ "$(id -u)" -eq 0 ]]; then
      DEBIAN_FRONTEND=noninteractive apt-get update
      DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${missing_apt_packages[@]}"
    elif command -v sudo >/dev/null 2>&1 && (sudo -n true 2>/dev/null || [[ -t 0 ]]); then
      sudo DEBIAN_FRONTEND=noninteractive apt-get update
      sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${missing_apt_packages[@]}"
    else
      echo "ERROR: Missing Tauri system packages (${missing_apt_packages[*]}), and non-interactive sudo is unavailable." >&2
      exit 1
    fi
  fi
fi

# Rust ツールチェーンの導入と依存関係の取得
if ! command -v cargo >/dev/null 2>&1; then
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
  export PATH="${CARGO_HOME:-$HOME/.cargo}/bin:$PATH"
fi

if command -v rustup >/dev/null 2>&1; then
  rustup component add rustfmt clippy
  rustup target add wasm32-unknown-unknown
  installed_toolchains="$(rustup toolchain list)"
  if ! grep -q '^nightly' <<<"$installed_toolchains"; then
    rustup toolchain install nightly --profile minimal --component llvm-tools-preview --no-self-update
  else
    rustup component add llvm-tools-preview --toolchain nightly
  fi
fi

# 未導入の cargo サブコマンドのみプリビルド優先（cargo-binstall）でインストールする
missing_cargo_tools=()
for tool in cargo-llvm-cov cargo-make wasm-pack; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    missing_cargo_tools+=("$tool")
  fi
done

if [[ ${#missing_cargo_tools[@]} -gt 0 ]]; then
  if ! command -v cargo-binstall >/dev/null 2>&1; then
    if ! curl -L --proto '=https' --tlsv1.2 -sSf \
      https://raw.githubusercontent.com/cargo-bins/cargo-binstall/main/install-from-binstall-release.sh | sh; then
      echo "WARNING: failed to install cargo-binstall; falling back to cargo install." >&2
    fi
  fi

  if command -v cargo-binstall >/dev/null 2>&1; then
    if ! cargo binstall --no-confirm --disable-telemetry --locked "${missing_cargo_tools[@]}"; then
      echo "WARNING: cargo binstall failed; falling back to cargo install for remaining tools." >&2
    fi
  fi

  remaining_cargo_tools=()
  for tool in "${missing_cargo_tools[@]}"; do
    if ! command -v "$tool" >/dev/null 2>&1; then
      remaining_cargo_tools+=("$tool")
    fi
  done

  if [[ ${#remaining_cargo_tools[@]} -gt 0 ]]; then
    cargo install --locked "${remaining_cargo_tools[@]}"
  fi
fi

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
