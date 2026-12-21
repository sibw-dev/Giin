---
name: muse-worksheet
description: >-
  Workflow for appending political-funds discrepancy targets to the Muse Google
  Sheet worksheet and reflecting verified Muse review results back into
  seijishikin_overrides/R7_verified.json, Stage 4 SSoT outputs, and the local
  FundMesh environment (tiles + local D1). Use this skill when the user asks to
  write/append targets to the Muse worksheet or sync/apply Muse review results.
---

# Muse Worksheet Sync Workflow

`Muse` Google スプレッドシートへの乖離案件の追記と、目視・OCR 確認結果の反映（`R7_verified.json` → Stage 4 SSoT → FundMesh ローカル環境自動更新）を、低クォータ・非破壊・検証済みの手順で実行するための Skill です。

## 対象リソースと環境

| 項目 | 値・パス |
|:---|:---|
| Spreadsheet ID | `1R9zWtXzp66wwDCYxXR7-n921fQLiX7VE1tCqASqMe-I` |
| Sheet 名 / 対象範囲 | `Muse` / `A1:AF` |
| Python 実行バイナリ | `D:\dev\Giin\.venv\Scripts\python.exe` |
| 同期 CLI | [sync_muse_sheet_overrides.py](../../../scripts/sync_muse_sheet_overrides.py) |
| CI 一括オーケストレータ | [ci_muse_sync.py](../../../scripts/ci_muse_sync.py) |
| 確定値ファイル | [R7_verified.json](../../../seijishikin_overrides/R7_verified.json) |
| バックアップ CLI | [backup_private_dbs.py](../../../scripts/backup_private_dbs.py) |
| Stage 4 再構築 CLI | [run_phase1_refresh.py](../../../scripts/run_phase1_refresh.py) |
| FundMesh ローカル同期 | [export_from_giin.py](../../../fundmesh/scripts/export_from_giin.py) / [seed_d1.py](../../../fundmesh/scripts/seed_d1.py) |

### シート列レイアウト（`A:AF`）

- `A`: 出典 PDF URL (`pdf_url`)
- `B`: Google Drive 上のファイル位置 (`gdrive_path`)
- `C`: 総合チェック数式（自動生成）
- `D`: 政治団体名
- `E:V`: 会計数値 18 列（`carried_over_prev` 〜 `political_expense_total`）
- `W:AB`: 6 つの会計恒等式チェック数式（自動生成）
- `AC`: `report_uid`
- `AD`: `org_unique_entity_id`
- `AE`: `db_sync_status`（`未反映` / `反映済 (YYYY-MM-DD)` / `恒等式NG` / `未紐付`）
- `AF`: `sync_note`（乖離額・検算・反映メモ）

### 認証確認

`sync_muse_sheet_overrides.py` は以下の優先順で認証します：

1. **Service Account JSON（優先）**: 環境変数 `GOOGLE_SERVICE_ACCOUNT_JSON_CONTENT` または `GOOGLE_SERVICE_ACCOUNT_JSON`（または `--service-account-json` 引数）
2. **`gsheets` CLI OAuth（未設定時）**: Antigravity 管理の `gsheets` CLI。使用前に `gsheets --version` で利用可能か確認し、認証エラー時はユーザーにプラグインカードでのサインインを依頼する（`gsheets auth login` は Antigravity 管理下では実行しない）。

> PowerShell 5.1 では `&&` / `||` は使わず、`;` と `$LASTEXITCODE` を使用してください。

---

## ワークフロー A: Muse worksheet への書き込み（乖離案件の追記）

`sync_muse_sheet_overrides.py --append-top N` は、既存シートの `report_uid` / `pdf_url` を重複除外したうえで、1 回のバッチ書き込み（`C` 列および `W:AB` 列の検算式も自動付与）を行います。

### 主要オプション

