# PR レビュー・再レビュー手順（`pr-workflow` / review）

単独オーナー PR の制約のもとで、CI 状態・差分・リポジトリ規約を検証し、`COMMENT` レビュー投稿と AI 専用スレッドの再確認・Resolve を行う。

## 固有制約

- 初回レビューは **`gh_pr.py review` による 1 回の `COMMENT` レビュー**として一括投稿し、個別コメント乱立を避ける。
- レビューモードでは **`--force-human` の使用を禁止**する。`has_human_comment == true` のスレッドは絶対に Resolve しない。

## 手順

### Step 1: PR 情報・CI 状態・既存スレッドの取得

```bash
python3 <skill-dir>/scripts/gh_pr.py checks --pr <num>
python3 <skill-dir>/scripts/gh_pr.py threads --pr <num>
```

確認ポイント:
1. **`checks` 出力**: `number`, `title`, `state`, `headRefName`, `headRefOid`, `baseRefName`, `labels`, `mergeable`, `url`, `statusCheckRollup` を確認する。
   - **PAT 権限の前提**: `checks` の完全取得には Fine-grained PAT の `Checks: Read` 権限（または REST フォールバック用の `Actions: Read` 権限）が必要。どちらも無い環境（HTTP 403）でも `checks` は PR メタデータと `statusCheckRollup: []`・`statusCheckRollupError` を返す。その場合は `threads` の CI Bot（`author_type == "bot"`）コメントや GitHub Web UI の Checks タブで代替確認し、未確認ジョブがある旨を総評に明記する。
2. **CI 失敗の最優先扱い**: `statusCheckRollup` に失敗ジョブ（`FAILURE` / `TIMED_OUT` 等）があれば、最優先の `[修正必須]` 指摘対象に含める。原因確認が必要な場合は `gh run view <run-id> --log-failed` でログを取得する。実行中（`IN_PROGRESS` / `QUEUED`）がある場合は状況を総評へ明記する。
3. **`threads` 出力**: `reviewThreads`（`id`, `isResolved`, `isOutdated`, `path`, `line`, `originalLine`, `origin`, `has_human_comment`, `comments[]`）、`comments`（Issue コメント）、`reviews`（空本文 `COMMENTED` wrapper review 除外済み）を確認する。
4. **モード判定**:
   - 既存の AI レビュー（`author_type == "ai"` のレビューまたはスレッド）がなければ **初回レビュー（Step 3A）**。
   - 修正後の再確認・未解決スレッド確認であれば **再レビュー（Step 3B）**。

### Step 2: 差分・ファイル全文・規約の参照と観点チェック

```bash
gh pr diff <num>
gh pr view <num> --json body
```

必要に応じて変更ファイルの全文と呼び出し元を読み、対象リポジトリの `AGENTS.md` や関連ドキュメントを参照して整合性を確認する。

#### レビュー観点

1. **CI・リポジトリ共通ガード**:
   - CI ジョブの成否・カバレッジやテスト結果の確認。
   - `.env*`・一時ファイル・大容量バイナリ・リポジトリ規約で禁止されたパスの混入がないこと。
2. **コード観点**（実装・テスト・スクリプト変更時）:
   - 正確性、境界値、例外処理、セキュリティ／コマンドインジェクション等のリスク。
   - 対象リポジトリの `AGENTS.md` に定められたコーディング規約・設計方針・命名規則・型注釈・docstring。
   - テストの網羅性、正常系・異常系の分離、リグレッション防止。
3. **ドキュメント・分析・Wiki 観点**（該当ファイル変更時）:
   - リポジトリ固有のドキュメント運用ルール（リンク切れ、読み取り専用領域の保護、再現性、インデックス更新等）への適合。
   - PR 本文のファイルリンクや埋め込み画像 URL が有効（push 済み SHA ベース）になっているか。

### Step 3A: 初回レビュー投稿

重大度タグを各指摘の先頭に付与する:
- `[修正必須]`: バグ、CI 失敗、規約違反（境界・読み取り専用違反等）、再現不能、誤った結論
- `[修正推奨]`: テスト不足、保守性低下、ドキュメント不整合など対応が望ましい点
- `[改善提案]`: 軽微なリファクタリングや任意改善

#### 指摘が 1 件以上ある場合

一時ファイルに総評本文（例: `/tmp/pr-review-body.md`）とインラインコメント配列 JSON（例: `/tmp/pr-review-comments.json`）を作成する。

`/tmp/pr-review-comments.json` の形式:

