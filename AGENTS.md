# AGENTS.md

## Project Overview

下記特徴を持つオセロのアプリケーションおよび AI 学習環境を提供するリポジトリ
- フロントエンド: React + Vite + Typescript (`ui/`)
- バックエンド: Rust (`core/`, `relay/`)
- フロントエンドとバックエンドの接続
    - デスクトップアプリ: tauri (`relay/tauri/`)
    - webアプリ: WebAssembly (`relay/wasm/`)
- AI 学習・評価: Python + uv (`py_trainer/`, `relay/pyo/`)


## Commands

- Setup: `bash .agents/install.sh`
- Lint & Type check: `cargo make check`
- Format: `cargo make format`
- Test: `cargo make test`
- Coverage: `cargo make coverage`
- Build:
    - tauri: `cargo make build`
    - wasm: `cargo make _build_wasm`
- Run:
    - tauri: `cargo tauri dev`
    - wasm: `cargo make run`


## Code Style

- 共通のコアロジックは`core`以下のクレートに実装する
- tauriやwasmと中継する機能は`relay`以下のクレートに実装する
- Docstring
    - 項目の前に`# `をつける
    - 項目: Arguments, Returns, Examples, Panics, so on.
- オブジェクト指向を好み、structやenumなど構造とメソッドを紐づけて管理する


## Testing
- 可能な限りDocstringにExamplesを記載し、ドキュメントテストを実施する
- ビルド時の速度面への影響やプライベートメソッドなどドキュメントテストが困難な場合は、同ファイル下部にテストモジュールを作成する
- カバレッジは参考程度であり、テストがなくても許容される


## Boundaries

- `.env*` や認証情報を含む隠しファイル・ディレクトリは、ユーザーから明示的な指示・許可がない限り変更・コミットしない
- Git 管理対象外のファイル・ディレクトリは、ユーザーから明示的な指示・許可がない限り参照・変更しない
    - ただし、`design` ディレクトリは自由に作成・編集・参照してよい


## Workflow

### 設計

- 設計内容に沿ったディレクトリを`design`以下に作成する（`design/xxx`）
- 作成したディレクトリに`plan.md`を作成し、検討事項を整理する（`design/xxx/plan.md`）
- 変更方針だけでなく、PRの回数や方針も示す


### 実装

- `design/xxx/plan.md`に沿って実装を行う
- コミットはなるべく細かく行う
- コミット前にフォーマッタ・リンタ・型チェック・テストが通ることを確認する
- コミットメッセージは簡潔に1文でまとめる


### PR / Issue 運用

- ワークスペーススキル（`.agents/skills/`）が導入されている場合は `pr-workflow` / `issue-workflow` に従う
- **単独オーナー制約と安全ガード**:
    - PR レビューイベントは `COMMENT` のみ使用する（`APPROVE` / `REQUEST_CHANGES` は禁止）
    - 人間が関与したレビュースレッドは、ユーザーの明示承認なしに Resolve しない
    - PR の最終マージおよび Issue の直接クローズはユーザーの判断・指示に従う
- **PR 作成前チェック**:
    - `cargo make format`
    - `cargo make check`
    - `cargo make test`


### レビュー

現行ブランチとmainブランチの差分をレビューすること