| オプション | 説明 |
|:---|:---|
| `--append-top N` | 追記する上位 `N` 件（必須・正の整数） |
| `--sort-by diff\|rate` | 並べ替え基準（`diff`: 乖離額降順 [既定] / `rate`: 乖離率降順） |
| `--fund-management-only` | 資金管理団体（`is_fund_management_org = 1`）のみに絞る |
| `--diet-related-only` | 国会議員関係政治団体（`is_diet_member_related_org = 1`）のみに絞る |
| `--min-diff YEN` | 最小合計乖離額（円） |
| `--max-diff YEN` | 最大合計乖離額（円） |
| `--note-prefix TEXT` | `AF` 列 `sync_note` の先頭に付与するラベル |

### 手順

1. **Step A1: dry-run（必須）**
   `--execute` を付けずに実行し、追記対象件数・開始/終了行・最大/最小乖離額を確認する。

   ```powershell
   D:\dev\Giin\.venv\Scripts\python.exe scripts/sync_muse_sheet_overrides.py `
     --append-top 20 `
     --sort-by diff
   ```

2. **Step A2: 本実行（`--execute`）**
   dry-run の内容に問題がないことを確認してから、同じ条件に `--execute` を付けて 1 バッチ追記する。

   ```powershell
   D:\dev\Giin\.venv\Scripts\python.exe scripts/sync_muse_sheet_overrides.py `
     --append-top 20 `
     --sort-by diff `
     --execute
   ```

3. **Step A3: 結果報告**
   出力 JSON の `append_top` から、追記件数（`appended_count`）・対象行（`start_row` 〜 `end_row`）・`sort_by`・`max_diff` / `min_diff` を報告する。

---

## ワークフロー B: Muse 確認結果の反映（`R7_verified.json` → Stage 4 → FundMesh ローカル自動更新）

確認済み行を取り込み、恒等式 1 円完全一致を通過したものだけを `seijishikin_overrides/R7_verified.json` に反映し、新規反映が 1 件以上あれば Stage 4 SSoT 再構築と **FundMesh ローカル環境の自動更新** まで続けて実行します。

### 手順

1. **Step B1: `base.db` スナップショット取得**
   反映前に WAL 非依存の検証済みバックアップを取得する。

   ```powershell
   D:\dev\Giin\.venv\Scripts\python.exe scripts/backup_private_dbs.py
   ```

2. **Step B2: dry-run 確認（必須）**
   `--execute` を付けずに同期対象を集計する。

   ```powershell
   D:\dev\Giin\.venv\Scripts\python.exe scripts/sync_muse_sheet_overrides.py --sync-overrides
   ```

   出力 JSON の `sync_overrides` で以下を確認する：
   - `applied_count`: 新規反映予定件数
   - `already_synced`: 既反映スキップ件数
   - `incomplete_skipped`: 未入力スキップ件数
   - `identity_failed`: 恒等式チェック NG 件数
   - `unresolved_rows`: `public.db` で特定できない行数
   - `failed_rows`: 恒等式 NG の詳細（行番号・`report_uid`・エラー内容）

   > `identity_failed > 0` の行は**絶対に推測補完せず**、行番号・`report_uid`・不一致理由をユーザーへそのまま報告する。

3. **Step B3: 本実行（`R7_verified.json` 更新＋シート `AC:AF` 書き戻し）**

   ```powershell
   D:\dev\Giin\.venv\Scripts\python.exe scripts/sync_muse_sheet_overrides.py --sync-overrides --execute
   ```

   `R7_verified.json` は `.json.tmp` 経由のアトミック置換で保存され、シート側 `AC:AF` には `反映済 (YYYY-MM-DD)` / `恒等式NG` / `未紐付` が書き戻される。

4. **Step B4: Stage 4 SSoT 再構築（`applied_count > 0` の場合のみ）**
   新規反映が 0 件ならスキップする。1 件以上ある場合は `political_funds_public.db` と公開 JS 成果物を再構築する。

   ```powershell
   D:\dev\Giin\.venv\Scripts\python.exe scripts/run_phase1_refresh.py --production --stage4-only
   ```

5. **Step B5: FundMesh ローカル自動更新（`applied_count > 0` かつ Step B4 成功後に自動実行）**
   `D:\dev\Giin\fundmesh` にて、更新済み `data/political_funds_public.db` からローカル用空間タイル JSON とローカル D1 を更新する。

   ```powershell
   Push-Location D:\dev\Giin\fundmesh
   try {
     D:\dev\Giin\.venv\Scripts\python.exe -u scripts/export_from_giin.py --target local
     if ($LASTEXITCODE -ne 0) { throw "export_from_giin failed: $LASTEXITCODE" }

     D:\dev\Giin\.venv\Scripts\python.exe -u scripts/seed_d1.py --fast-local
     if ($LASTEXITCODE -ne 0) { throw "seed_d1 --fast-local failed: $LASTEXITCODE" }
   } finally {
     Pop-Location
   }
   ```

   - `npm run sync:giin:local` および `npm run d1:seed:local` と等価です。
   - 初回やローカル D1 テーブル未作成エラーが出た場合のみ、先に `npm run db:migrate:local` を実行してから `seed_d1.py --fast-local` を再実行する。
   - **本番デプロイ制限**: `fundmesh/AGENTS.md` 規約に従い、`npm run deploy:prod` / `npm run deploy:no-db` / `npm run d1:seed:remote`（`--remote` 操作全般）は、ユーザーの明示的な指示があるまで**自動実行しない**。

6. **Step B6: 指標確認と結果報告**
   `data/political_funds_public.db` の最新指標（`0 円完全一致件数・割合`・`分母 0 残件`・`最大乖離額`）を算出して報告する。

   ```powershell
   @'
   from pathlib import Path
   from scripts.ci_muse_sync import compute_public_db_metrics
   import json
   print(json.dumps(compute_public_db_metrics(Path("data/political_funds_public.db")), ensure_ascii=False))
   '@ | D:\dev\Giin\.venv\Scripts\python.exe -
   ```

   報告に含める項目：
   - 同期件数（`applied_count` / `already_synced` / `incomplete_skipped` / `identity_failed` / `unresolved_rows`）
   - 恒等式 NG 行がある場合はその詳細（行番号・`report_uid`・不一致内訳）
   - Stage 4 再構築の実行有無
   - FundMesh ローカル更新（`export_from_giin.py --target local` / `seed_d1.py --fast-local`）の実行有無・結果
   - `political_funds_public.db` の全体指標（0 円完全一致率・分母 0 残件・最大乖離額）

### 一括オーケストレータ（`ci_muse_sync.py`）との使い分け

Step B1〜B4 と指標算出（および任意の `--append-top`）をまとめて実行したい場合は、`ci_muse_sync.py` も利用できます。ただし `ci_muse_sync.py` は FundMesh ローカル更新を行わないため、実行後に Step B5 を続けて実行してください。

```powershell
D:\dev\Giin\.venv\Scripts\python.exe scripts/ci_muse_sync.py --allow-gsheets-cli
```

- 既定では Service Account 必須（Fail-Fast）のため、ローカル OAuth（`gsheets` CLI）を使う場合のみ `--allow-gsheets-cli` を指定する。
- `identity_failed > 0` が検出されると終了コード `2` を返す。

---

## 安全ガード・不変条件

1. **破壊的シート操作の禁止**: `gsheets mutate delete-sheet` / `delete-rows` / `delete-cols` / `clear` / `delete` はユーザーの明示的な指示なしに絶対に実行しない。
2. **推測補完の禁止**: 恒等式チェック NG の行を AI の推測で書き換えたり `R7_verified.json` に直接登録しない。原本 PDF 目視および 6 つの会計恒等式 1 円完全一致を通過した確定値のみ登録する。
3. **既存 WIP の保護**: コミット・Push まで行う場合に作業ツリーへ他タスクの未コミット変更があるときは、専用 `git worktree` で隔離し、`Drops.md` も同一コミット／PR で更新する。
4. **本番リモート操作の制限**: FundMesh の本番デプロイ（`--remote` D1 シード・`wrangler deploy`）は、明示的な指示があるまで自動実行しない。
5. **共有 ABR サーバーの保護**: `scripts/start_abr_server.py --stop` は無断実行しない。