```json
[
  {
    "path": "src/example.py",
    "line": 42,
    "body": "[修正必須] 理由と具体的な修正案を記載する。"
  }
]
```

- 複数行を対象とする場合のみ、任意で `"start_line"`（`RIGHT` 側・`1 <= start_line < line`）を指定する。
- 投稿コマンド:

```bash
python3 <skill-dir>/scripts/gh_pr.py review \
  --pr <num> \
  --body-file /tmp/pr-review-body.md \
  --comments-json /tmp/pr-review-comments.json
```

補足:
- `gh_pr.py review` は PR 差分の有効な `RIGHT` 側行番号を検証し、差分範囲外のコメントは自動的に総評本文の `### 差分外箇所への指摘` セクションへ移動して HTTP 422 を防ぐ（移動させずエラー終了したい場合のみ `--strict` を使用する）。
- 出力 JSON の `inline_comment_count` / `moved_to_body_count` / `moved_to_body` を確認する。
- `<!-- agent-skill:pr-review -->` は自動付与されるため本文へ重複記載しなくてよい。

#### 指摘 0 件かつ CI 全通過の場合

総評本文（`/tmp/pr-review-body.md`）に `LGTM` と確認済み観点・CI 通過結果を記載し、`--comments-json` なしで 1 回だけ投稿する。

```bash
python3 <skill-dir>/scripts/gh_pr.py review \
  --pr <num> \
  --body-file /tmp/pr-review-body.md
```

### Step 3B: 再レビュー（未解決スレッド検証＆総評）

未解決スレッドを取得する:

```bash
python3 <skill-dir>/scripts/gh_pr.py threads --pr <num> --unresolved-only
```

各未解決スレッドを最新コード・CI 状態と照合し、`has_human_comment` で分岐処理する:

1. **`has_human_comment == false`（AI のみで構成されたスレッド）**:
   - **修正を確認できた場合**: 返信付きでクローズする（`--agent-tag` のデフォルトは `pr-review`）。**`--force-human` は絶対に付けない。**

     ```bash
     python3 <skill-dir>/scripts/gh_pr.py resolve \
       --pr <num> \
       --thread-id <thread-id> \
       --comment "確認しました。<確認内容・対象コミット等>" \
       --agent-tag pr-review
     ```

   - **修正が不十分な場合**: Resolve せず返信で再指摘する（`reply` のデフォルト `--agent-tag` は `pr-comments` のため、必ず `--agent-tag pr-review` を明示する）。

     ```bash
     python3 <skill-dir>/scripts/gh_pr.py reply \
       --pr <num> \
       --thread-id <thread-id> \
       --body "<残課題と修正案>" \
       --agent-tag pr-review
     ```

2. **`has_human_comment == true`（人間起点、または AI 起点スレッドに人間が途中返信したもの）**:
   - **絶対に自動 Resolve しない**（`gh_pr.py resolve` を実行しない・`--force-human` 禁止）。
   - 技術的な確認所見を添える場合は `gh_pr.py reply --agent-tag pr-review` で返信するか、ユーザーへの報告にとどめ、クローズ判断を人間に委ねる。

3. **新規差分への追加指摘・再レビュー総評（1 回のレビューに統合）**:
   - 新規の必須/推奨/改善提案指摘と再レビュー総評を、**1 回の `gh_pr.py review`（`COMMENT`）** にまとめて投稿する（新規インライン指摘がある場合のみ `--comments-json` を付与する）。
   - 総評の記載基準:
     - AI 専用未解決スレッド 0 件・新規 `[修正必須]` / `[修正推奨]` 0 件・CI 全通過の場合:
       - `has_human_comment == true` の未解決スレッドも 0 件なら **`LGTM`** と記載し、人間によるマージを案内する。
       - `has_human_comment == true` の未解決スレッドが残っていれば **`LGTM` とせず**、人間確認待ちスレッドの件数と要点を明記する。
     - それ以外の場合: 未解消の必須/推奨指摘と CI 状況を明記する。

### Step 4: 結果報告

作成した一時ファイル（`/tmp/pr-review-*`）を削除し、以下を簡潔に報告する。
- 対象 PR 番号・URL・head SHA・CI 状態
- モード（初回レビュー / 再レビュー）と投稿したレビュー URL
- 指摘件数（`[修正必須]` / `[修正推奨]` / `[改善提案]`、`moved_to_body_count`）
- 再レビュー時: Resolve した AI 専用スレッド一覧、再指摘したスレッド一覧、人間確認待ちスレッド一覧（未 Resolve）
- マージは未実行である旨
