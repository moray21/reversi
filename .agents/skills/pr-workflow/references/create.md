# PR 作成・更新手順（`pr-workflow` / create）

対象リポジトリの `AGENTS.md`・PR テンプレート・ローカルチェックに沿って、Pull Request の新規作成または既存 PR 本文の更新を行う。

## 固有ルール

- PR 本文にリポジトリ内ファイルへのリンクを記載する場合は、bare な相対パスではなく、push 済みコミット SHA を含む完全な GitHub URL（`https://github.com/<owner>/<repo>/blob/<commit-sha>/<url-encoded-path>`）を使う。
- PR 本文にリポジトリ内の画像ファイルを埋め込む場合は、Private リポジトリでも閲覧できるよう `scripts/gh_pr.py image-urls` で生成した `?raw=true` 付き SHA ベース URL を使う。

## 手順（6 ステップ）

### Step 1: ブランチ・未コミット変更・push 状態の確認

```bash
git branch --show-current
git status --short
git fetch origin
git status -sb
```

確認ポイント:
1. 現在ブランチがデフォルトブランチ（`main` / `master` 等）でないこと。デフォルトブランチの場合は中断し、フィーチャーブランチ作成をユーザーへ確認する。
2. 未コミット変更がないこと（不要ファイルや `.env*` が混入していないこと）。未コミットの正当な変更がある場合は PR 作成前に整理・コミットするかユーザーへ確認する。
3. 対象ブランチの最新コミットが `origin` へ push 済みであること。未 push の場合は push を実施または確認する。

```bash
git push -u origin "$(git branch --show-current)"
```

### Step 2: ローカル事前チェック一式

対象リポジトリの `AGENTS.md` や `.github/workflows/` に定義された事前チェック（リンタ・フォーマッタ・型チェック・テスト・リポジトリ固有ルールチェック等）をローカルで実行する。

判定と対処:
- リンタ・フォーマッタ・型チェック・テストが失敗（非 0）の場合は、PR 作成前に修正する。
- テストランナーが「テスト 0 件」相当の終了コード（例: `pytest` の exit code `5`）を返し、リポジトリの CI でも許容されている場合はエラー扱いせず、報告と PR 本文に注記して続行する。
- リポジトリ固有の PR ルールチェックスクリプト（例: `scripts/pr/check_pr_rules.py` 等）が存在する場合は実行し、`ERROR` は必ず修正、`WARNING` は Step 6 の報告に明記する。

### Step 3: 変更ファイルからのテンプレート選択とラベル判定

ベースブランチとの差分ファイル一覧を確認する:

```bash
BASE_BRANCH="$(gh repo view --json defaultBranchRef --jq .defaultBranchRef.name)"
git diff --name-status "origin/${BASE_BRANCH}...HEAD"
```

1. **PR テンプレートの確認**:
   - `.github/PULL_REQUEST_TEMPLATE/` 配下に複数テンプレートがある場合は、変更ファイルと `AGENTS.md` の規約に沿って主目的に合うテンプレートを選択する（複合変更の場合は必要なセクションを合成する）。
   - `.github/pull_request_template.md` または `.github/PULL_REQUEST_TEMPLATE.md` のみの場合はそれを使用する。
   - テンプレートが無い場合は、同梱の `<skill-dir>/assets/pull_request_template.md` をフォールバックとして使用する。
2. **ラベルの判定**:
   - `AGENTS.md` にラベル運用ルールがあれば従う。
   - 付与予定ラベルがリポジトリに存在しない場合は勝手に作成せず、エラー内容をユーザーへ報告する。

### Step 4: 画像 URL 生成・埋め込み（該当ファイルがある場合）

PR 本文にリポジトリ内の画像（`.png`, `.jpg`, `.jpeg`, `.webp`, `.svg` 等）を載せる場合は、**対象コミットが `origin` へ push 済みであることを確認**した上で `image-urls` を実行する:

```bash
python3 <skill-dir>/scripts/gh_pr.py image-urls \
  --paths <path/to/image1.png> [<path/to/image2.png> ...] \
  --sha "$(git rev-parse HEAD)"
```

- `--sha` は省略すると `HEAD` になる。未 push コミットを指定するとエラー終了する。
- 出力 JSON 配列の各要素の `markdown`（`![<alt>](https://github.com/<owner>/<repo>/blob/<sha>/<encoded-path>?raw=true)`）を PR 本文へ貼り付ける。
- 画像が無い場合、テンプレート内のプレースホルダ行は削除する。

### Step 5: PR 作成または既存 PR 更新

作成した PR 本文は作業ツリーを汚さない一時ファイル（例: `/tmp/pr-body.md`）へ保存し、`--body-file` で渡す。

既存 PR の有無を確認する:

```bash
gh pr view --json number,url,state,isDraft 2>/dev/null || true
```

- 既存 PR が返った場合は `state == "OPEN"` であることを確認する。`OPEN` のみ「既存 PR 更新」へ進み、`CLOSED` / `MERGED` の場合は既存 PR を編集せず、新規 PR 作成またはユーザー確認へ進む。

#### 新規 PR 作成

```bash
gh pr create \
  --base "$BASE_BRANCH" \
  --title "<簡潔で内容が分かるタイトル>" \
  --body-file /tmp/pr-body.md \
  [--label <label1> ...]
```

- ユーザーからドラフト指定がある場合は `--draft` を付ける。

#### 既存 PR 更新

部分更新で手動追記の文脈を消さないよう、先に既存本文を取得してから差分箇所を更新する。

```bash
gh pr view <pr-num> --json body --jq .body > /tmp/pr-body-current.md
# 既存本文の手動記述を保持した上で /tmp/pr-body.md を作成し、以下で反映する
gh pr edit <pr-num> \
  --body-file /tmp/pr-body.md \
  [--add-label <label1> ...]
```

- タイトルも変更が必要な場合のみ `--title "<新タイトル>"` を指定する。
- 未付与のラベルを追加する場合のみ `--add-label` を指定し、既存の別ラベルは勝手に削除しない。
- 作業後に一時ファイル `/tmp/pr-body-current.md` および `/tmp/pr-body.md` を削除する。

### Step 6: 結果報告フォーマット

以下を漏れなく簡潔に報告する。

```markdown
- **PR:** #<num> (<url>) [Draft / Ready]
- **適用テンプレート:** <テンプレート名 / 標準構成>
- **付与ラベル:** <label1>, <label2>（なければ なし）
- **参照 SHA / 埋め込み画像:** <SHA・画像数（画像を埋め込んだ場合のみ）>
- **ローカルチェック結果:** <実行した各コマンドの Pass / Fail / 注記>
- **補足・注意点:** <残 WARNING や確認事項があれば記載>
```
