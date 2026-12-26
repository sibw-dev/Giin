# Giin / FundMesh / 政治資金データ基盤 実装済 Drop アーカイブ (DROPS.md)

> 最終更新: 2026-12-26  
> 運用規約は [GLOBAL_RULES.md](file:///C:/Users/m03k0/.gemini/antigravity/rules/GLOBAL_RULES.md) 第3章7項、および [AGENTS.md](file:///d:/dev/Giin/AGENTS.md) に準拠します。  
> 完了した個別施策単位を **「Drop（ドロップ）」** としてアーカイブ管理します。未着手・進行中の将来構想テーマ（Track）およびロードマップは [TRACKS.md](file:///d:/dev/Giin/TRACKS.md) を参照してください。  
> **運用ルール**: 実装完了した施策は本ファイルの 1. 実装済 Drop一覧（Drop ID・完了日・施策名 のみ）および 2. アーカイブ：実装済み一覧（詳細）（主な変更対象・到達成果・定量数値・補足事項）へ記録し、対応する完了済み Track / CR ID は [TRACKS.md](file:///d:/dev/Giin/TRACKS.md) から削除します。  
> 本ドキュメントは、**[DP]（政治資金データ基盤）**・**[FM]（FundMesh：政治資金ネットワーク可視化）**・**[GI]（Giin：国会議員属性ダッシュボード）** の3領域を横断管理する実装履歴正本です。

---

## 1. 実装済 Drop一覧（Drop 1 〜 Drop 189）

| Drop ID | 完了日 | 施策名 |
|:---:|:---:|:---|
| **Drop 189** | 2026-12-26 | **`[DP]`/`[FM]` `u7054` 日本保守党本部優先紐付＋`^会費$` 縦罫線/3分割日付/住所ハイフン誤爆 L0.5 恒久修正＋小計スパイク・`u9691 form_05`（`54,720,000` 完全一致）・`u2455 form_16`・`purpose_raw` 復元・`(4b)` `pname:` 名義差拡張** — **`matched 6,812 → 6,862 (+50)`・非一致 `ABS(diff) ¥25.40B → ¥25.09B (-¥309M)`・`科目差 ¥119.36M → ¥71.78M (-39.9%)`・`名義差 7 → 17 (+10)`・P1/P2 残余 A-2 `25 → 17 (-82.8% vs Drop 187)`・小計 `ABS(diff) ¥2.10T → ¥243.43B (-88.4%)`**・`0円完全一致 18,537 / 21,333` 維持・コスト `\$0` |
| **Drop 188** | 2026-12-26 | **`[DP]`/`[FM]` 団体間突合 5区分 MECE 拡張（新区分 `科目差`・`名義差`）＋A-2 パターン一括是正（`form_07` 継続頁 `615` 行再分類・事業対価除外・`E 本維新の会` 補正・`form_05/07` 短縮支部解決・括弧代表者紐付）＋`u9691` 連結日付/小計スパイク L2 修復** — **`matched 6,646 → 6,812 (+166)`・非一致 `ABS(diff) ¥27.42B → ¥25.40B (-¥2.02B)`・P1 `matched 674 → 739 (+65)` / `片側漏れ 210 → 145 (-65)`・P1/P2 残余 A-2 `99 → 25 (-74.7%)`・小計 `ABS(diff) ¥12.37T → ¥2.10T (-83.0%)`**・`0円完全一致 18,537 / 21,333` 維持・コスト `\$0` |
| **Drop 187** | 2026-12-26 | **`[DP]`/`[FM]` 案A（団体間突合 3区分 `一致/法定基準差/要解消` ＋ 非一致内訳 MECE 4区分 `金額不一致/片側漏れ/未データ化/相手先欠落`・原本ミス除外）一括反映 ＋ P1/P2 `片側漏れ`・`相手先欠落` Shift-Left 解消（L0 2段セル/文字幅取消線・`508` 頁局所再 OCR・`form_05` `57/59` 冊復旧・L1 再分類 `13,757` 行/一意前方一致 `583` 件）** — **`matched 6,460 → 6,646 (+186)`・P1 `matched 550 → 674 (+124)` / `片側漏れ 276 → 210 (-66)` / `金額不一致 892 → 838 (-54)`**・`0円完全一致 18,537 / 21,333` 維持・コスト `\$0` |
| **Drop 186** | 2026-12-26 | **`[DP]`/`[FM]` 政党（P1）・政治資金団体（P2）と資金授受のある未データ化 `5` 団体（`49` 頁）全件データ化＋`run_batch.py` `import sqlite3` 修正＋`TRACKS.md` Matrix 非一致内訳 6 区分拡張** — **P1/P2 相手先の未データ化（R7 PDF あり）`0` 件達成**・`5/5` 全件 `0円完全一致`（`18,532 → 18,537 / 21,333`）・団体間突合 **`matched 6,458 → 6,460 (+2)`**・コスト `\$0` |
| **Drop 185** | 2026-12-26 | **`[DP]` Muse `Description` シート未反映 5 点をローカル `L0 / L0.5` へ統合（福岡 `本頁上記の小計`・石川/大阪/神奈川 `REC No.`＆宮城/宮崎丸数字除去・90°回転頁自動補正・栃木空欄 `本年の収入額`＆大分 `donation_subtotal`・鹿児島 `資産の状況`＆秋田/山形枝番）** — Phase 5 全国ローカル OCR 前の都道府県様式網羅性強化（コスト `\$0`・全体再 OCR ゼロ） |
| **Drop 184** | 2026-12-26 | **`[DP]` 6 層パイプライン責務境界 Shift-Left リファクタリング ①〜⑥＋`AGENTS.md` §3.1 層別責務契約・アンチパターン明文化** — `amount_repairs.py` 抽出（`details.py` 明細＋小計直適用・`inserters.py` 再エクスポート互換）、`form_13.exp_grants` ＆ `form_02` 番号コード/結合党費/単位枠修正、ditto/小計/非エンティティ述語＆政党/団体 OCR 誤読補正（`大分県目田市` 保護）の `cleansing/name.py` 単一 SSoT 化、`extractor.py` `page_category`/`structured_json`（`1,2,13,17,20`）完結保存＆`sync.py` 既定 `allow_pdf_fallback=False`、`recognize_cell_topk` ＋一意性ガード付き `identity_solver` 配線（コスト `\$0`・全体再 OCR ゼロ） |
| **Drop 183** | 2026-12-26 | **`[DP]`/`[FM]` `exact_but_lost_amounts=133` ＆ `no_subtotal=1,091` 解消（`details.py` `この頁のハ` / 融合フッタ拡張・L2 `P10/P11` 修復・`subdivide_tall_bands=True` Pass 1b ＆ `false_zero_blocked` ガード付き局所再 OCR `1,145` 頁＋Stage 4/ローカル FundMesh 同期）** — 小計一致率 **`67.80% → 70.66%`（`4,774 / 6,756`・不一致 `2,198 → 1,982`［2,000 割れ］・`ABS(diff) ¥1,093.1B → ¥962.4B`［¥1 兆割れ］）**・`0円完全一致 86.9%` 維持・団体間突合 **`matched 6,457 → 6,458 (+1)` / 非一致 `ABS(diff) -¥17.8M`**・コスト `\$0` |
| **Drop 182** | 2026-12-26 | **`[DP]`/`[FM]` 明細頁小計アンマッチ解消（`details.py` 脚注除去・`ハ記/ハ言/ハ計` ＆ `skip_date_detection` 拡張・L2 P1〜P9 修復＋`RapidOcrEngine(intra_threads=2)` 全残余 `2,862` 不一致頁 局所再 OCR＋Stage 4/ローカル FundMesh 同期）** — 小計一致率 **`55.04% → 67.80% (+12.76pt)`**（`4,628 / 6,826`・不一致 **`3,261 → 2,198` (`-32.6%`)**・`ABS(diff)` **`¥2,042.8B → ¥1,093.1B` (`-46.5%`)**）・`0円完全一致 86.9%` 維持・団体間突合 **`matched 6,451 → 6,457 (+6)` / 非一致 `ABS(diff) -¥16.6M`**・コスト `\$0` |
| **Drop 181** | 2026-12-26 | **`[DP]` `RapidOcrEngine` 既定値を `PPOCRV6` / `small`（`LangRec.JAPAN`）へ修正＋明細頁小計行混入パーサ修正（`このの計`/ピリオド桁区切り/融合フッタ `この計 その他の支出`/`その他の寄付`）＋明細頁小計アンカー監査 `other_aggregate` 除外** — 実 PDF 4 頁 **8/8（NDL/V6-S 両系 `diff=0`）**・明細頁小計一致率 **`23.4% → 55.0%`（`3,992 / 7,253`・`+2,292` 頁、`form_15`: `61.1%`）**・コスト `\$0` |
| **Drop 180** | 2026-12-26 | **`[DP]` OCR パイプライン優先度 1〜6 一括実装（層別ゴールドセット `n=240`＋PARSeq Top-K ＆一意性ガード付き 6 恒等式ソルバ＋Gemini Tier 2 高 DPI PNG/表クロップ/暗黙キャッシュ最適化＋HSV 朱肉除去 2 パス＋明細頁小計アンカー監査＋`rapidocr 3.10.1` 日本語化＆`TableCenterNet` 遅延フォールバック）** — ゴールドセット生 OCR 基準 **`26.8%` (`64/239`・`dual_column_pref 0.0%`)**、明細頁小計監査 **`1,700 / 7,253 (23.4%)`**（`5,553` 頁 CSV 特定・コスト `\$0`） |
| **Drop 179** | 2026-12-26 | **`[DP]`/`[FM]` `batch.db` ↔ `base.db` `entity_sequences` 双方同期・非破壊衝突ガード恒久実装＋衝突 `677` 件無損失復元・`1,075` 明細行再採番＋新規同期 P6/P7 5 団体 PNG 目視確定** — **P1/P2/P3/P4/P6/P7 すべて `データ調整中 0.0%` 完全ゼロ化達成**・**`0円完全一致 18,532 / 21,328 (86.9%, +5)`**・**`matched 6,361→6,451 (+90)`**・**非一致総 `ABS(diff) ¥26.70B→¥26.09B (-¥610.1M)`**・`u=21337` 愛媛誤リンク `0` 件・コスト `\$0` |
| **Drop 178** | 2026-12-26 | **`[DP]`/`[FM]` 団体間不一致 抜本改善 **Step 3**＋残余 P4 4 冊完全解消＋新分類「**原本記載ミス (`source_error`)**」UI/API/集計分離＋上位未データ化相手先 `45` PDF/`743` 頁 ローカル OCR** — **P1〜P4 すべて `データ調整中 0.0%` 完全ゼロ化達成**（`政党の支部`: 一致 `8,001`/原本ミス `2`/調整中 `0`）・**`0円完全一致 18,527 / 21,328 (86.9%, +22)`**・`u4478`/`u982` 確定・`u4911`/`u11039` 分離・`f15` 縦罫線 `'1 '` 誤膨張 `-¥130M`・`u9416` 重複頁 `-¥59.07M`・`電機連合→国民参比1 ¥30M`／`公明党兵庫→公明党 ¥18.99M` 完全一致・コスト `\$0` |
| **Drop 177** | 2026-12-26 | **`[DP]`/`[FM]` 団体間不一致 抜本改善 **Step 2**（柱 2：`form_13.exp_grants` `raw_text` 補完 `+4,062`［主要 7 本部全件］・日付連結金額除去・集計/総括漏出再分類・重複頁 dedup・`NULL` クリーン枠復元［`f15`: `¥80M` 含む `95` 行 / `f16`: 末尾 `' 1'` ガード適用後 `148` 行 `+¥1.43B`］・`batch.db→base.db` `form_07` 回収 `122` 冊/`+¥1.18B`・PNG 目視 `u=9459`/`u=1784`）— **`matched 6,224→6,365 (+141)`・`自民→現地プロジェクト実施部 ¥158M`／`公明党高知→公明党 ¥6.21M`／`自民茨城連→守谷支部 ¥555k` 完全一致・`form_05 > summary` 超過 `-50.1%`・非一致総 `ABS(diff) ¥27.22B→¥26.72B`・`0円完全一致 86.9%` 維持・コスト `\$0`** |
| **Drop 176** | 2026-12-26 | **`[DP]`/`[FM]` 団体間不一致 抜本改善 **Step 1**（柱 1 取引性質別フィルタ・柱 3 `form_15×16` 相互検証［`225` 行＋ETL `6` 行］／中段 3 桁枠復元／ドット `.0000.`＆日付番地連結［`101` 行］／3 列日付 ditto［`83` 行］・柱 4-①② 他県同名 `1,157` 分離／過年度重複報告書除外）— **`立憲→立憲東京` `matched ¥150,676,000`・`全国商工→自民熊本参1` `matched ¥4,500,000`・`amount_mismatch 3,751→3,522 (-229 / ¥11.92B→¥10.97B, -7.9%)`・非一致総 `ABS(diff) ¥28.83B→¥27.22B (-723 / -5.6%)`・P1 `matched 500→545 (+45 / 3.11倍)`・`0円完全一致 86.9%` 維持・コスト `\$0`** |
| **Drop 175** | 2026-12-26 | **`[DP]`/`[FM]` 残余 `form_05` 局所再 OCR（`96` 報告書 / `235` 頁 → `32` 件更新・`+¥895.6M`・`>=¥10M かつ <50%`: `28` 件 / `¥900.5M`）＋団体間 ditto 整合（`1,938` 行）・二重余剰ゼロ/`.0000`/`| 100 |` 単位枠除去（`32` 行 `-¥1.74B`）・PNG 目視 5 件修復（`-¥636.6M`）— **`matched 6,216 → 6,232 (+16)`・`amount_mismatch diff ¥12.98B → ¥11.92B (-8.2%)`・非一致総 `ABS(diff) ¥31.07B → ¥28.83B (-7.2%・¥30B 割れ)`・P1 `500`（`2.86倍`）・`共産京都→与謝` 完全一致・`0円完全一致 86.9%` 維持・コスト `\$0`** |
| **Drop 174** | 2026-12-26 | **`[DP]`/`[FM]` 受取側 `form_05` 欠落上位 `208` 報告書（`¥6.46B`）の 100% ローカル（`\$0`）系統的修復（`batch.db` 未同期回収 `79` 件＋プロジェクション法デスクュー・valley-scored `k` 分割・幅広桁ボックス圧縮 `compact_wide_digit_cell`・空白/3分割日付＆`'11'` ditto 継承＋5 ワーカー局所再 OCR `118` 件＋監査 7 行是正）— **欠落上位 `208 → 56` 件（`-73.1%` / `¥6.46B → ¥2.18B`）・`matched 6,162 → 6,216 (+54)`・`amount_mismatch diff ¥13.24B → ¥12.98B`・P1 `472 → 498`（`2.85倍`）・`0円完全一致 86.9%` 維持・コスト `\$0`** |
| **Drop 173** | 2026-12-26 | **`[DP]`/`[FM]` Phase A Pass 4 `form_16` 金額破損重複除去（`945` 行）・団体間貸付/返済の突合除外・`1 1 1` 短 `g2`/`1d 1` 垂直罫線修復（`619` 行 `-¥8.96B`）・中段カンマ余剰 `0`（`5` 行 `-¥90M`）・`form_07` 単桁枠復元（`157` 行 `+¥86.1M`）・`9618 p.113` 全面 X 抹消頁＆フッター再分類 — **`石丸→再生の道 ¥50M` 完全一致・`matched 6,111 → 6,162 (+51)`・総 `actionable diff ¥34.41B → ¥31.91B (-7.3% / Drop 169 比 -78.5%)`・P1 `472`（`2.70倍`）・コスト `\$0`** |
| **Drop 172** | 2026-12-26 | **`[DP]`/`[FM]` カンマ末尾余剰 `0` 10 倍膨張修復（`705` 行 `-¥6.90B`）・令和 7 年号混入修復（`159` 行 `-¥442.6M`）・5 群/`1 d 1` 垂直罫線修復（`25` 行 `-¥9.08B`）・`form_05` 日付復元 `6,169` 行/漏出金額修復・維新 `NULL` 復元 `+¥240M`＆`国会議員団` ノイズ除去 — **`matched 5,930 → 6,111 (+181)`・`amount_mismatch diff ¥21.29B → ¥14.68B (-31.0%)`・総 `actionable diff ¥43.13B → ¥34.41B (-20.2% / Drop 169 比 -76.9%)`・コスト `\$0`** |
| **Drop 171** | 2026-12-26 | **`[DP]`/`[FM]` `_EntityIndex` 構造衝突遮断（`30,019` 件）・3 群/単位付き垂直罫線膨張修復（`342` 行＋PNG 目視 1 行 `-¥41.04B`）・強化版 `その16` 重複除去（`14,075`＋`1,877` 行 / `222` 頁）・`name_raw` 県矛盾 `72` 行修復・`の14/15/16` ヘッダ漏れ `29` 行再分類・`連合[公令合金]→連合会` 補正 — **`matched 5,858 → 5,930`・`amount_mismatch diff ¥35.70B → ¥21.29B (-40.4%)`・総 `actionable diff ¥61.19B → ¥43.13B (-29.5%)`・コスト `\$0`** |
| **Drop 170** | 2026-12-25 | **`[DP]`/`[FM]` 団体間突合アンマッチ抜本解消 5 大構造修正（`form_16` vs `form_15` 重複 `13,508` 行＋誤分類 `その16` `159` 頁 `1,528` 行除去・垂直罫線誤読 `96` 行 `-¥963.13 億`＋目視 8 異常行修復・日付/相手先復元 `f14=46`/`f15=2,166`/`f16=13,733`・小計フッター `960` 行再分類・OCR 補正＆個人誤タグ遮断）— **`matched 3,570 → 5,858 (+64.1%)`・総 `diff_amount ¥148.62B → ¥61.19B (-58.8%)`・P1 `175 → 365 (2.09 倍)`・コスト `\$0`** |
| **Drop 169** | 2026-12-25 | **`[FM]`/`[DP]` ローカル FundMesh 同期高速化 第2弾（対策 A+B+C：`--reuse-layout` 閾値バグ修正＋`ledger_layout` 全 254,186 ノード座標キャッシュ・`orjson` 導入＋台帳 `v2` ゼロ JSON 高速ハッシュ／旧 `v1` 互換・Miniflare SQLite `1 GiB` キャッシュ＆PK整列＆ゼロ差分スキップ）— `1,034.82s → 34.99s`（29.6 倍高速化）・コスト `\$0`** |
| **Drop 168** | 2026-12-25 | **`[DP]`/`[FM]` `政党の支部` 未データ化 `1→0 (100.0%)`（`build_r7_org_catalog.py` 非 R7 年度 PDF スキップ）・`資金管理団体` 調整中 `3→0 (0.0%)`（表紙誤読修正）・`政党の支部` 調整中 `14→4 (0.1%)`（残全件原本不整合）・`その他の政治団体（総務省）` 調整中 `49→0 (0.0%)`（全 49 冊 6 恒等式一致化・`0円完全一致 18,505 / 21,283 (86.9%)`・コスト `\$0`）** |
| **Drop 167** | 2026-12-25 | **`[DP]`/`[FM]` `政治資金団体` 残余 27 ペア徹底解消（`_KOKUMIN_SEIJI_KYOKAI_RE` 先頭アンカー化・`_EntityIndex` `SequenceMatcher >= 0.55` 衝突遮断・`exact_org_eid` 優先・和文月日 L2 **`598` 行復元**・`u9410`＋送金側 6 冊原本目視修復）＋新規データ化 `10` 冊 `form_02`/`form_13` 完全一致化（**`21/21` 全冊 `0円完全一致`・全体 `18,443 / 21,283 (86.7%)`・`matched 3,531 → 3,570`・`政治資金団体 matched 76 → 92`／要解消 `27 → 16`・コスト `\$0`**）** |
| **Drop 166** | 2026-12-25 | **`[DP]`/`[FM]` `政治資金団体` 団体間突合ペア抜本解消（`form_14/15` 汎用 `raw_text` 復元で相手先 `33,177` 行・日付 `34,072` 行・金額 `11,823` 行回復、`国民政治協会` 都道府県支部統合、`法人その他の団体` 非政治団体除外、原本目視修復、未データ化相手先 `21` PDF `280` 頁ローカル OCR → **全体 `matched 2,778 → 3,531` `+753`・`政治資金団体 matched 29 → 76`・要解消 `72 → 27` `-62.5%`・`counterparty_missing 34 → 2`・コスト `\$0`**）** |
| **Drop 165** | 2026-12-25 | **`[DP]`/`[FM]` `form_17` 単調昇格バグ根治＆4団体再同期（`国民政治協会`/`参政党`/`自民大阪府連`/`共産豊中`）・3桁区切り罫線 `>=4`桁セル＆西暦 `'20'` 混入 L2 体系修復（`372` 金額・`549` 日付・既存完全一致 `6,569` 行保護）・`政治資金団体` 突合 `matched 1 → 29`（`国民政治協会→自民 ¥2.3B` 13tx・`未来創造党→あけど亮太後援会 ¥3.0M` 10tx・全体 `2,745 → 2,778`・コスト `\$0`）** |
| **Drop 164** | 2026-12-25 | **`[DP]`/`[FM]` 政治団体名 OCR 誤読補正（`目田氏主/目田氏王` 等・`大分県目田市` 保護）・`batch.db` 由来連番 `entity_id` 衝突根治（`8,845` 件遮断）・7 安全ガード付き `(日付, 金額)` 決定論的突合（`matched 2,525 → 2,745` `+220` ペア・クラスタ表示統一 `6,956` 行・コスト `\$0`）** |
| **Drop 163** | 2026-12-25 | **`[FM]` ローカル FundMesh 同期高速化（案 3：`d1_ledger` 一括差分反映＋`seed_d1` チャンク集約＋`--direct-local-sqlite` 直接投入＋`disc_radii` 200 単位量子化＋`--reuse-layout`）— 全体 **`493.46s → 149.70s`（3.3 倍）**／D1 投入 **`336.80s → 9.07s`（全件 37.1 倍）・`0.02s`（ゼロ差分）**／コスト `\$0`** |
| **Drop 162** | 2026-12-25 | **`[DP]`/`[FM]` Phase 4 Wave 3D：P4 `政党の支部` `1万円未満` `873` 件 Batch API 検証（`791` 件自動反映［案 A 昇格 `12`］・`82` 件 Muse 送付ゼロで全件直接 PDF 目視確認 → `81/82` 反映・`1` 件保留［`UID=11039`］・計 **`872/873 (99.9%)`**・実費 `\$9.724958`）→ **P4 `政党の支部` 調整中 `14 / 7,900 (0.2%)`・`0円完全一致 86.6%`・調整中 `2,838 / 20,714 (13.7%)`** |
| **Drop 161** | 2026-12-25 | **`[DP]`/`[FM]` Phase 4 Wave 3C：P4 `政党の支部` `1万〜10万円` `747` 件 Batch API 検証（`711` 件自動反映［案 A 昇格 `16`］・`36` 件 Muse 送付ゼロで全件直接 PDF 目視確認 → `35/36` 反映・`1` 件保留［`UID=4911`］・計 **`746/747 (99.9%)`**・実費 `\$8.19483`・`0円完全一致 82.5%`・調整中 `3,704 / 20,714 (17.9%)`・P4 `11.1%`）** |
| **Drop 160** | 2026-12-25 | **`[FM]` `/venues` ピン選択後の InfoWindow `×` 閉じ・選択解除時に地図ズーム・中心位置を維持するよう修正（`MapViewportFitter` `useEffect` 分離）& 本番反映（本番 DB 除外）** |
| **Drop 159** | 2026-12-25 | **`[DP]`/`[FM]` Phase 4 Wave 3B：P4 `政党の支部` `10万〜100万円` `1,006` 件 Batch API 検証（`944` 件自動反映［案 A 昇格 `54`］・`62` 件 Muse 送付ゼロで全件直接 PDF 目視確認 → `61/62` 反映・`1` 件保留［`UID=2561`］・計 **`1,005/1,006 (99.9%)`**・実費 `\$12.26926`・`0円完全一致 79.0%`・P4 `20.4%`・P6 `1` 件）** |
| **Drop 158** | 2026-12-25 | **`[DP]`/`[FM]` Phase 4 Wave 3A：P4 `政党の支部` `100万〜1,000万円` `434` 件 Batch API 検証（`393` 件自動反映［案 A 昇格 `77`］・`41` 件 Muse `1562〜1602` 行追記・`identity_fail=0`・実費 `\$7.144299`）＋`maxOutputTokens=8192` & 巨大整数 `ValueError` 防御（`0円完全一致 74.1%`・P4 `1M〜10M 435 → 42`）** |
| **Drop 157** | 2026-12-25 | **`[DP]` Muse `Description` 新規様式 4 件取り込み（`91 → 95` 件：富山・大阪電子申請・千葉符号なし・徳島点線）& `verify_reports_gemini.py` `--org-category` フィルタ追加（Wave 3 見積り整備・コスト `\$0`）** |
| **Drop 156** | 2026-12-25 | **`[DP]`/`[FM]` Muse シート更新分 `370` 件反映（`1191〜1561` 行中心・`identity_failed=0`）→ P3 `国会議員関係政治団体` 調整中完全ゼロ化（`0 / 2,813`）・P6 `資金管理団体` `2 / 3,897 (0.1%)`・`0円完全一致 72.3%`・団体調整中 `6,000` 割れ（`5,848 / 20,714`）（コスト `\$0`・ローカル FundMesh 同期済）** |
| **Drop 155** | 2026-12-25 | **`[DP]`/`[FM]` 住所 OCR/旧字体エッジケース補正（`靑→青`・`睛海→晴海`・`東喜喜→東京都`・先頭孤立数字除去等）＋L2 `45` 行追加修復・`dining_venues` 他県誤変換ゼロ化（`67 → 0` 件）& 本番反映（本番 DB 除外）** |
| **Drop 154** | 2026-12-25 | **`[DP]` Muse 実務 SOP v2 出力形式補足（`status`/`source_pages`/`checks` 互換拡張・`needs_part2` Tier 2 スキップ）& `Description` シート再同期（`89 → 91` 件・青森/鹿児島印字変種追加）（コスト `\$0`）** |
| **Drop 153** | 2026-12-25 | **`[DP]`/`[FM]` ABR 都道府県省略区名（`港区`/`中央区`/`北区`）東京判別ガード実装＋`base.db` L2 `3,527` 行修復・`dining_venues` 再生成（他県誤変換 `67 → 1` 件）& 本番反映（本番 DB 除外）** |
| **Drop 152** | 2026-12-25 | **`[DP]`/`[FM]` Phase 4 Wave 2：P6 `資金管理団体` `875` 件 Batch API 検証（`571` 件自動反映［案 A 昇格 `47`］・`304` 件 Muse `1258〜1561` 行送付・`identity_fail=0`・実費 `\$7.675941`・`0円完全一致 70.6%` 突破／P6 `22.5% → 7.8%`）** |
| **Drop 151** | 2026-12-25 | **`[DP]`/`[FM]` `/venues` 飲食店全件 GSI ジオコード化（`247 → 2,001 / 2,052`・`97.5%`）＋`@googlemaps/markerclusterer` 導入 & 本番反映（本番 DB 除外）** |
| **Drop 150** | 2026-12-25 | **`[DP]`/`[FM]` Phase 4 Wave 1：残余 P3 未送付 `259` 件 Batch API 検証（`207` 件自動反映・`52` 件 Muse `1206〜1257` 行送付・`identity_fail=0`・実費 `\$2.165256`）＋Drop 140 案 A 厳密昇格 `10` 件（P3 調整中率 `9.5% → 2.0%`）** |
| **Drop 149** | 2026-12-25 | **`[FM]` ナビ・見出し・共有文言の「会合・飲食店」→「飲食店」変更および食べログリンク完全撤去 & 本番反映（本番 DB 除外）** |
| **Drop 148** | 2026-12-25 | **`[FM]`/`[GI]` ツール名を「メクル（Mekuru） — 政治資金フロー可視化」へ変更・区分選択フィルタ（政党／収入・支出／支出区分）廃止・スマホでナビが見切れる問題の解消・上部メニュー折りたたみ（全 4 ページ・`localStorage` 永続化）・読込統計をページ最下部へ移動 & 本番反映（本番 DB 除外）** |
| **Drop 147** | 2026-12-25 | **`[DP]`/`[GI]`/`[FM]` `AGENTS.md` に SpannerCG / ローカル Spanner Omni 活用規約（4.3 節）を追加** |
| **Drop 146** | 2026-12-25 | **`[DP]`/`[FM]` 任意 Wave 3C ローカル再 OCR（非 P3/P6 `4,871` 件 → 改善 `1,503`・`exact0=520`・`-¥1.43 億`）＋`f13.expense_grand_total` 5 倍膨張ガード（`>=1,000万円` `0` 件復帰）＋L2 カスケード（`0円完全一致 +528`・調整中 `7,000` 団体割れ・コスト `\$0`）** |
| **Drop 145** | 2026-12-24 | **`[DP]`/`[GI]`/`[FM]` SpannerCG（Spanner Code Graph）ローカル Spanner Omni 導入・`spannercg.json` 追加・`.gitignore` `.spannercg/` 除外・Antigravity MCP 連携** |
| **Drop 144** | 2026-12-24 | **`[DP]`/`[FM]` `/quality` へ属性別・優先順位別 Matrix 表、時系列推移折れ線グラフ（5 時点）、MECE 4区分×6品質階層 積み上げ面グラフを追加 & 本番反映（本番 DB 除外）** |
| **Drop 143** | 2026-12-24 | **`[DP]`/`[FM]` 低コスト全件整備 Phase 3（`CR-BA-05`）：L0 画像前処理強化（短縦破線除去・結合セル分割・`single_digit`/`amount` マスク配線）＋マルチデバイス対象頁再 OCR＋L2 カスケード（延べ `3,313` 件再 OCR → 改善 `1,226` 件・`0円完全一致 +244` 件・乖離削減 `-¥12.02 億`・コスト `\$0`）** |
| **Drop 142** | 2026-12-24 | **`[DP]`/`[FM]` 低コスト全件整備 Phase 2：決定的 L2 修復 7 ルール実装・全量適用（改善 `304` 件・`0円完全一致 +183` 件・`-¥2.73 億`・OCR ゼロ・コスト `\$0`・P6 調整中 `1,000` 件割れ）** |
| **Drop 141** | 2026-12-23 | **`[DP]` 低コスト全件整備 Phase 1：Gemini Tier 2 無駄省き（`all_zero`/`zero_vs_positive_db` スキップ）& 案 A `magnitude_ratio` 2 段階独立一致昇格ガード実装＋`TRACKS.md` 5 Phase 方針改定（コスト `\$0`）** |
| **Drop 140** | 2026-12-23 | **`[DP]`/`[FM]` Gemini Batch API（50% OFF）ルート＋片側限定モード実装 & 残余 P3 `10万〜100万円` `123` 件検証・反映（`108` 件自動反映・`15` 件 Muse `1191〜1205` 行送付・実費 `\$1.283134`・P3 調整中率 `13.7% → 9.9%`）** |
| **Drop 139** | 2026-12-23 | **`[DP]` Gemini 検証基盤 Phase 2 実行完了（`CR-GV-02`）：残存未分類 `4,273` 頁の `gemini-decision-2` 様式分類＆`page_jobs.form_no` 恒久キャッシュ反映（`3,768` 頁更新・実費 `\$0.510559`）& `TRACKS.md` 属性別・優先順位別 Matrix 最新化・冒頭移設** |
| **Drop 138** | 2026-12-23 | **[DP]/[GI]/[FM] Drops.md を TRACKS.md（1・2節）と DROPS.md（3・4節）へ分離 & リポジトリ内参照リンク更新** |
| **Drop 137** | 2026-12-23 | **`[DP]` Gemini 検証基盤 Phase 2（`CR-GV-02`）：`gemini-decision-2` 残存未分類ページ様式分類スクリプト & オフライン単体テスト実装（P3 `292` 頁 `~\$0.029` / 全量 `4,273` 頁 `~\$0.419`）** |
| **Drop 136** | 2026-12-23 | **`[DP]`/`[CI]` GitHub Actions `ci-tests.yml` 失敗修正（`httpx` 依存追加・遅延 import 化）& `AGENTS.md` Push 後 CI 確認必須化** |
| **Drop 135** | 2026-12-23 | **`[DP]` Gemini 検証基盤 Phase 1 完了：`page_jobs.form_no` 非破壊同期ガード・`batch.db` バックフィル `4,504` 頁修復・`select_summary_pages` `page_jobs` 一次参照化・分冊判定/並列予算予約ガード（Pilot C Run 2 有効 `22/22=100.0%` 記録）** |
| **Drop 134** | 2026-12-22 | **`[DP]` Gemini API 検証ルートへ Muse 実務 SOP 15 条＋誤読 6 例＋`Description` タブ都道府県様式辞書（`89` 件 / 46 都道府県＋総務省）統合 & `select_summary_pages` 連鎖修正・分冊判定・`source_error_note` 対応** |
| **Drop 133** | 2026-12-22 | **`[DP]` Gemini API（`gemini-3.5-flash-lite` → `gemini-helium`）による Muse チェック自動化ルート基盤実装 & オフライン検証（課金ガード・思考トークン課金・6恒等式＋全ゼロ/極端桁乖離ガード・パイロット3設定比較）** |
| **Drop 132** | 2026-12-22 | **`[DP]`/`[FM]` Muse `[Step2-P3-1M]` 全 `149` 件反映（全報告書 `>=1,000万円 0` 件・P3 `>=100万円 0` 件・`0円完全一致 +149`・国会議員関係団体 `532→385`）** |
| **Drop 131** | 2026-12-22 | **`[DP]`/`[FM]` Step 1 完了 & Step 2 推進：Muse `184` 件反映（`C1` 再ゼロ化・`>=1,000万円 134→1`）・決定的 L2 修復（`-195` 件 / `-¥7.80億`）・P3 Dual-Pass 再 OCR（`137/566` 改善 / `-¥6.51億`）・残余 P3 `>=100万円` `149` 件 Muse 追記** |
| **Drop 130** | 2026-12-22 | **`[DP]`/`[FM]`/`[GI]` Muse `C2` 全 `153` 件反映（`0円完全一致 +153`・`C2 276→134`）・Plan E-1 新規 `P1` `49` 件 & `C2` `135` 件 Muse 追記・本番 `--no-db` 反映（`fundmesh.sibw.dev` / `giin.sibw.dev`）** |
| **Drop 129** | 2026-12-22 | **`[DP]`/`[FM]` Plan E-1 完了：`--fund-only` 追加 & 未データ化 `資金管理団体` `9,334` 団体（`9,352` PDF / `61,156` ページ）ローカル OCR 全件データ化（`undigitized=0` / コスト \$0・報告書 `+6,789` / `0円完全一致 +3,725`）** |
| **Drop 128** | 2026-12-21 | **`[DP]`/`[FM]` 片側 0 円政治団体 `1,189` 件の Dual-Pass 再 OCR＋Pattern B2 修復（片側 0 円 **`-106` 団体**・`0円完全一致 +69`・乖離削減 **`¥3.37 億`**）** |
| **Drop 127** | 2026-12-21 | **`[FM]` ローカル更新パイプライン高速化（`sync_local_fast.py` 自動差分 & `dist/data` 同期、二重 `json.dumps` 排除・並列集計・差分書込・`seed_d1.py` 直接初期化・TS 増分ビルド）** |
| **Drop 126** | 2026-12-21 | **`[FM]` `/venues` 政治団体クリック時の資金フロー詳細遷移修正（`onOpenNodeInFlow` 配線）& `AGENTS.md` 本番デプロイ既定（本番 DB 除外）明文化・本番反映** |
| **Drop 125** | 2026-12-21 | **`[DP]`/`[FM]`/`[GI]` `C2 (>= 1,000万円)` 全 `153` 件の Muse 追記（`705〜857` 行）& 本番反映（`fundmesh.sibw.dev` `--no-db` / `giin.sibw.dev` Pages 直接反映・本番 D1 操作ゼロ）** |
| **Drop 124** | 2026-12-21 | **`[DP]`/`[FM]` `dining_venues` の `main` 統合 & `/venues` UI 改善（初期未選択・再クリック解除・縦スクロール対応）・本番反映** |
| **Drop 123** | 2026-12-21 | **`[DP]`/`[FM]` Plan C 第2弾：Muse Priority 1 全 `48` 件反映（`資金管理=1 × 国会議員関係=1` 再ゼロ化達成）・決定的 L2 修復 4 パターン（`0円完全一致 +128`・`C2 >=1,000万円 -9`）・`py_compile` `.venv_npu` 除外高速化** |
| **Drop 122** | 2026-12-21 | **`[FM]` Google Maps API キー管理一元化（`vite.config.ts` `envDir: '..'`）・GCP キー制限設定（HTTP リファラー＆Maps JS API 限定）・CI シークレット連携** |
| **Drop 121** | 2026-12-21 | **`[DP]`/`[FM]` 開発優先度改定（Plan C → Plan D & 夜間 Plan E-1）・既存 L2 再パース適用（`0円完全一致 +25`）・Priority 1 残余 `48` 件の Muse 追記** |
| **Drop 120** | 2026-12-21 | **`[DP]`/`[FM]` カタログ混在フラグ是正（岐阜・長崎）& 未データ化 `国会議員関係政治団体` `404` 団体ローカル OCR 全件データ化（`undigitized: 862 → 0`・コスト \$0）** |
| **Drop 119** | 2026-12-21 | **`[DP]` 軽量 CI 依存パッケージに `openpyxl` を追加（`test_template_form_specs.py` 合格化）** |
| **Drop 118** | 2026-12-21 | **`[DP]`/`[FM]` CI 修正（`test_pipeline_batch.py` の `ndlocr-lite` モック化、CI Node.js 24 移行）** |
| **Drop 117** | 2026-12-21 | **`[DP]`/`[FM]` CI 修正（`consolidate_pdf_storage.py` Windows 8.3 短縮パス正規化、CI Node.js 22 移行）** |
| **Drop 116** | 2026-12-21 | **`[DP]` 軽量 CI 環境での `test_abr_and_nta_api.py` `ModuleNotFoundError: No module named 'ocr'` 修正（NPU Fail-Fast テスト内の `ndlocr-lite` モジュールモック化）** |
| **Drop 115** | 2026-12-21 | **`[DP]`/`[FM]` Muse worksheet 追記・確認結果反映（Stage 4＋FundMesh ローカル自動更新）ワークスペース Skill 新設（`.agents/skills/muse-worksheet/SKILL.md`）** |
| **Drop 114** | 2026-12-21 | **`[DP]`/`[FM]` `未判定 158` 件（`zero_excluded`）の表紙区分確定（全件 `その他の政治団体`・`未判定=0` 化）& `build_r7_org_catalog.py` `batch.db` 表紙読取対応** |
| **Drop 113** | 2026-12-21 | **`[DP]`/`[GI]`/`[FM]` モノレポ統合 パターン A（`FundMesh` を `fundmesh/` へ `git subtree` 履歴付き統合・CI 統合・パス解決整理）(`CR-MC-01`)** |
| **Drop 112** | 2026-12-21 | **`[DP]`/`[GI]`/`[FM]` コンプライアンス高優先 3 件是正（`seijishikin_donors.js` 完全廃止・MIT `LICENSE`・`THIRD_PARTY_LICENSES.md` / `NOTICE`・`requirements.txt` 追記）& モノレポ統合方針反映 (`CR-CP-01`〜`03`)** |
| **Drop 111** | 2026-12-20 | **`[DP]`/`[FM]` 「データ調整中」Priority 1 完全ゼロ化 & Phase A 横断 L2 修復 (`CR-BA-01` / `CR-BA-04`)** |
| **Drop 110** | 2026-12-19 | **`[DP]`/`[FM]` 政治団体区分 MECE 4区分化 & 総務省 `2025/12/31` 公式名簿 8 PDF 突合 (`CR-OC-01` / `CR-OC-02`)** |
| **Drop 109** | 2026-12-21 | **`[FM]` 政治資金フロー可視化ツール UI/UX 改善 (`CR-FMUX-01`〜`11`・Track 完了)** |
| **Drop 108** | 2026-12-21 | **`[DP]`/`[GI]`/`[FM]` テスト保守性リファクタリング & UI スモークテスト導入 (`CR-TA-01..03`・Track 完了)** |
| **Drop 107** | 2026-12-21 | **`[DP]`/`[GI]`/`[FM]` テスト品質・高速化・カバレッジ補完・GitHub Actions CI 整備（優先度 S＋A 全 7 項目完了）** |
| **Drop 106** | 2026-12-21 | **`[DP]`/`[GI]`/`[FM]` PDF読み取り〜FundMesh反映 パイプライン＆テスト全体高速化（全9項目・3-Wave 完了）** |
| **Drop 105** | 2026-12-21 | **`[DP]`/`[FM]` 未データ化 `政党の支部` 146件・`未判定` 465件 全件データ化・非報告書 `non_report` 分母除外・`base.db` 差分同期基盤 (`only_file_ids`)** |
| **Drop 104** | 2026-12-21 | **`[DP]`/`[FM]` 既存 13,849 団体 経常経費・政治活動費明細 補完（L2 費目 NULL 解消・マルチデバイス L0 再 OCR・異常行サニタイズ・15/16 号様式格納）** |
| **Drop 103** | 2026-12-20 | **`[DP]`/`[FM]` 政治資金 寄附者分析 職業 16 区分再編（「その他」「不明」分割・500 名基準分離）・同一ページ職業同上継承・都道府県全件表示・バー枠幅統一** |
| **Drop 102** | 2026-12-20 | **`[DP]`/`[FM]` 公職者ノード拡張（非現職候補者・地方議員・首長）・`core_politicians` 部分ユニーク索引化・27列静的スキーマ (`CR-NCA-02` / Phase B・Track 完了)** |
| **Drop 101** | 2026-12-20 | **`[FM]` `node_type` / `org_category` / `attribute` 3軸再編 & ポップアップ4択UIバッジ統一 (`CR-NCA-01` / Phase A)** |
| **Drop 100** | 2026-12-20 | **`[DP]`/`[FM]` 政治団体／法人・団体ノード分裂の横断統合（`498+98`件）& `(令和X年X月X日訂正)` サフィックス除去（`20`件）** |
| **Drop 99** | 2026-12-20 | **`[DP]` 巨大モジュール分割（`pipeline/forms/` 7サブモジュール・`pipeline/base_db/` 8サブモジュール・`core_etl.build_core()` フェーズ抽出）(`CR-RF-04` / Track 完了)** |
| **Drop 98** | 2026-12-20 | **`[GI]` 非表示タブ `donor-lookup`・`donor-detail-modal` の HTML/CSS/JS/テスト完全撤去と `app.js` 整理 (`-431`行) (`CR-RF-03`)** |
| **Drop 97** | 2026-12-20 | **`[DP]`/`[GI]` 共通基盤統一（収支内訳SQL・47都道府県定数・`paths.py`/`io_utils.py`・全SQLite `timeout=30.0`・UTF-8 stdio・`load_party_colors_js` 改名）(`CR-RF-02`)** |
| **Drop 96** | 2026-12-20 | **`[DP]` デッドコード2件削除・旧互換エイリアス16件撤去・重複OCRグリッドヘルパー共通化・単発修復スクリプト7件の `scripts/oneoff/` 隔離 (`CR-RF-01`)** |
| **Drop 95** | 2026-12-19 | **`[DP]`/`[FM]` 3種別（`政党`・`政治資金団体`・`第18条の2第1項`）の「データ調整中」完全ゼロ化（汎用 L2 Pattern J/K 修復＋27件原本PDF目視確定・ローカル反映）** |
| **Drop 94** | 2026-12-19 | **`[DP]`/`[FM]` 目視レビュー（83件）横断品質改善 Wave 1〜3 完了（和文空白除去・ノイズ遮断・政党リンク・議員統合・重度誤読8件統合・確定値反映・FundMesh ローカル再同期）** |
| **Drop 93** | 2026-12-19 | **`[DP]` Stage 4 再構築高速化（副次インデックス後構築・正規化キャッシュ・6種並列エクスポート・`DISTINCT`監査）& `repair_split_address_occupation` `--stage4-only` 既定スキップ化 (`perf/stage4-rebuild-optimization`)** |
| **Drop 92** | 2026-12-14 | **Priority 3A (Pattern I L2)＋Priority 1 (`支出 =100%` `その13` 1頁復旧)＋Priority 2 (`1,000万〜1億円未満` NPU再OCR・分母0退行防止)** |
| **Drop 91** | 2026-12-14 | **分母0（`∞`）全件 L2 恒等式救済＋`その2` 1頁限定NPU再OCR＋高額分母0（1,000万円以上 `37`件）原本PDF目視確定** |
| **Drop 90** | 2026-12-14 | **1億〜10億円未満 136件の階層別L2是正＋対象限定NPU再OCR＋原本PDF目視確定** |
| **Drop 89** | 2026-12-14 | **`[DP]` 大阪府空枠OCRノイズ・`その13` `小計` 欠落・党費先頭枠誤読の L2 横展開修正 (`feature/drop89-osaka-and-exp-bd-l2`)** |
| **Drop 88** | 2026-12-14 | **`[DP]` Step 4① `core_inter_org_reconciliation` 決定的 L2 修復・`CR-IR-04` 解消・Embedding 名寄せ Rank A 第1弾適用 (`121`件)・`共產党→共産党`＆前後記号ノイズ正規化** |
| **Drop 87** | 2026-12-14 | **`[DP]`/`[FM]` Step 1（10億円超 11 件＋偽巨大ノード・明細外れ値最終クリーンアップ）・Step 2（`Giin`/`FundMesh` `origin/main` 統合・Stage 4・全検証ゲート通過）・Step 3（本番一括反映）** |
| **Drop 86** | 2026-12-13 | **`[DP]` 政治団体間 収支突合テーブル (`core_inter_org_reconciliation`)・自動トリアージ & 2行ヘッダ CSV 出力 (`CR-IR-01..03`)** |
| **Drop 85** | 2026-12-13 | **`[DP]`/`[FM]` 改良版 Cycle 3（Step A `10億円超`・党本部修正＋Step B 比率膨張解消＋Step C `form_13` 欠損 `149` 件ピンポイント復旧）** |
| **Drop 84** | 2026-12-13 | **`[DP]`/`[FM]` 総括表最大乖離 TOP 10 解消 Cycle 2（大阪4列コード・PARSEQ 4連重複・連結明細・熊本様式年月分離・`form_03..06` 復旧）** |
| **Drop 83** | 2026-12-13 | **`[DP]`/`[FM]` `base.db` 同一 `(report_uid, file_hash)` 重複 PDF 424 件クリーンアップ・再発防止ガード & 同額往復エッジ監査** |
| **Drop 82** | 2026-12-13 | **`[DP]`/`[FM]` 総括表（本年収入/支出 vs 内訳計）最大乖離 TOP10 原因調査 & 決定的パーサ/検算横展開修正** |
| **Drop 81** | 2026-12-13 | **`[DP]`/`[FM]` 政治団体ポップアップの収支カテゴリ内訳・主体別合算・支出目的表示** |
| **Drop 80** | 2026-12-13 | **`[DP]`/`[GI]` 国会議員マスタ（`data.js` / `member_name_db.json`）の基本DB (`base.db`) SSoT 移管 & 片方向エクスポート化 (`Track [Repo-Three-Way-Split]`)** |
| **Drop 79** | 2026-12-13 | **`[DP]` 大量 PDF OCR・DB 登録の 50 件分割コミット化（`base.db` 同期・PDF スキャン登録）** |
| **Drop 78** | 2026-12-13 | **`[DP]`/`[FM]` 政党カラー (`party_colors`) の Data Platform SSoT 移管 & FundMesh 側の `Giin/party_colors.js` 依存廃止 (`Track [Repo-Three-Way-Split]`)** |
| **Drop 77** | 2026-12-13 | **`[DP]`/`[GI]` Giin 直接 PDF 参照フロー廃止 & 基本DB (`base.db`) からの `seijishikin_summary.js` 生成一本化 (`Track [Repo-Three-Way-Split]`)** |
| **Drop 76** | 2026-12-13 | **`[DP]`/`[GI]` 3リポジトリ責務分離に向けたフォルダ整理・共通基盤リファクタリング・テスト再編・SSoT ER/データフロー設計更新 (`Track [Repo-Three-Way-Split]`)** |
| **Drop 75** | 2026-12-13 | **`[FM]` 空間タイル静的配信＋1日完遂 Compact D1（Hybrid H1）& Local限定 H3 目視レビュー基盤 (`Track [FM-Static-No-DB]`)** |
| **Drop 74** | 2026-12-13 | **`[FM]` FundMesh v1.0 公開基盤完了（`Track [FM-Public-Launch]` クローズ）& UI・レイアウト改善** |
| **Drop 73** | 2026-12-13 | **`[GI]` / `[FM]` 関連ツールリンクの `sibw.dev` ドメイン統一** |
| **Drop 72** | 2026-12-13 | **`[DP]` NPU/iGPU Embedding 活用 名寄せ補助＆多段偽陽性フィルタ基盤 (`CR-ER-01..03`)** |
| **Drop 71** | 2026-12-12 | **`[FM]` 単一 SSoT 化 Stage 4: D1 差分ハッシュ台帳（`--diff`）・新キー本番切替（`--reset`）＆ Workers デプロイ・09:30 JST 日次再開** |
| **Drop 70** | 2026-12-12 | **`[FM]` 単一 SSoT 化 Stage 3: FundMesh 新キー（`unique_entity_id`・`report_uid`・`#other_in`/`#other_out`）・R7-only エクスポート対応** |
| **Drop 69** | 2026-12-12 | **`[DP]` 単一 SSoT 化 Stage 2: `base.db` `core_*` 統合・1-hop `entity_clusters` 導入・公開 DB/donors.js R7-only 刷新・`private.db` 廃止準備** |
| **Drop 68** | 2026-12-12 | **`[DP]` 単一 SSoT 化 Stage 1: 統一キー基盤（`pipeline/keys.py`）・政党エンティティ型・base.db 年度コード移行** |
| **Drop 67** | 2026-12-12 | **`[DP]`/`[FM]` R7 報告書 出典 PDF URL のローカルパス混入修正（`download_list.csv` 原本 URL 解決・再発防止監査）** |
| **Drop 66** | 2026-12-11 | **`[DP]`/`[GI]`/`[FM]` Phase 1 R7 本番データ刷新（2-Pass 並列抽出・国会議員誤紐づけガード・都道府県7区分統一・25 MiB 分割・D1 10万/日分割投入・本番公開）** |
| **Drop 65** | 2026-12-10 | **`[GI]` Cloudflare Pages (`https://giin.sibw.dev/`) 独自サブドメイン公開対応 & 寄附先参照タブ非表示化** |
| **Drop 64** | 2026-12-07 | **ABR 投入前 OCR 誤読補正フック（`correct_address_ocr_errors`）7系統拡充 & 誤爆防止ガード** |
| **Drop 63** | 2026-12-07 | **Track [Political-Funds-OCR-Quality] 完了: デジタル庁 ABR ジオコーダー (`mt_town_all.csv.zip`) 本番一本化・FundMesh 連動自動起動・OCR誤読補正フック・全フォールバック廃止 Fail-Fast 化 (`CR-OQ-08`)** |
| **Drop 62** | 2026-12-07 | **Track [Political-Funds-OCR-Quality]: FundMesh 表示項目特化 OCR・構造抽出・名寄せ精度向上 (`CR-OQ-12`)** |
| **Drop 61** | 2026-12-07 | **Track [FM-Public-Launch]: FundMesh 13桁統合 `entity_id` 収支横断ノード統合 & `is_other_aggregate` 集計順修正 (`CR-FM-11`)** |
| **Drop 60** | 2026-12-07 | **Track [DP-Base-DB-Architecture] 完了: 基本DB→統合マスターDB ETL・13桁ID連動・2層匿名化・2行ヘッダCSV (`CR-BD-03`)** |
| **Drop 59** | 2026-12-07 | **Track [Political-Funds-OCR-Quality]: 取り消し訂正線認識 & 非抹消段抽出機構 (`CR-OQ-11`)** |
| **Drop 58** | 2026-12-07 | **Track [DP-Base-DB-Architecture]: `その7`・`その15` 残差ギャップ解消 (`CR-BD-07`)** |
| **Drop 57** | 2026-12-06 | **Track [DP-Base-DB-Architecture]: `その7`（寄附の内訳）・`その15`（政治活動費の内訳）明細抽出＆様式間突合是正 (`CR-BD-06`)** |
| **Drop 56** | 2026-12-06 | **Track [DP-Base-DB-Architecture]: 残課題一括対応 Step C（ダウンローダー正規化・ファイル名団体名正答化・`その17`/`その13`/`その20`/`その2`改修）(`CR-BD-05`)** |
| **Drop 55** | 2026-12-06 | **Track [DP-Base-DB-Architecture]: 構造的抽出精度改善 Step B（昇順様式シーケンス解決・2Dグリッド・表紙ROI・`その17`画素判定・会計恒等式ソルバー）(`CR-BD-04`)** |
| **Drop 54** | 2026-12-06 | **Track [Political-Funds-OCR-Quality]: 既存R7検算確定データ（693件）活用 自動採点ベンチマーク＆パレート分析・退行検知ハーネス (`CR-OQ-10`)** |
| **Drop 53** | 2026-12-06 | **Track [DP-Base-DB-Architecture]: 全22様式 基本DB実装（`NULL`/`0`厳密区別）・2行ヘッダCSV出力・表紙/総括/明細/資産抽出精度是正 (`CR-BD-02`)** |
| **Drop 52** | 2026-12-06 | **`[GI]` SNSシェア対応（URLパラメータ直リンク共有・OGP/Twitter Card・Cloudflare Pages Functions 動的OGP・フッター相互送客導線）** |
| **Drop 51** | 2026-12-06 | **Track [DP-Base-DB-Architecture]: 全22様式 基本DBテーブル定義書 & 基本DB→統合マスターDB変換アーキテクチャ設計 (`CR-BD-01`)** |
| **Drop 50** | 2026-12-06 | **Track [Repo-Three-Way-Split]: `FundMesh/AGENTS.md` 新設 & `export_from_giin.py` の `GIIN_DIR` 疎結合化 (`CR-RS-01`)** |
| **Drop 49** | 2026-12-06 | **Track [Political-Funds-OCR-Quality]: OCR高精度化（小計統一・外周罫線除去・列別制約）＋FundMeshクレンジング＋ABR＋国税庁586万件ローカル索引・13桁統合ID 本番統合 (`CR-OQ-01`, `02`, `04`)** |
| **Drop 48** | 2026-12-05 | **Track [Political-Funds-OCR-Quality]: 本番パイプライン ハイブリッド NPU 統合（`CR-OQ-07`）& Phase 1/2 NPU PoC（`CR-OQ-05`/`06`）** |
| **Drop 47** | 2026-12-05 | **リポジトリ棚卸・不要資材/デッドコード削除・`storage.py` 修正・統合テスト網羅性強化** |
| **Drop 46** | 2026-12-05 | **Track [Political-Funds-OCR-Quality]: 商用OSS SQLite WAL レジューム対応 政治資金PDF抽出パイプライン (`CR-OQ-03`)** |
| **Drop 45** | 2026-12-05 | **Track [FM-Public-Launch]: FundMesh ローカル実名／公開全匿名分離・3列政党縦レーン・重なり回避・支出区分UI (`CR-FM-01`〜`05`)** |
| **Drop 44** | 2026-12-04 | **Track [DP-Expense-And-Prefecture] Phase 1: R7 全支出明細（経常経費＋政治活動費）4並列OCR抽出 & 公開DB統合 (`CR-DP-01`〜`03`)** |
| **Drop 43** | 2026-12-05 | **`[GI]` / `[FM]` 政党別カラーパレット一元管理（`party_colors.js` 1箇所定義）＆視認性向上アップデート** |
| **Drop 42** | 2026-12-03 | **Track [Donor-Analytics-And-Privacy-DB]: `v_organization_party_politician_links` 重複排除・関係別分離（1:N / 1:N:N）** |
| **Drop 41** | 2026-12-03 | **Track [Donor-Analytics-And-Privacy-DB]: 政治団体×政党×国会議員 統合ビュー（`v_organization_party_politician_links`）& CSV出力** |
| **Drop 40** | 2026-12-03 | **Track [Donor-Analytics-And-Privacy-DB]: 政党マスタ（`parties`）& 政治団体×政党 紐づけ管理テーブル（`organization_party_links`）新設** |
| **Drop 39** | 2026-12-03 | **Track [Donor-Analytics-And-Privacy-DB]: 政治資金 寄附者分析 人数ベース／金額ベース切替 & デフォルト政党色分け設定** |
| **Drop 38** | 2026-12-03 | **Track [Donor-Analytics-And-Privacy-DB]: 政治資金 寄附者分析 政党別色分け表示トグル（公式政党カラー適用）** |
| **Drop 37** | 2026-12-03 | **Track [Donor-Analytics-And-Privacy-DB]: 政治資金 寄附者分析の政党（会派）別 横並び傾向比較ビュー追加** |
| **Drop 36** | 2026-12-03 | **Track [Donor-Analytics-And-Privacy-DB]: `(その7)` OCR列境界キャリブレーション是正・法人類似度クラスタリング統合 & `office_address`/全CSV再出力** |
| **Drop 35** | 2026-12-02 | **Track [Donor-Analytics-And-Privacy-DB]: 収支報告書 表紙「(その1)」OCR による政治団体マスタ 7 区分判定・登録** |
| **Drop 34** | 2026-12-02 | **Track [Donor-Analytics-And-Privacy-DB]: 寄附・交付金 収支突合DB基盤整備（`(その13)` vs `(その15)` 突合 & `v_org_fund_flows` 統合ビュー）** |
| **Drop 33** | 2026-12-02 | **Track [UI-UX]: サマリー・個別リスト・寄附者分析・寄附先参照の4タブ統合（ヘッダー直下配置）** |
| **Drop 32** | 2026-12-02 | **Track [Donor-Analytics-And-Privacy-DB]: 寄附明細 OCR 誤抽出根絶（横展開是正）& 寄附者別参照 1団体1行化＋寄附先詳細モーダル新設** |
| **Drop 31** | 2026-12-02 | **Track [Nationwide-Political-Funds-R7]: 令和7年分 全国・都道府県 政治資金データベース構築＆複数年度可視化統合** |
| **Drop 30** | 2026-12-01 | **Track [Donor-Analytics-And-Privacy-DB]: 二層SQLite DB（非公開/公開分離）・寄附明細抽出・寄附者分析＆個人/団体別逆引きUI** |
| **Drop 29** | 2026-12-01 | **Track [Nationwide-Political-Funds-R7]: 全国（総務省＋47都道府県）令和7年分 政治資金収支報告書 PDF 収集パイプライン構築・全件取得完了** |
| **Drop 28** | 2026-11-28 | **Track [UI-Wide-And-Annual-Funds]: 13列見切れ解消（ワイドレイアウト）& 次年度URL連携・複数年度切替対応・性別データ精査是正** |
| **Drop 27** | 2026-11-28 | **Track [UI-Political-Funds-List]: 政治団体名・令和6年収支額抽出・個別リスト合算表示・ポップアップ内訳表示** |
| **Drop 26** | 2026-11-28 | **Track [UI-Birthplace-Chart]: 出身地別グラフのデフォルト地域順化・「日本国外」表現統一・「不明」非表示化** |
| **Drop 25** | 2026-11-28 | **Track [UI-Member-Modal]: 議員詳細ポップアップ実装・外部リンクアイコン維持・一覧から学部名削除** |
| **Drop 24** | 2026-11-28 | **Track [Political-Funds-Data]: 総務省 収支報告書 PDF 取得・名寄せマスターDB構築・OCR ID紐づけ** |
| **Drop 23** | 2026-11-20 | **Track [Security-ZAP-DAST]: 脆弱性スキャン（OWASP ZAP DAST）パイプライン配備 & セキュリティ防御強化** |
| **Drop 22** | 2026-11-18 | **Track [Design-Harness]: 統合デザインハーネス準拠改修 & Design Quality Gate 統合テスト配備** |
| **Drop 21** | 2026-11-08 | **ローカルサーバー自動起動スクリプト (`start.bat`) 配備 & ポート 8007/8057 統合** |
| **Drop 20** | 2026-11-07 | **リファクタリングPhase 3（バックエンドモジュール分離 & 回帰テスト基盤）** |
| **Drop 19** | 2026-11-07 | **Track [Refactoring] (Phase 2): フロントエンド共通化・一覧描画高速化・サニタイズ** |
| **Drop 18** | 2026-11-07 | **Track [Refactoring] (Phase 1): バグ解消・初期ソートUI同期・CSS重複排除・コード衛生化** |
| **Drop 17** | 2026-10-23 | **Track [UI-Theme]: Wikipedia補完情報のフォント色および凡例のオレンジ色化** |
| **Drop 16** | 2026-10-22 | **Track [Dynamic-Age]: 年齢計算基準日およびヘッダー表示の「当日時点」リアルタイム化** |
| **Drop 15** | 2026-10-22 | **Track [Analytics-Expansion]: 出身地別棒グラフ 男女色分け表示 & 地域別女性比率可視化** |
| **Drop 14** | 2026-10-21 | **Track [Analytics-Expansion]: 年代別棒グラフ追加 & 性別色分け表示・年代別女性比率可視化** |
| **Drop 13** | 2026-10-21 | **Track [Secondary-Source-Wikipedia] (Part 3): 旧手動保護33名のWikipedia補完精査** |
| **Drop 12** | 2026-10-21 | **Track [Data-Integrity]: manualLock 完全撤廃 & インテリジェントマージ自動ガード化** |
| **Drop 11** | 2026-10-21 | **Track [Attribute-Expansion]: 性別属性追加 & 指定列順UI・ソート・フィルタ・比率表示** |
| **Drop 10** | 2026-10-21 | **Track [UI-UX]: 出身地フィルタ新設 & 氏名・会派・学部名ソート拡張** |
| **Drop 9** | 2026-10-21 | **Track [Secondary-Source-Wikipedia] (Part 2)**<br>(生年月日月日補完 & 生年通常色維持・月日色分けUI) |
| **Drop 8** | 2026-10-21 | **Track [Secondary-Source-Wikipedia]**<br>(Wikipedia/Wikidata 二次ソース連携・欠損補完) |
| **Drop 7** | 2026-10-18 | **Track [Data-Integrity]**<br>(`data.js`一本化・手動保護・アトミック保存・衛生化) |
| **Drop 6** | 2026-10-18 | **開発運用規約整備**<br>(`Drops.md`・`Agent.md` 策定 & `GLOBAL_RULES.md` 連携) |
| **Drop 5** | 2026-10-04 | **公開基盤整備 & 名称・出典改訂**<br>(GitHub Pages・人口統計資料集2024・名称変更) |
| **Drop 4** | 2026-08-16 | **属性抽出拡張 & 出身校パーサー正規化**<br>(当選回数取得・1/1基準日・学歴クレンジング) |
| **Drop 3** | 2026-08-16 | **出身地データ可視化 & 出身地特定強化**<br>(出身地別棒グラフ・市区町村辞書・不明精査) |
| **Drop 2** | 2026-08-16 | **パーサー強化 & 個別ID更新機能**<br>(生年月日パーサー改修・`-i` オプション) |
| **Drop 1** | 2026-08-16 | **初期基盤構築**<br>(衆参全712名データ収集・Web可視化) |

---
## 2. アーカイブ：実装済み一覧（詳細）

### 【Drop 189】`[DP]`/`[FM]` 日本保守党本部優先＋`^会費$` 縦罫線/3分割日付 L0.5 修復＋小計スパイク＆残余 A-2 解消（`\$0`）（2026-12-26）
- **主な変更対象**: `pipeline/forms/amount_cells.py`, `pipeline/forms/amount_repairs.py`, `pipeline/base_db/inserters.py`, `pipeline/core_etl.py`, `scripts/repair_drop189_spikes_and_a2.py`, `testing/dp/test_drop189_hq_priority_and_vr_repairs.py`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**有料 API 呼出ゼロ `\$0`・Muse 書込ゼロ・本番デプロイ/リモート D1 なし**）
- **主な内容・定量結果**:
  1. **事前バックアップ**: `D:\local_data\Giin\backups\20261226_204535\base.db`（`1,108,459,520 B`, `quick_check=ok`）。
  2. **Shift-Left L0.5 / L1.5 / L3 恒久修正**:
     - `pipeline/forms/amount_cells.py`: `_EMPTY_MILLION_HDR_RE` / `_UNIT_HDR_STRIP_RE` へ `白白` 追加。
     - `pipeline/forms/amount_repairs.py`: 住所ハイフン（`姫島5-1-1` / `水前寺6-41-24`）誤爆を防止する `_is_standalone_later_date_cell` 導入、3 セル分割日付部分連結（`20,000,712 → 20,000`）Pass 3 追加、`repair_vertical_rule_amount_from_raw_text` 閾値を `1_000_000` へ引き下げ Rules (a) 空上位枠＋1〜2桁 `千` 枠 / (b) `1 1 | 1 d 0 | 0 0 0` → `1d0,000`（`日本の未来研究所` 月額 `60,000`×2 ヶ月等で実証） / (c) 枠内縦罫線（`1 12 0 1 | 0 0 0` → `20,000`, `1 5 010 | 0 0 0` → `500,000`）を追加（`1,152,000` 等正当 3 桁 `千` 枠は保護）。
     - `pipeline/base_db/inserters.py`: L0.5 Pass 3 先行修復時にも `RECOVERED_SPLIT_AMOUNT_DATE` 監査フラグを付与し後方互換を維持。
     - `pipeline/core_etl.py`: `org_eids_by_name_key` と本部優先ルール（`hq_party` または `org_cat in ('政党','政治資金団体') and pref_code=='00'`）＋支出側有効 `eff_raw_eid` 維持を実装（`u7054 → 日本保守党` `D000000028470` 固定）。`_non_transfer_purp_excl_re` / `_explicit_non_transfer_override_re` へ `書籍代`/`お土産代`/`お土產代` を追加し、`(4b)` `cross_entity_attribution` を `counterparty_report_missing` の議員名接頭辞団体（`pname:`、例：`俊風会` ⇔ `あべ俊子政策研究会` `¥525,000`）へ拡張。
  3. **修復スクリプト `scripts/repair_drop189_spikes_and_a2.py` 実行結果（`20s`, `\$0`）**:
     - **Pass 1（保護頁除外済 L2 金額・小計修復）**: (1a) 明細 **`356`** 行（`f5=1, f7=105, f14=70, f15=170, f16=10`）、(1b) 単一小計大幅超過修復 **`6`** 行（`f15=3, f16=3`、`58867 → 11,194,121` / `59101 → 24,167,105` / `59869 → 500,000`）、(1c) 小計スパイク修復/NULL 化 **`40`** 行（`f5=1, f7=3, f15=33, f16=3`、`trail3_0`・桁倍率ガード適用）。
     - **Pass 2（誤分類頁・列ズレ修復）**: (2a) `u9691 form_05` `file_id=9786 p.2` **`12`** 行削除＋`50765/50766/50772` **`3`** 行復元 → 明細合計 **`54,720,000 == form_02.grant_income_total`** 完全一致、(2b) `u2455 form_16 page_no>=21` **`28`** 行削除、(2c) `form_15` 数字ズレ `purpose_raw` **`3,733`** 行復元。
     - **Pass 3（`form_07` 複数行合算紐付）**: **`16`** 行紐付（`憲政会(田村 憲久)` `7` 行 / `清流会(松山 政司)` `1` 行 / `真政会(石田 真敏)` `8` 行）。`entity_sequences` 双方同期済（`D=45,606 / U=35,434 / M=1,466 / P=181,227`）。
  4. **Stage 4 前後比較・テスト結果**:
     - `0円完全一致`: **`18,537 / 21,333 (86.9%)`**（後退ゼロ維持）。`quality_priority_matrix` **全 8 行 二重 MECE `(True, True)`**。
     - 全体突合: `matched` **`6,812 → 6,862 (+50)`**・非一致総 `ABS(diff)` **`¥25.40B → ¥25.09B (-¥309M)`**・`科目差` **`312 → 307`（`¥119.36M → ¥71.78M`, `-39.9%`）**・`名義差` **`7 → 17 (+10)`**・`片側漏れ` **`5,789 → 5,656 (-133)`**。
     - **P1 政党**: `matched 739 → 742 (+3)`・`名義差 0 → 2`・`片側漏れ 145 → 131 (-14)`・`相手先欠落 702 → 696 (-6)`。**P1/P2 残余 A-2**: **`25 → 17 (-8, Drop 187 比 -82.8%)`**。
     - **明細頁小計アンカー監査（`audit_detail_page_subtotals.py --no-csv`）**: **`4,966 / 7,295 (68.07%) → 4,970 / 7,280 (68.27%)`**・`total_abs_diff_yen` **`¥2,101.80B → ¥243.43B (-88.4% / -¥1.86T、Drop 187 比 -98.0%)`**。
     - **検証**: `testing/dp/test_drop189_hq_priority_and_vr_repairs.py`（`5/5`）、`testing/run_test_suite.py --skip-live-abr`（Gate 1〜4 全 PASS・`29.26s`）、FundMesh ローカル同期（`orgs=17,948 / nodes=255,780 / edges=340,980`・`data_quality_R7.json` HTTP `200`）・Python `65/65`・Vitest `53/53`・Vite build OK。

### 【Drop 188】`[DP]`/`[FM]` 団体間突合 5区分 MECE 拡張（`科目差`・`名義差`）＋A-2 一括是正＋`u9691` スパイク L2 修復（`\$0`）（2026-12-26）
- **主な変更対象**: `pipeline/forms/amount_repairs.py`, `pipeline/forms/details.py`, `pipeline/cleansing/name.py`, `pipeline/core_schema.py`, `pipeline/core_etl.py`, `pipeline/exporters.py`, `scripts/repair_drop188_a2_and_taxonomy.py`, `testing/dp/test_drop188_a2_and_5bucket_matrix.py`, `fundmesh/scripts/export_from_giin.py`, `fundmesh/src/types/graph.ts`, `fundmesh/src/components/DataQualityView.tsx`, `fundmesh/src/components/__tests__/DataQualityView.test.tsx`, `TRACKS.md`, `DROPS.md`（**有料 API 呼出ゼロ `\$0`・Muse 書込ゼロ・本番デプロイ/リモート D1 なし**）
- **主な内容・定量結果**:
  1. **事前バックアップ**: `D:\local_data\Giin\backups\20261226_195853\base.db`（`1,108,291,584 B`, `quick_check=ok`）。
  2. **団体間突合 5 区分＋要解消 4 内訳 二重 MECE 拡張**:
     - `core_inter_org_reconciliation.triage_category` の `CHECK` 制約へ `'account_asymmetry'`（**`科目差`**：党費・年会費等の法定上の明細非記載科目）・`'cross_entity_attribution'`（**`名義差`**：関係議員個人または同一議員・同一代表者の関係別団体名義で**同額一致計上**が確認されたペアのみ）を追加し、既存 `base.db` 向け自動マイグレーションを `build_inter_org_reconciliation` へ実装。
     - `quality_priority_matrix` へ `reconcil_account_asymmetry_pairs` / `reconcil_cross_entity_pairs` を追加し、FundMesh `/quality` UI（`DataQualityView.tsx`）・`export_from_giin.py`・`graph.ts`・`TRACKS.md` Matrix を統一。Stage 4 後 **全 8 行で二重 MECE 等式成立**（全体 `account_asymmetry=312`, `cross_entity_attribution=7`）。
  3. **Shift-Left L0.5 / L1 / L3 恒久修正**:
     - `pipeline/forms/amount_repairs.py`: `parse_compact_reiwa_date` へ縦罫線融合 3 トークン日付（`7 111 10` / `7 101 31` / `7 111 28` 等）を追加し、`repair_glued_date_amount_from_raw_text` で非 `00` 末尾金額・先頭単独縦罫線 `1` セルに対応。
     - `pipeline/forms/details.py`: `classify_detail_page_category` で表頭括弧注記 `（個人にあつては…）` の誤爆を防ぎ、`政治団/政治国体/政治回体/政治目体` を認識。
     - `pipeline/cleansing/name.py`: `_OCR_ISHIN_PREFIX_RE` へ `[EＥ]\s*本維新の会` を追加。
     - `pipeline/core_etl.py`: `_non_transfer_purp_excl_re`＋`form_15` 事業対価除外（`月刊公明` / `自由民主代` / `グッズ` / `講師料` 等）を拡充し、`receiver_agg` の `donor_type='個人'` フィルタを既知政治団体のみ緩和。
  4. **修復スクリプト `scripts/repair_drop188_a2_and_taxonomy.py` 実行結果（`42s`, `\$0`）**:
     - **Pass 1（L2 金額・小計修復）**: 明細 **`36`** 行・小計 **`51`** 行（`f15=44, f16=7`）修復。
     - **Pass 2（`form_07` 区分是正）**: `u9691 file_id=9781 p>=12` 表頭漏出（`amount IS NULL`）**`9`** 行削除・`政治団体` 再分類 **`615`** 行（`u9691=379, global=236`、`resolver=None` により `corporation` 誤昇格防止）。
     - **Pass 3（L1・紐付修復）**: `維新` 接頭辞修正 **`34`** 行（`f5=2, f7=1, f15=21, f16=10`）、`u7054 日本保守党` 本部 `D000000028470` 紐付修正 **`10`** 行、厳格ガード付き短縮支部前方一致 **`2,346`** 行（`f5=63, f7=59, f15=1,174, f16=1,050`、`連合`/`会`/番号なし比例区スキップ）、`form_05` NULL `entity_id` 登録 **`2,135`** 行、`新政策研究会` ⇔ `新政策研究会(西村 明宏)` 1:1 紐付 **`1`** 行。`entity_sequences` 双方同期済（`D=45,606 / M=1,466 / P=181,226 / U=35,434`）。
  5. **Stage 4 前後比較・残課題メモ**:
     - `0円完全一致`: **`18,537 / 21,333 (86.9%)`**（後退ゼロ維持）。
     - 全体突合: `matched` **`6,646 → 6,812 (+166)`**・非一致総 `ABS(diff)` **`¥27.42B → ¥25.40B (-¥2.02B)`**・要解消 `ABS(diff)` **`¥25.04B`**。
     - **政党（P1）**: `matched` **`674 → 739 (+65)`**・`片側漏れ` **`210 → 145 (-65, -31.0%)`**・`金額不一致` **`838 → 825 (-13)`**・`相手先欠落` **`790 → 702 (-88)`**・`科目差` `2`・`名義差` `0`・`未データ化` `2`。**P1/P2 残余 A-2**: **`99 → 25 (-74.7%)`**。
     - **P3**: `matched 2,946 → 3,047 (+101)`。**P4**: `matched 5,393 → 5,513 (+120)`。
     - **明細頁小計アンカー監査（`audit_detail_page_subtotals.py --no-csv`）**: **`4,940 → 4,966 / 7,295 (67.72% → 68.07%, +26)`**・`total_abs_diff_yen` **`¥12.37T → ¥2.10T (-83.0%)`**。
     - **Drop 189 候補（実測知見）**: ① `u7054 → 日本保守党` は `form_15` 側を `D000000028470` へ更新済だが `core_etl.py` 再名寄せで `D000000022100` 側へ戻るため `core_etl.py` 優先ルール是正が必要、② `account_asymmetry` 上位数件（`u11637 政圭会 20,000,712` 等）に `^会費$` 縦罫線/日付連結破損が残存、③ `u9691 9777 p.90` 等に個別 `form_15/16` スパイク残存。

### 【Drop 187】`[DP]`/`[FM]` 案A MECE 4区分一括反映＋P1/P2 `片側漏れ`・`相手先欠落` Shift-Left 解消（`\$0`）（2026-12-26）
- **主な変更対象**: `pipeline/exporters.py`, `pipeline/extractor.py`, `pipeline/cleansing/name.py`, `pipeline/postprocess.py`, `pipeline/core_etl.py`, `scripts/repair_drop187_p12_inter_org.py`, `testing/dp/test_drop187_p12_and_matrix.py`, `fundmesh/scripts/export_from_giin.py`, `fundmesh/src/types/graph.ts`, `fundmesh/src/components/DataQualityView.tsx`, `fundmesh/scripts/test_analytics_and_quality.py`, `fundmesh/src/components/__tests__/DataQualityView.test.tsx`, `TRACKS.md`, `DROPS.md`（**有料 API 呼出ゼロ `\$0`・Muse 書込ゼロ・本番デプロイ/リモート D1 なし**）
- **主な内容・定量結果**:
  1. **事前バックアップ**: `D:\local_data\Giin\backups\20261226_162854\base.db`（`1,104,244,736 B`, `quick_check=ok`）。
  2. **案A（団体間突合 3区分 ＋ 非一致内訳 MECE 4区分・報告書単位 `原本ミス` 除外）の一括反映**:
     - `quality_priority_matrix` に `reconcil_undigitized` 列を追加し、`r7_org_catalog.status='undigitized'`（`build_political_org_reconcile_key` 正規化）との一致で `counterparty_report_missing` を `reconcil_undigitized` と `reconcil_counterparty_missing` に分離。
     - FundMesh `/quality` UI（`DataQualityView.tsx`）・`export_from_giin.py`・`graph.ts`・`TRACKS.md` Matrix を統一。Stage 4 後 **全 8 行で MECE 等式成立（`一致 + 法定基準差 + 要解消 = 全ペア`、`金額不一致 + 片側漏れ + 未データ化 + 相手先欠落 = 要解消`）**。
  3. **Shift-Left L0・L1・L3 改修**:
     - `pipeline/extractor.py`: `compute_band_strikethrough_score` を文字存在 X 幅（tight X span）基準へ変更、`_split_horizontal_text_bands` に文字幅取消線分割および狭行間（1〜3px）2 段セル極小谷分割を追加、`_merge_cell_bands_with_strikethrough` を切り出し `NdlOcrEngine` / `RapidOcrEngine` 双方へ共通適用。
     - `pipeline/cleansing/name.py`: 維新接頭辞誤読（`[三ヨ口目曰]本維新の会`）・PPOCRV6 異体字（`選举`/`支邹`/`宫城`/`宫崎`）・政党区切り記号（`自由.民主党`/`自由,民主党`）・語順崩れ・2 段逆転・比例ハイフン・先頭行番号・末尾番号・完結政党支部直後の取消線残骸除去、`is_organization`＋`is_political_org_hint`（`維新の会` 含む）を追加（`大分県目田市` 保護維持）。
     - `pipeline/postprocess.py`: `is_political_org_hint` 時に `political_org`（`D...`）採番を強制。`pipeline/core_etl.py`: `sender_agg` / `receiver_agg` 双方で `r7_org_catalog` 不在の `選挙事務所` を除外。
  4. **修復スクリプト `scripts/repair_drop187_p12_inter_org.py` 実行結果（4 ワーカー `NPU+GPU+2CPU`、`\$0`）**:
     - **Pass 1（P1/P2 局所再 OCR）**: `adopted_ndl=403` / `adopted_ppocrv6=17`（前段 `88` 頁と合わせ計 **`508` 頁更新**、`kept_old=336` / `rejected_row_drop=31` / `err=3`）。
     - **Pass 2（`その5` ギャップ復旧）**: 2a 親政党紐付 `6` 件、2b **`57 / 59` 冊（96.6%）の欠落 `form_05` 頁復旧**（`271` 頁スキャン）。
     - **Pass 3（L1 再クレンジング・安全名寄せ）**: 3a 再クレンジング/P→D 再分類 `13,757` 行（`f5=638, f7=336, f15=7,983, f16=4,800`）、3b 単体重複クラスタ統合 `113` 件（複数名/報告書保有/本部保護スキップ `29` 件）、3c 一意前方一致解決 `583` 件。
     - **Pass 4（監査 CSV 出力）**: `p12_alias_candidates_for_review.csv`（`124` 候補）、`p12_missing_catalog_subpages.csv`（`391` 件）。`entity_sequences` 双方同期済（`D=45,515 / U=35,429 / M=1,466 / P=181,223`）。
  5. **Stage 4 前後比較・技術的注記**:
     - `0円完全一致`: **`18,537 / 21,333 (86.9%)`**（後退ゼロ維持）。
     - 全体突合: `matched` **`6,460 → 6,646 (+186)`**、`片側漏れ` **`6,324 → 6,231 (-93)`**、`金額不一致` **`3,611 → 3,583 (-28)`**、`相手先欠落+未データ化` `7,430 → 7,879 (+449)`、`ABS(diff)` `¥26.05B → ¥27.42B`。
     - **政党（P1）**: `matched` **`550 → 674 (+124, +22.5%)`**、`片側漏れ` **`276 → 210 (-66, -23.9%, ¥1,384M → ¥1,020M)`**、`金額不一致` **`892 → 838 (-54)`**、`未データ化` `0`、`相手先欠落` `395 → 790 (+395, ¥1,905M → ¥4,962M)`。増加分は従来 `individual`（`P...`）誤採番で突合から隠れていた政治団体支出が正しく `D...` として可視化されたことによるもの（うち `参議院` `273` 件、残存短縮名 `62` 件 / `¥412.8M`、単一誤字 `'E 本維新の会大阪府総支部' ¥547.4M` 等は **Drop 188 候補**）。
     - **政治資金団体（P2）**: `matched=92 / 法定基準差=94 / 金額不一致=4 / 片側漏れ=11 / 未データ化=0 / 相手先欠落=4`（変動なし）。**P3**: `matched 2,778 → 2,946 (+168)`。**P4**: `matched 5,211 → 5,393 (+182)`。
     - **明細頁小計アンカー監査（`audit_detail_page_subtotals.py --no-csv`）**: 一致頁数は **`4,774 → 4,940 (+166)`**・アンカー対象 **`6,756 → 7,295 (+539)`**（`exact_rate 70.66% → 67.72%`）。一方、Pass 1 `u9691` `form_15/16` 再 OCR 頁で縦罫線/桁枠由来の `10^11〜10^12` 金額スパイク（`total_abs_diff_yen ¥12.37T`、`u9691 file=9778 p.8` 等）が生じており、Drop 188 にて `DROP187_REOCR_` 行への L2 `amount_repairs`＋小計差ゲート適用を優先実施予定。

### 【Drop 186】`[DP]`/`[FM]` P1/P2 未データ化相手先 `5` 団体データ化＋`TRACKS.md` 非一致内訳 6 区分拡張（`\$0`）（2026-12-26）
- **主な変更対象**: `scripts/digitize_top_missing_counterparties.py`, `run_batch.py`, `seijishikin_overrides/R7_verified.json`, `data/quality_priority_matrix_history.json`, `seijishikin_summary.js`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**有料 API 呼出ゼロ `\$0`・Muse 書込ゼロ・本番デプロイ/リモート D1 なし**）
- **主な内容・定量結果**:
  1. **事前バックアップ**: `D:\local_data\Giin\backups\20261226_151629\base.db`（`1,103,605,760 B`, `quick_check=ok`）。
  2. **P1/P2 未データ化相手先 全 `5` 団体（`49` 頁）特定・ローカル OCR 完了**:
     - `scripts/digitize_top_missing_counterparties.py` へ `--counterparties-of` / `--include-below-50k` / Drop 179 `sync_entity_sequences` 保護を追加し、`run_batch.py` の `import sqlite3` 漏れを修正。
     - 対象 5 団体（`2025_兵庫県_輝くひとみの会(010304).pdf`, `2025_島根県_島根県商工政治連盟.pdf`, `2025_鳥取県_鳥取県歯科医師政治連盟.pdf`, `2025_島根県_島根県自動車整備政治連盟.pdf`, `2025_新潟県_新潟県トラック事業政治連盟.pdf`）を Drop 184/185 強化済 L0/L0.5 でデータ化（`detail_rows=59`, `err=0`）。
     - **`4/5` が初回 OCR で 0 円完全一致**、`uid=21385 鳥取県歯科医師政治連盟` のみ鳥取 `その2` 統合様式（p.2）と `その15`（p.5/p.6）を PNG 目視確定し `R7_verified.json` へ追記（6/6 恒等式一致、**`5/5` 全件 `0円完全一致`**）。
     - `r7_org_catalog` の 5 行を `digitized` へ更新（残余未データ化 `29,197 → 29,192`）。
  3. **Stage 4 SSoT 再構築・定量的変化**:
     - `0円完全一致`: **`18,532 / 21,328 → 18,537 / 21,333 (86.9%, +5)`**（`organizations: 21,081 → 21,086`）。
     - **P1（`政党`）・P2（`政治資金団体`）相手先の未データ化（R7 PDF あり）: `0` 件達成**。
     - 団体間突合 `core_inter_org_reconciliation`: **`matched 6,458 → 6,460 (+2)`** / 非一致総 `ABS(diff) ¥26,050,713,411 → ¥26,053,318,385`（新規 5 団体の明細行展開による自然増含む）。
  4. **`TRACKS.md` Matrix 拡張**: 非一致内訳列を `金額不一致 / 片側漏れ / 相手先欠落 / 法定基準差 / 原本ミス / 未データ化` の 6 区分へ拡張し、`集計定義` を明文化。

### 【Drop 185】`[DP]` Muse `Description` シート未反映 5 点のローカル `L0 / L0.5` 統合（`\$0`）（2026-12-26）
- **主な変更対象**: `pipeline/forms/details.py`, `pipeline/cleansing/name.py`, `pipeline/base_db/metadata.py`, `pipeline/forms/legacy.py`, `pipeline/forms/summary.py`, `pipeline/forms/classifier.py`, `pipeline/extractor.py`, `testing/dp/test_drop185_muse_description_rules.py`, `TRACKS.md`, `DROPS.md`（**有料 API 呼出ゼロ `\$0`・全体再 OCR ゼロ・本番デプロイ/リモート D1 なし**）
- **主な内容**:
  1. **福岡 `本頁上記の小計`**: `details.py`（`skip_date_detection`, `is_merged_page_total_and_other`, `is_page_total`）、`cleansing/name.py`（`is_subtotal_leak_name`）、`base_db/metadata.py`（`_SUBTOTAL_FOOTER_DETAIL_RE`, `_classify_row_kind`）へ追加。
  2. **石川 3 桁／大阪単一 4 桁／神奈川 `その13` 行コード除去＆丸数字（`⑤/⑫/⑬/⑯`）除去**: `legacy.py` `_detect_pref_code_layout` / `_strip_pref_code_from_row` に `ishikawa3`（`010〜250, 800/801/900`）・`osaka_single`（`0100〜2500, 8000/8010/9000`）・神奈川 `その13`（`05/16/17`）・千葉 3 枠 `800/801/900` を追加し、右隣金額列の存在ガード付きで除去。NFKC 変換前に丸数字・算式記号を除去する `_strip_circled_symbol_cells` を `legacy.py` / `summary.py`（`parse_son13_expense_summary_structured`）へ導入。
  3. **90°/270° 横回転頁の自動向き補正（群馬等）**: `extractor.py` に `_maybe_orient_90deg_page` を追加。0° で様式未検出かつ罫線エネルギー/縦長比率が横回転を示唆する場合のみ 90° CW/CCW を試行し、様式検出かつ表検出行数非退行時のみ採用。
  4. **栃木空欄ラベル `本年の収入額` ＆大分 `donation_subtotal`**: `legacy.py` `parse_son2_summary` で `前年からの繰越額` 直後の空欄ラベル金額行を `pending_prev_amount` に吸収せず独立行として保持し（次行 `支出総額=0` を上書きしない）、`summary.py` で位置補完。大分等の `donation_subtotal` 空欄時に `income_current_year` と整合すれば `donation_subtotal`/`donation_total` を補完（未記入 `corp`/`political_org` は `NULL` 維持）。
  5. **鹿児島 `その17` `「資産の状況」`＆秋田/山形枝番**: `classifier.py` `parse_sono_number_from_text` で NFKC 前に丸数字を空白化し（`（その7①）`/`（その7②）` → `7`、`その15の2` → `15`）、`_match_form_by_title` / `detect_form_number` / `metadata.py` に `「資産の状況」`/`「資産等の状況」` を追加（`資産の項目別内訳` → `18` を先行判定）。

### 【Drop 184】`[DP]` 6 層パイプライン責務境界 Shift-Left リファクタリング ①〜⑥＋`AGENTS.md` §3.1 層別責務契約明文化（`\$0`）（2026-12-26）
- **主な変更対象**: `pipeline/forms/amount_repairs.py`（新規）, `pipeline/forms/__init__.py`, `pipeline/forms/details.py`, `pipeline/forms/summary.py`, `pipeline/cleansing/name.py`, `pipeline/org_matching.py`, `pipeline/core_etl.py`, `pipeline/base_db/inserters.py`, `pipeline/base_db/metadata.py`, `pipeline/base_db/sync.py`, `pipeline/extractor.py`, `run_batch.py`, `AGENTS.md`, `testing/dp/test_drop184_layer_shift_left.py`, `TRACKS.md`, `DROPS.md`（**有料 API 呼出ゼロ `\$0`・全体再 OCR ゼロ・本番デプロイ/リモート D1 なし**）
- **主な内容**:
  1. **① 金額/日付 `raw_text` 修復の L0.5 昇格（単一 SSoT）**: `pipeline/base_db/inserters.py` の 8 つの決定的 `repair_*_from_raw_text` 関数・`parse_compact_reiwa_date`・`extract_form13_exp_grants_from_raw_text` を `pipeline/forms/amount_repairs.py` へ抽出し、`inserters.py` は後方互換再エクスポートへ縮約（-607 行）。`parse_form_detail_grid()` で明細行と `page_total` の双方へ L0.5 直適用し、`L1` 前の `batch.db` 生成段階で修復（`_stale_ent` による `entity_id` 破棄を抑止）。
  2. **② `form_13.exp_grants` ＆ `form_02` 番号コード/結合党費/単位枠修正**: `parse_son13_expense_summary_structured()` と `_insert_expense_summary13_row()` に `extract_form13_exp_grants_from_raw_text` を接続。`parse_son2_summary_structured()` の Rule L2-1 を先頭区分記号（`ニ`/`1`/`I` 等）とドット埋めゼロ（`. . 0`）へ対応させ、`(2)寄附` 前の結合 `金額 員数` 行・単位枠誤読（`1.6 | 山方 | 千 | o`）→ `0` を修正。
  3. **③ ditto・小計/非エンティティ漏出判定の Shift-Left**: `strip_attached_ditto_noise` / `is_ditto_token` / `is_subtotal_leak_name` / `is_non_entity_reference_name` を `pipeline/cleansing/name.py` へ集約し、`core_etl.py`（-96 行）・`base_db/metadata.py`・`forms/details.py` から共通参照。`details.py` で OCR 崩れ ditto（`同上1` 等）・同一頁一意住所 ditto 継承と漏出除外を `L1` 前に実行。
  4. **④ `L1.5` 純粋 DB→DB 同期化**: `extractor.py` `_build_structured_data` を `form_no` `1, 2, 13, 17, 20` へ拡張し、テキスト/OCR/罫線なし全 3 経路で `page_category`（`7,8,11,12,14,15`）と `structured_json` を完結保存。`sync_batch_db_to_base_db()` の既定値を `allow_pdf_fallback=False` へ変更し、`run_batch.py` のフル同期のみ明示 `allow_pdf_fallback=bool(engine_for_base_db is not None)` を指定。
  5. **⑤ 政党/団体 OCR 誤読補正の単一 SSoT 化**: `org_matching.py` の文脈付き誤読補正群（-92 行）を `pipeline/cleansing/name.py` の `strip_japanese_ocr_spaces` / `repair_political_org_ocr_misreads` へ統合し `clean_name()` から呼出（`大分県目田市` 等の実在地名を保護）。
  6. **⑥ Top-K 復号＋一意性ガード付き 6 恒等式ソルバ配線**: `NdlOcrEngine.recognize_cell_topk()` を追加し、`extractor.py` の `form_02` 信頼度 `< 0.985` 数値セルの Top-K 候補を `parse_son2_summary_structured(..., cell_topk_map=...)` → `solve_summary_identities_from_candidates()` へ接続（`status == "unique_solved"` のみ採用、`ambiguous` は不採用）。
  7. **`AGENTS.md` §3.1 更新**: 4 層記述を **6 層責務境界（`L0`〜`L3/Stage 4`）＋本来責務/禁止アンチパターン表** へ改定。

### 【Drop 183】`[DP]`/`[FM]` `exact_but_lost_amounts=133` ＆ `no_subtotal=1,091` 解消（`details.py` 拡張・L2 `P10/P11`・`subdivide_tall_bands` Pass 1b 局所再 OCR＋Stage 4/FundMesh 同期）（`\$0`）（2026-12-26）
- **主な変更対象**: `pipeline/forms/details.py`, `scripts/repair_drop182_detail_subtotals.py`, `scripts/reocr_detail_subtotal_mismatches.py`, `testing/dp/test_ocr_improvements_drop180.py`, `data/quality_priority_matrix_history.json`, `seijishikin_summary.js`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**有料 API 呼出ゼロ `\$0`・Muse シート書込ゼロ・全体再 OCR ゼロ・本番デプロイ/リモート D1 なし**）
- **主な内容・定量結果**:
  1. **事前バックアップ**: `D:\local_data\Giin\backups\20261226_124804\base.db`（`1,103,343,616 B`, `quick_check=ok`）。
  2. **Step 1 — 恒久パーサ修正（`pipeline/forms/details.py`）＆ L2 修復 `P10/P11`（`scripts/repair_drop182_detail_subtotals.py`・`3.7s` / `\$0`）**:
     - `is_page_total` / `skip_date_detection` に `この頁のハ` / `この貝のハ`（末尾 `計/言/記` なし）を追加し、`f16 p.86` 等での千円欄→日付誤認を解消。
     - `is_merged_page_total_and_other` に空白区切り数値・1 数値融合フッタ（`この頁の小計 その他の寄附 | 4200 0 |` → `42,000`、`この頁の小計 その他の寄附 合計 | 3 0 0 0 0 0 |` → `300,000`）の救済を追加。
     - L2 `P10_OTHER_ANY_LEAK`（`78` 頁、`form_05`/`16` CHECK 制約回避済）・`P11_HEADER_OR_SUB_LEAK`（`25` 頁、ヘッダ誤抽出は `amount=NULL` 非破壊退避・`このへ | ージの計` は `page_subtotal` 化）・`P1 dsum >= 1000` 誤爆防止ガードを適用し、計 **`121` 頁 / `154` 行**を修復（`4,628 / 6,826 (67.80%) → 4,725 / 6,822 (69.26%, +1.46pt)`）。
  3. **Step 2 — 対象限定再 OCR（`scripts/reocr_detail_subtotal_mismatches.py`・`1,145` 頁 / `\$0`）**:
     - `--prev-progress-jsonl` / `--only-statuses`・`subdivide_tall_bands=True` Pass 1b フォールバック（`det_rows==0` または `sub_amt is None` 時）・`exact_but_lost_amounts` 安全採用緩和＋`false_zero_blocked` ガード（`old_sub > 0` かつ `new_sub == 0` 遮断）を追加。
     - パイロット `25` 頁＋残余全 `1,120` 頁（`16m57s`, `1.11 p/s`, `err=0`）を実行し、**`adopted_exact=64`**・**`adopted_improved=69`**（計 **`133` 頁採用**: `rapid_ppocrv6=121`, `rapid_ppocrv6_subdiv=12`）・**`false_zero_blocked=42`**。`entity_sequences` 完全一致確認済（`base.db` == `batch.db`: `D=42,686 / M=1,466 / P=181,078 / U=35,377`）。
  4. **Step 3 — 前後 3 指標定量比較（Stage 4 SSoT `343.69s`＋ローカル FundMesh 同期 `374.69s`）**:
     - **明細頁小計アンカー一致率**:

       | 様式 | Drop 181 基準 | Drop 182 後 | Final (Drop 183) | 変化幅 (vs 181) | `ABS(diff)` (182 → 183) |
       |:---|---:|---:|---:|---:|---:|
       | **全体** | `3,992 / 7,253` (`55.04%`) | `4,628 / 6,826` (`67.80%`) | **`4,774 / 6,756` (`70.66%`)** | **`+15.62pt`** | `¥1,093.1B → ¥962.4B` (`-12.0%` / vs 181 `-52.9%`) |
       | `form_05` | `37 / 76` (`48.68%`) | `43 / 75` (`57.33%`) | **`44 / 75` (`58.67%`)** | `+9.99pt` | `¥76.3M → ¥76.2M` |
       | `form_07` | `431 / 1,281` (`33.65%`) | `583 / 1,249` (`46.68%`) | **`602 / 1,207` (`49.88%`)** | `+16.23pt` | `¥142.1B → ¥24.0B` (`-83.1%`) |
       | `form_14` | `155 / 370` (`41.89%`) | `178 / 295` (`60.34%`) | **`187 / 290` (`64.48%`)** | `+22.59pt` | `¥97.1M → ¥75.8M` (`-21.9%`) |
       | `form_15` | `3,279 / 5,369` (`61.07%`) | `3,693 / 5,050` (`73.13%`) | **`3,810 / 5,027` (`75.79%`)** | `+14.72pt` | `¥948.6B → ¥936.0B` |
       | `form_16` | `90 / 157` (`57.32%`) | `131 / 157` (`83.44%`) | **`131 / 157` (`83.44%`)** | `+26.12pt` | `¥2.17B → ¥2.17B` |

     - **収支 0 円完全一致率**（`political_funds_public.db`）: **`18,532 / 21,328 (86.9%)`**（回帰ゼロ完全維持）。
     - **団体間突合**（`core_inter_org_reconciliation`）: `matched` **`6,457 → 6,458 (+1 ペア / vs 179 +7)`** / 非一致総 `ABS(diff)` **`¥26,068,484,705 → ¥26,050,713,411 (-¥17.8M / vs 179 -¥34.4M)`**（`amount_mismatch: 3,608 / ¥10,951,588,830`, `receiver_only: 7,879 / ¥6,333,523,971`, `sender_only: 15,806 / ¥8,765,600,610`）。
     - **ローカル FundMesh 確認**: `orgs=17,944 / nodes=258,178 / edges=342,966`（Port `8012` 配信確認済）。
  5. **Step 4 — テスト検証**: `test_ocr_improvements_drop180`（Drop 183 テスト追加）＋`test_base_db`＋`test_core_ssot` **71/71 OK (`5.36s`)**、`testing/run_test_suite.py --scope giin` **Gate 1〜4 全合格 (`2.85s`)**。

### 【Drop 182】`[DP]`/`[FM]` 明細頁小計アンマッチ解消（L2 決定論的修復 P1〜P9＋全残余不一致頁 `PPOCRV6` 局所再 OCR＋Stage 4/FundMesh 同期）（`\$0`）（2026-12-26）
- **主な変更対象**: `pipeline/forms/details.py`, `pipeline/extractor.py`, `scripts/repair_drop182_detail_subtotals.py`, `scripts/reocr_detail_subtotal_mismatches.py`, `testing/dp/test_ocr_improvements_drop180.py`, `data/quality_priority_matrix_history.json`, `seijishikin_summary.js`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**有料 Gemini API 呼出ゼロ `\$0`・Muse シート書込ゼロ・全体再 OCR ゼロ・本番デプロイ/リモート D1 なし**）
- **主な内容・定量結果**:
  1. **事前バックアップ**: `D:\local_data\Giin\backups\20261226_112500\base.db`（`1,101,602,816 B`、`quick_check=ok`）。
  2. **Step 1 — 恒久パーサ修正（`pipeline/forms/details.py`）＆ L2 決定論的修復（`scripts/repair_drop182_detail_subtotals.py`・`\$0`）**:
     - `is_merged_page_total_and_other` 判定前に右欄注記 `_fn_cut_re` を除去（Drop 181 における `UID=9691 p.57` 等の誤分類を根治）。`その他の支ニ | 2 | の支出と合計の欄は...` 除外、先頭単位ノイズ `'1,00'` 除去、左端優先フォールバック、`1 -`/`11 -`/`21 -`/`1 月-` 枠線ノイズ除去、`・支部選管等へ` / `への支[出土上]` 注記切断を追加。
     - `is_page_total` ＆ `skip_date_detection` に `この頁のハ計` / `この頁のハ言` / `この頁のハ記` / `この貝のハ計` / `このページの計` 等を追加し、千円欄（例: `6 1 5`）が日付 `R6/1/5` に誤認識されるバグを根治。
     - L2 修復 P1〜P9（P1 末尾連結除去 `218`, P2 先頭単位除去 `28`, P3 注記誤分類 `33`, P4 融合フッタ `3`, P5 厳密セル一致 `12`, P7 ピリオド桁区切り `85`, P8 `NULL` 明細 0 円完全一致復元 `44`, P9 小計再結合 0 円完全一致 `16`）を本実行（計 **`439` 頁 / `560` 行**修復、`3,992 / 7,253 (55.04%) → 4,353 / 7,220 (60.29%)`）。
  3. **Step 2 — 全残余不一致頁の局所再 OCR（`scripts/reocr_detail_subtotal_mismatches.py`・`\$0`）**:
     - `RapidOcrEngine` へ `intra_threads` オプションを追加（`EngineConfig.onnxruntime.intra_op_num_threads=2`, `inter_op_num_threads=1`）し 6 ワーカー時の ONNX スレッド競合（18.6 コア飽和・`0.08 p/s`）を解消 → **`1.81 p/s`（約 22 倍高速化）**。
     - 厳密採用ゲート（`new_non_null_rows >= old_non_null_rows`・`exact` または `abs_diff` 50% 以上縮小）・Drop 179 `entity_sequences` 双方同期＆既存 `entity_id` 継承付きで、**残余全 `2,862` 不一致頁**（`pilot 25` + `check 30`［重複 5 除く実質 25］ + `full 2,812`）を `PPOCRV6`/`small`（`LangRec.JAPAN`）＋HSV 朱肉除去で検査（**`err=0`**・**`adopted_exact=603`**・**`adopted_improved=234`**・計 **`837` 頁採用**・`lost_amounts`/`exact_but_lost_amounts` 等の安全ガード作動 `370` 頁）。
     - `entity_sequences` 完全一致確認済（`base.db` == `batch.db`: `D=42,668 / M=1,466 / P=180,949 / U=35,279`）。
  4. **Step 3 — 前後 3 指標定量比較（Stage 4 SSoT 再構築 `831.5s`＋ローカル FundMesh 同期 `405.34s`）**:
     - **明細頁小計アンカー一致率**（`scripts/audit_detail_page_subtotals.py`）:

       | 様式 | Drop 181 基準 | Step 1 (L2) 後 | Final (Drop 182) | 変化幅 (vs 181) | `ABS(diff)` (Drop 181 → 182) |
       |:---|---:|---:|---:|---:|---:|
       | **全体** | `3,992 / 7,253` (`55.04%`) | `4,353 / 7,220` (`60.29%`) | **`4,628 / 6,826` (`67.80%`)** | **`+12.76pt`** | `¥2,042.8B → ¥1,093.1B` (`-46.5%`) |
       | `form_05` | `37 / 76` (`48.68%`) | `40 / 76` (`52.63%`) | **`43 / 75` (`57.33%`)** | `+8.65pt` | `¥324.9M → ¥76.3M` (`-76.5%`) |
       | `form_07` | `431 / 1,281` (`33.65%`) | `518 / 1,268` (`40.85%`) | **`583 / 1,249` (`46.68%`)** | `+13.03pt` | `¥276.6B → ¥142.1B` (`-48.6%`) |
       | `form_14` | `155 / 370` (`41.89%`) | `166 / 369` (`44.99%`) | **`178 / 295` (`60.34%`)** | `+18.45pt` | `¥2.26B → ¥97.1M` (`-95.7%`) |
       | `form_15` | `3,279 / 5,369` (`61.07%`) | `3,504 / 5,350` (`65.50%`) | **`3,693 / 5,050` (`73.13%`)** | `+12.06pt` | `¥1,756.9B → ¥948.6B` (`-46.0%`) |
       | `form_16` | `90 / 157` (`57.32%`) | `125 / 157` (`79.62%`) | **`131 / 157` (`83.44%`)** | `+26.12pt` | `¥6.79B → ¥2.17B` (`-68.1%`) |

     - **収支 0 円完全一致率**（`data/political_funds_public.db`）: Drop 179 `18,532 / 21,328 (86.9%)` → **Drop 182 `18,532 / 21,328 (86.9%)`（回帰ゼロ完全維持）**。
     - **団体間突合**（`core_inter_org_reconciliation`）: `matched` **`6,451 → 6,457 (+6 ペア)`** / 非一致総 `ABS(diff)` **`¥26,085,086,861 → ¥26,068,484,705 (-¥16,602,156)`**（`amount_mismatch: 3,606 / ¥10,951,347,450`, `receiver_only: 7,886 / ¥6,351,902,560`, `sender_only: 15,803 / ¥8,765,234,695`）。
     - **ローカル FundMesh 確認**: `orgs=17,944 / nodes=258,211 / edges=342,985`、Port `8012` にて `assets/index-_sU53rr8.js`（`200 text/javascript`）および `/data/data_quality_R7.json`（`200 application/json`）配信確認済。
  5. **Step 4 — テスト検証**: `test_ocr_improvements_drop180.py`（Drop 182 パーサ・L2 P1〜P9・`intra_threads` 追加）＋`test_base_db.py`＋`test_core_ssot.py` **69/69 OK (`7.45s`)**、`testing/run_test_suite.py --scope giin` **Gate 1〜4 全合格 (`3.19s`)**。

### 【Drop 181】`[DP]` `RapidOcrEngine` 既定 `PPOCRV6`/`small` 修正＋明細頁小計行混入パーサ修正＋小計監査 `other_aggregate` 除外（`\$0`）（2026-12-26）
- **主な変更対象**: `pipeline/extractor.py`, `pipeline/forms/details.py`, `pipeline/detail_page_auditor.py`, `testing/dp/test_ocr_improvements_drop180.py`, `TRACKS.md`, `DROPS.md`（**有料 API 呼出ゼロ `\$0`・`base.db`/`public.db` 書込ゼロ・本番デプロイなし**）
- **主な内容・定量結果**:
  1. **`RapidOcrEngine` 既定修正（`pipeline/extractor.py`）**: `rapidocr 3.10.1` 実測で `PP-OCRv5` モバイルが `japan` 非対応（`ValueError`）と判明し、4 者比較（NDLOCR-Lite v2.0 / `PP-OCRv4` JP / `PP-OCRv6 small` / `PP-OCRv6 medium`）で `PP-OCRv6 small` が最速（`1,510.5 ms`・`medium` 比 4.89 倍高速）かつ小計検出 `10/15`・平均信頼度 `0.798` だったため、既定を **`PPOCRV6` / `small`（`ModelType.SMALL`, `LangRec.JAPAN`）** へ変更（`tiny`/`small`/`medium`/`mobile`/`server` 対応）。
  2. **小計行混入・融合フッタ修正（`pipeline/forms/details.py`）**:
     - `is_merged_page_total_and_other` を新設し、`こ の 計 その他の支出 | 143,900 87,512` 等の融合フッタを `page_total=143,900` と `other_aggregate=[87,512]` へ正しく分離。
     - `is_page_total` に `このの計` / `このの小計` / `このの頁` / `の頁の計` / `この小叶` / `re.search(r"この.{0,2}の小?計", clean_head)` を追加し、ピリオド桁区切り（`4,937.181 → 4,937,181`）を正規化。
     - `is_other_agg` に新字体「`その他の寄付`」系キーワードを追加。
  3. **明細頁小計アンカー監査の比較基準修正（`pipeline/detail_page_auditor.py`）**: `この頁の小計` が `other_aggregate`（その他の寄附/支出）を含まないため、`detail_sum` 集計を `row_kind = 'detail'` 限定へ修正（`other_agg_sum` は別列で出力）。**`7,253` 頁中の一致頁が `1,700 (23.4%) → 3,992 (55.0%)`（`+2,292` 頁、`form_07`: `20.2%→33.7%`, `form_14`: `11.1%→41.9%`, `form_15`: `23.7%→61.1%`）**。
  4. **実 PDF 4 頁再検証（`1210 p.9`, `3729 p.7`, `25 p.12`, `32 p.11`）**: NDLOCR-Lite v2.0 および既定 `RapidOcrEngine()`（`PPOCRV6`/`small`）の**双方とも 4/4（計 8/8）すべて `diff=0` 完全一致**を確認。
  5. **検証**: `py_compile` 全 4 ファイル Exit `0`、DP 関連単体テスト（`test_ocr_improvements_drop180` 8 件＋`test_pipeline_batch`＋`test_cr_ba_05_l0_preprocessing`＋`test_gemini_summary_verifier`）全合格、`testing/run_test_suite.py --scope giin` Gate 1〜4 全合格（`1.37s`）。

### 【Drop 180】`[DP]` OCR パイプライン改善（優先度 1〜6：層別ゴールドセット・PARSeq Top-K ソルバ・Gemini Tier 2 高 DPI/キャッシュ最適化・朱肉除去・明細頁小計監査・`rapidocr` 日本語化/`TableCenterNet`）（`\$0`）（2026-12-26）
- **主な変更対象**: `pipeline/ocr_goldset.py`, `scripts/eval_ocr_goldset.py`, `pipeline/column_constraints.py`, `pipeline/identity_solver.py`, `pipeline/gemini_summary_verifier.py`, `scripts/verify_reports_gemini.py`, `pipeline/extractor.py`, `pipeline/detail_page_auditor.py`, `scripts/audit_detail_page_subtotals.py`, `pipeline/table_centernet_fallback.py`, `scripts/benchmark_table_detectors.py`, `requirements.txt`, `testing/dp/test_ocr_improvements_drop180.py`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・`base.db`/`public.db` 書込ゼロ・本番デプロイなし・`git push` なし**）
- **主な内容・定量結果**:
  1. **優先度 1（層別ゴールドセット `goldset_r7_v1.json`・`n=240`）**: `R7_verified.json`（5,748 件）から 6 層（`source_error=63`, `correction_or_handwritten=17`, `dual_column_pref=40`, `multipage_56=40`, `national_soumu=40`, `standard_pref=40`）を固定。`base.db` 生 OCR（オーバーライド前）のベースライン評価は **`report_exact_all18 = 64 / 239 (26.8%)`**・**`field_exact = 3,377 / 4,302 (78.5%)`**・**`identity_pass = 60 / 239 (25.1%)`**・`false_pass = 0`・`klm_swap = 1`（`dual_column_pref` は **`0 / 40 (0.0%)`**）。
  2. **優先度 2（PARSeq Top-K ロジット＆一意性ガード付き 6 恒等式ソルバ）**: `_AMOUNT_CHARS` へ `△▲-ー−` を追加、`apply_logit_mask_and_decode_topk()` を新設。`pipeline/identity_solver.py` は最小変更距離で解が**厳密に 1 件**のときのみ `unique_solved` を返し、2 件以上は `ambiguous` として自動確定を拒否。
  3. **優先度 3（Gemini Tier 2 高 DPI PNG / 表クロップ / 暗黙キャッシュ最適化）**: `render_pages_image_b64()`・`_crop_page_table_region()`・`tier2_images_loader` を追加し、`verify_reports_gemini.py` に `--tier2-dpi 300` / `--tier2-format png` / `--tier2-crop-table` を配線。`build_gemini_request_payload()` の `parts[0]` を「固定指示 → 都道府県ヒント → 可変ページ番号」順に再配置。
  4. **優先度 4（HSV 赤色訂正印除去 2 パスデコード）**: `remove_red_stamp_ink()` を追加し、赤色検知された金額セル（`amount`/`single_digit`/幅広 `form_05`）で朱肉除去後の再 OCR 結果を比較採用。
  5. **優先度 5（明細頁小計アンカー監査）**: `form_05`/`07`/`14`/`15`/`16` の単一小計頁 **`7,253` 頁**を監査し、**`1,700` 頁一致（`23.4%`）・`5,553` 頁不一致**（内訳: `form_05: 37/76`, `form_07: 259/1,281`, `form_14: 41/370`, `form_15: 1,273/5,369`, `form_16: 90/157`）を 2 行ヘッダ UTF-8-BOM CSV（`D:\local_data\Giin\private\detail_page_subtotal_mismatches.csv`）へ出力。`form_15` の `R7` 日付連結（末尾 `155`/`157`）等の大規模な小計誤読パターンを特定。
  6. **優先度 6（`rapidocr 3.10.1` 日本語化＋`TableCenterNet` 遅延フォールバック）**: `rapidocr 3.10.1` を導入し `RapidOcrEngine` を `LangRec.JAPAN` + `PPOCRV5` 優先構成へ移行（旧 `rapidocr-onnxruntime` は未導入時フォールバックのみ）。同梱 `tablecenternet` の遅延ラッパー（`enable_table_centernet_fallback=False` 既定）と比較 CLI（`scripts/benchmark_table_detectors.py`）を追加。
  7. **検証**: `py_compile` 全 12 ファイル正常、`test_ocr_improvements_drop180.py` 全 7 件合格、関連 DP テスト（`test_gemini_summary_verifier`/`test_cr_ba_05_l0_preprocessing`/`test_abr_and_nta_api`/`test_pipeline_batch`）62 件（スキップ 3 件除く）全合格、`testing/run_test_suite.py --scope giin` Gate 1〜4 全合格（1.44s）。

### 【Drop 179】`[DP]`/`[FM]` `batch.db` ↔ `base.db` `entity_sequences` 同期・衝突ガード恒久修正＋衝突 `677` 件無損失復元＋P6/P7 5 団体 PNG 目視確定（`\$0`）（2026-12-26）
- **主な変更対象**: `pipeline/entity_id/registry.py`, `pipeline/entity_id/__init__.py`, `pipeline/base_db/inserters.py`, `pipeline/base_db/sync.py`, `run_batch.py`, `scripts/repair_drop179_entity_collisions.py`, `testing/dp/test_base_db.py`, `seijishikin_overrides/R7_verified.json`, `data/quality_priority_matrix_history.json`, `seijishikin_summary.js`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **主な内容・定量結果**:
  1. **バックアップ**: `D:\local_data\Giin\backups\20261226_095857\base.db`（`1,101,393,920 B`、`quick_check=ok`）。復元元は pre-Drop178 `D:\local_data\Giin\backups\20261226_090830\base.db`。
  2. **恒久修正（`entity_sequences` 同期漏れ＆`INSERT OR REPLACE` 上書き根治）**:
     - `pipeline/entity_id/registry.py`: `sync_entity_sequences(src_conn, dst_conn)` を新設（`next_seq` と実 ID 最大値 `+1` の大きい方へ `D/M/P/U` 全接頭辞を安全引き上げ）。
     - `pipeline/base_db/inserters.py`: `_copy_entities_to_base()` を非破壊化（既存 ID と異型・無関係名の衝突時は絶対に上書きせず `register_or_get_entity()` で新規採番して `entity_id_remap` を返却、`entity_id_aliases` も `INSERT OR IGNORE`＋リマップ対応）、`_insert_detail_row()` の `_stale_ent` 再読込バグを除去＆`entity_id_remap` 適用。
     - `pipeline/base_db/sync.py` / `run_batch.py`: 同期前・L1 エンリッチ前に双方の `entity_sequences` を同期（単体テストの一時 DB は本番 `base.db` 非参照に隔離）。
  3. **無損失復元・再採番（`scripts/repair_drop179_entity_collisions.py`・`42.73s`）**:
     - `entity_sequences` を双方 **`D: 42413 / U: 35034 / M: 1466 / P: 180755`** へ完全同期。
     - 衝突 **`677` 件**（`D: 260, P: 324, U: 93`）を `base.db` でバックアップから無損失復元＆新規採番し、Drop 178 新規 45 報告書中の **`1,075` 明細行**（`f05:11 / f07:247 / f11:60 / f14:4 / f15:753`）を付け替え（残衝突参照 **`0` 件**）。
     - `D000000021720` は `自由民主党愛媛県石油販売業支部` (`pref_code='38'`) へ完全復元、`u=21337 兵庫県医師連盟` の `神戸市医師連盟!` は `D000000042197` (`pref_code='28'`) へ分離（愛媛誤リンク **`0` 件**）。
  4. **新規同期 P6/P7 5 団体の PNG 目視確定（`seijishikin_overrides/R7_verified.json`・6/6 会計恒等式完全一致）**:
     - `u=21342 埼玉県薬剤師連盟`（表紙 `is_fund_mgmt_org=0` 修正、会費 `23,716,000`・交付金 `1,268,000`・その他 `78,208` → `25,062,208`）
     - `u=21371 中部エネルギーフォーラム`（本年収入 `12,791,570`・支出 `11,239,210`・経常 `49,210`・政治活動 `11,190,000`）
     - `u=21372 四国電力労働組合政治連盟`（本年収入 `31,885,618`・その他 `348,618`）
     - `u=21376 浜野よしふみを支援する会`（政治団体寄附訂正印 `31,522,532`・その他 `31,208` → `31,553,740`）
     - `u=21377 製薬産業政治連盟`（本年収入 `58,100,000`・事業収入 `58,100,000`）
  5. **Stage 4 SSoT・副次効果**:
     - **P1/P2/P3/P4/P6/P7 すべて `データ調整中 0.0%` 完全ゼロ化達成**（`0円完全一致`: `18,527 → 18,532 / 21,328 (86.9%, +5)`、団体調整中 `2,793 / 21,055 (13.3%)`、`原本記載ミス 2`）。
     - 衝突修復の副次効果により団体間突合 **`matched 6,361 → 6,451 (+90)`**・非一致総 `ABS(diff)` **`¥26,695,183,111 → ¥26,085,086,861 (-¥610.1M)`**（`P4` 要解消 `-688`, `P8` 要解消 `-347`, `P6` 要解消 `-120`, `P3` 要解消 `-113`）。
  6. **検証結果**: `test_drop179_sequence_sync_and_collision_guard` PASS、`testing/run_test_suite.py --skip-live-abr` **Gate 1〜4 全合格（`py_compile` 186 件・`26.41s`）**、`sync_local_fast.py` および Port `8012` `/data/data_quality_R7.json` 確認。

### 【Drop 178】`[DP]`/`[FM]` 団体間不一致 抜本改善 Step 3＋残余 P4 4 冊解消＋新分類「原本記載ミス (`source_error`)」＋上位未データ化相手先 45 PDF ローカル OCR（`\$0`）（2026-12-26）
- **主な変更対象**: `seijishikin_overrides/R7_verified.json`, `pipeline/core_schema.py`, `pipeline/org_matching.py`, `pipeline/exporters.py`, `pipeline/base_db/inserters.py`, `pipeline/core_etl.py`, `scripts/repair_drop178_step3.py`, `scripts/digitize_top_missing_counterparties.py`, `fundmesh/scripts/export_from_giin.py`, `fundmesh/worker/index.ts`, `fundmesh/src/types/graph.ts`, `fundmesh/src/components/{DataQualityView,DetailPopup,MeceStackedAreaChart}.tsx`, `data/quality_priority_matrix_history.json`, 各単体テスト（`test_base_db.py`, `test_core_ssot.py`, `test_analytics_and_quality.py`, `workerCompat.test.ts`, `DataQualityView.test.tsx`, `DetailPopup.test.tsx`）, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **主な内容・定量結果**:
  1. **バックアップ**: `D:\local_data\Giin\backups\20261226_090830\base.db`（`1,097,715,712 B`、`quick_check=ok`）。
  2. **残余 P4 `政党の支部` 4 冊 PNG 目視確定 & 新分類「原本記載ミス (`source_error`)」実装**:
     - `u4478`（`日本共産党宮崎県北部地区委員会`）: 手書き党費・会費 **`704,170`** 反映 → `8,996,413 == 8,996,413`（`manual_verified`・`0円完全一致`）。
     - `u982`（`自由民主党北海道札幌市白石区第四支部`）: 手書き党費・会費 `168,000 →` **`16,800`** 反映 → `1,374,800 == 1,374,800`・`1,687,782 == 1,687,782`（`manual_verified`・`0円完全一致`）。
     - `u4911`（`自由民主党山口県防府市第二支部`）: 原本「その2」党費・会費欄空欄（差額 `¥48,400`）→ `source_error`（調整中から分離）。
     - `u11039`（`公明党西高知総支部`）: 原本 PDF 全 13 頁に「その6」未添付（差額 `¥530`）→ `source_error`（調整中から分離）。
     - `core_schema.py` / `exporters.py` / `export_from_giin.py` / `worker/index.ts`（13 要素 `breakdown` 後方互換デコード）/ `DataQualityView.tsx` / `DetailPopup.tsx` / `MeceStackedAreaChart.tsx` に `source_error`（紫バッジ・説明バナー・一覧セクション・3 値排他分類）を統合。
  3. **Step 3 決定的修復（`scripts/repair_drop178_step3.py`・OCR ゼロ）**:
     - **Pass 1（縦罫線先頭 `'1 '` 誤膨張修復）**: `form_15` `4` 行 / **`-¥130,000,000`**（`u=452 id=507664/507652`, `u=4796 id=272607/272602`）。
     - **Pass 2（順序金額重複頁 dedup・均一少額誤爆防止ガード付き）**: `form_07` `u=9416 中田宏事務所` `p.6` `13` 行 / **`-¥59,069,286`** を `page_subtotal` へ再分類（`amt_match_ratio=1.0`, `date_match_ratio=0.923`, `detail_sum_after=59,069,286 == summary`）。
     - OCR 誤読正規化（`自由民三党`/`公明覚'`/`蓮剤師`/`税理土`/`[県府都道]部連合会→支部連合会`）・構造化スロット ER（`pref_fed`/`hc_prop`/`hc_const`/`hr_const`＋`第N区` 安全ガード）・`PASS_TRUNCATED_FEDERATION` 追加。
  4. **上位未データ化相手先 45 PDF ローカル OCR & 差分同期（`scripts/digitize_top_missing_counterparties.py`）**:
     - O(1) フラットディレクトリ探索で `1,861` 候補から **`45 PDF / 743 頁`（対象差額 `¥903,241,389`）** を選定し、5 ワーカー（`auto`: NPU/GPU/CPU）で全件ローカル OCR・L1 エンリッチ（`error=0`, `631.51s`, `1.18 p/s`）＆差分 `base.db` 同期（`45` 報告書 / `214` 固定様式 / `2,747` 明細行, `97.08s`）。
  5. **Stage 4 SSoT・主要到達点**:
     - **P1〜P4 すべて `データ調整中 0.0%` 完全ゼロ化達成**（P1 `13/13`, P2 `3/3`, P3 `2,857/2,857`, **P4 `8,003`＝一致 `8,001` / 原本ミス `2` / 調整中 `0`**）。
     - **`0円完全一致`**: `18,505` → **`18,527 / 21,328 (86.9%, +22)`**（団体調整中 `2,798 / 21,055 (13.3%)`、`org_source_error=2`）。
     - **主要ペア**: `公明党兵庫県本部→公明党` **`matched ¥18,985,103`**・`公明党兵庫県本部→公明党中央神戸総支部` **`matched ¥2,353,065`**・`公明党山口県本部→公明党` **`matched ¥1,505,200`**・`電機連合政治活動委員会→国民民主党参議院比例区第1総支部` **`matched ¥30,000,000`**・`未来経営研究会→中田宏事務所` `¥34M vs ¥34.95M (-¥950k)`・`兵庫県医師連盟→日本医師連盟` **`matched ¥47.6M`**・`北海道医師連盟→自民群馬参比35` **`matched ¥5.0M`**。
     - **次 Drop 179 候補**: 新規同期 45 冊の確認時に検知した `batch.db` ↔ `base.db` `entity_sequences` 同期漏れ＆`_copy_entities_to_base` `INSERT OR REPLACE` 衝突ガード修正（例: `u=21337` の `神戸市医師連盟!` → `D000000021720` `自由民主党愛媛県石油販売業支部`）。
  6. **検証結果**: FundMesh Python **`65/65 OK`**、Vitest **`53/53 OK`**、`tsc -b && vite build` 成功、`testing/run_test_suite.py --skip-live-abr` **Gate 1〜4 全合格（`py_compile` 185 件・`23.45s`）**、`sync_local_fast.py` **`404.51s`**（`orgs=17,944`, `nodes=257,243`, `edges=342,770`）、Port `8012` 資産マニフェスト再読込＆`/data/data_quality_R7.json`・`/api/node/:id/neighbors`・実ブラウザ確認済。

### 【Drop 177】`[DP]`/`[FM]` 団体間不一致 抜本改善 Step 2（柱 2：様式間整合・`form_13.exp_grants` 補完・`batch.db` `form_07` 回収・PNG 目視・OCR ゼロ・`\$0`）（2026-12-26）
- **主な変更対象**: `pipeline/base_db/inserters.py`, `pipeline/core_etl.py`, `scripts/repair_drop177_step2_cross_form.py`, `testing/dp/test_base_db.py`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・OCR ゼロ・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **主な内容・定量結果**:
  1. **バックアップ**: `D:\local_data\Giin\backups\20261226_083207\base.db`（`1,096,859,648 B`、`quick_check=ok`）。
  2. **恒久 L2 パーサ・クリーン枠ガード改修（`inserters.py` / `core_etl.py`）**:
     - `repair_glued_date_amount_from_raw_text()`: 右側日付不在・次セル 3 桁枠/`/` 除外・`existing_date_str` 整合・`base_s` 末尾 `00`/`000`・左側累計厳密一致の 6 ガードに加え、`u=9977` 型の誤読年号（`1 6 27` 等）・2 セル `M D`（`8 15`）向け厳密分岐を追加。
     - `extract_form13_exp_grants_from_raw_text()`: 空白/縦棒分割・欠損ラベル（`(5) 寄 附 金` / `(5) 附 金` / `調 寄 | 査 附` 等）および末尾 `円`/`゚` ノイズに対応し、`0 <= val <= political_expense_total` かつ `100 | 100` 除外を徹底。
     - `_extract_strict_clean_box_amount()`: 単位接頭辞に `白力|白方|日方` を追加、複数日付セル・先頭 `'0'`・`'1 1'`/`'11'` 罫線直後 `'1'`・百万桁枠末尾空白 `' 1'`（`5 0 1 | 0 0 0 | 0 0 0` 等の縦破線誤膨張）を遮断。
  3. **本番 `base.db` 適用（`scripts/repair_drop177_step2_cross_form.py` Passes 1–7）**:
     - **Pass 1（`form_13.exp_grants` 補完・総計列非変更）**: `3,171 → 7,233`（`+4,062` 報告書、主要 7 本部全件取得：`9691=¥10.52B`, `9659=¥4.18B`, `9532=¥2.33B`, `9539=¥2.01B`, `9489=¥1.43B`, `9410=¥2.30B`, `13481=¥754.3M`）。
     - **Pass 2（日付連結金額修復・総括一致報告書保護）**: `form_05` `6` 行（`u=9977`, `-¥320.7M` -> `¥632,000`）・`form_07` `1,038` 行（`1,020`＋`18`, `-¥4.65B`）・`form_14` `3` 行（`u=17945`, `-¥612.5M`）・`form_15` `6` 行（`-¥143.3M`）。
     - **Pass 3（集計/総括頁漏出の `page_subtotal` 再分類）**: `form_05` `12` 行（`u=3263, 3277, 3833, 3866`, `-¥502.4M`）・`form_07` `92` 行（`34`＋`58`, `-¥153.5M`）。
     - **Pass 4（重複頁 dedup、`row_kind='page_subtotal'`）**: ditto トークン除外・総括ガード付きで安全適用。
     - **Pass 5（総括上限キャップ付き `NULL` クリーン枠復元）**: `form_05` `2` 行（`+¥1.30M`）・`form_07` `232` 行（`+¥298.6M`）・`form_15` `95` 行（`+¥381.2M`、`u=9691 id=385547 現地プロジェクト実施部 ¥80M` 復元）・`form_16` **クリーン `148` 行（`+¥1,434,980,475`）**（監査で検知した末尾 `' 1'` 誤膨張 `8` 行/`¥899.05M`［`42816, 42833, 42834, 43023, 44432, 45064, 45399, 45737`］を即時差戻し＋恒久ガード化）。
     - **Pass 6（OCR ゼロ `batch.db → base.db` `form_07` 回収）**: `pdf_files.report_uid` 直接結合により **`122` 報告書 / `535` 行 / `+¥1,178,922,455`** 復元（`u=9504 山本左近政策研究会 +¥224,215,544`、`u=9511 平将明後援会 +¥52,960,355`、`u=11836 陸山会 +¥11,000,000`）。
     - **Pass 7（PNG 目視確定修復）**: `u=9459 公明党` 9 行修正（`form_05 = ¥476,417,833 == 総括表`、差額 **`¥0`**）・`u=1784 自由民主党日高支部` p.4 `id=32986` 修正（`¥1,537,460,800 → ¥460,800`）＋2 行目補完（`¥300,000`、計 `¥760,800`）。
  4. **Stage 4 SSoT・団体間突合改善（Drop 176 → Drop 177、`318.62s`、`0円完全一致 18,505 / 21,283 (86.9%)` 完全維持）**:
     - **`matched`**: `6,224` → **`6,365`（`+141`）**。
     - **`amount_mismatch`**: `3,522` (`¥10.97B`) → `3,558` / **`¥10,877,243,064`（`-¥95.0M`）**。
     - **`sender_only`**: `15,751` (`¥9.59B`) → **`15,585` / `¥9,014,962,281`（`-166` / `-¥573.5M`）**。
     - **`receiver_only`**: `7,790` (`¥6.66B`) → `7,919` / `¥6,824,759,984`。
     - **非一致合計 `ABS(diff_amount)`**: `27,063` (`¥27.22B`) → **`27,062` ペア / `¥26,716,965,329`（`-¥505.9M` / `-1.9%`・Drop 175 比 `-¥2.11B / -7.3%`）**。
     - **`form_05 > summary` 超過額**: `¥3,975,630,471` → **`¥1,985,413,580`（`-50.1%` / `-¥1.99B`）**。
     - **主要ペア改善**: **`自由民主党 → 現地プロジェクト実施部`** **`matched ¥158,000,000`**・**`自由民主党大阪府支部連合会 → 現地プロジェクト実施部`** **`matched ¥30,000,000`**・**`公明党高知県本部 → 公明党`** **`matched ¥6,210,000`**・**`自由民主党茨城県支部連合会 → 自由民主党守谷支部`** **`matched ¥555,000`**。
     - **属性別 `matched` 増分**: P1 `545→547 (+2)`、**P3 `2,611→2,752 (+141)`**、**P4 `5,110→5,189 (+79)`**、**P5 `2,283→2,362 (+79)`**、**P6 `1,030→1,119 (+89)`**、**P7 `787→896 (+109)`**、**P8 `2,430→2,481 (+51)`**。
  5. **検証結果**: DP 単体テスト **`57/57 OK`**（`test_base_db.py`, `test_core_ssot.py`, `test_inter_org_reconciliation.py`）、`testing/run_test_suite.py --skip-live-abr` **Gate 1〜4 全合格（`py_compile` 183 件・`28.99s`）**、FundMesh Python **`64/64 OK`**・Vitest **`50/50 OK`**・`tsc -b && vite build` 成功（`6.95s`）、`sync_local_fast.py` **`130.18s`**（`orgs=17,899`, `nodes=257,330`, `edges=341,613`）、Port `8012` `/data/data_quality_R7.json` HTTP `200` 確認済。

### 【Drop 176】`[DP]`/`[FM]` 団体間不一致 抜本改善 Step 1（柱 1＋柱 3＋柱 4-①②・OCR ゼロ・`\$0`）（2026-12-26）
- **主な変更対象**: `pipeline/base_db/inserters.py`, `pipeline/core_etl.py`, `scripts/repair_drop175_inter_org.py`, `scripts/repair_drop176_step1.py`, `testing/dp/test_base_db.py`, `testing/dp/test_core_ssot.py`, `seijishikin_summary.js`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・OCR ゼロ・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **主な内容・定量結果**:
  1. **バックアップ**: `D:\local_data\Giin\backups\20261226_080305\base.db`（`1,096,822,784 B`、`quick_check=ok`）。
  2. **恒久 L2 パーサ・突合エンジン改修（`inserters.py` / `core_etl.py`）**:
     - **柱 1（対称移転フィルタ・漏出集計行除外）**: `build_inter_org_reconciliation()` から `form_14`（経常経費）、`その他の支出/経費/...`・`小計/合計` 漏出、`form_15` 非「寄附・交付金/負担」の商業・経常費目（ただし `交付金`/`寄附`/`会費`/`パーティー` 等の移転語を含む誤分類行は保持）を除外。
     - **柱 3（3 桁セル構造復元＆`form_15×16` 相互検証）**: ドット中段 4 ゼロ（`.0000.`）、ドット千区切りスキップ→日付番地連結（`repair_dot_thousands_ymd_concat_from_raw_text`）、中段 3 桁枠縦罫線過除去復元（`repair_middle_box_vertical_rule_from_raw_text`・`'7 1'` 誤膨張ガード付）、3 列分割日付 ditto 相手先復元（Pattern F）、`_extract_strict_clean_box_amount()` による `form_15×16` 二重帳簿相互修復（`'10'/'11'/'100'/'111'` 除外）。
     - **柱 4-①（他県同名クラスタ分離＆再発防止）**: `build_core()` で非全国組織の他県 `org_eid` 再利用を遮断し、`reconcile_political_org_clusters()` に `cross_pref_homonym_guard` を追加。
     - **柱 4-②（過年度重複報告書除外）**: 同一 `unique_entity_id` に現行 R7 報告書が存在する場合、併存する `R2..R6` / `teiki01..06` / 山梨 `teiki07` 併存時の旧無印 PDF を `core_inter_org_reconciliation` 集計から除外（`core_reports` 本体は非破壊維持）。
  3. **本番 `base.db` 適用（`scripts/repair_drop176_step1.py`, `18.82s`）**:
     - **Pass 1a（金額修復）**: **`101` 行**（`f05=2, f07=12, f14=2, f15=79, f16=6`；`u13089 id=930059 紀成会` は `'7 1'` ガードで `¥71,000` 保護確認）。
     - **Pass 1b（3 列日付 ditto 復元）**: **`83` 行**（`form_15`；`u13416` `id=485492 宮本しゅうじ後援会 ¥3,000,000`、`id=485493 おち俊之後援会会長後藤茂行 ¥3,000,000`、`id=485495 自民熊本参1 ¥1,000,000` 等）。
     - **Pass 1c（`form_15` ← `form_16` 相互修復）**: **`225` 行 / `+¥60,731,674` net**（`u9659` 東京: `id=378030 ¥1.6M`・`id=378705 ¥62.5M`・`id=378846 ¥7.5M` 復元）＋ETL 内 `form15_repaired_from_clean_form16: 6`。
     - **Pass 2（他県同名クラスタ分離）**: **`1,157` 件**（`wave1_exact_norm_dedup: 918`, `clean_org_name_dedup: 140`, `pol_org_exact_reconcile: 62`, `edge_symbol_strip_exact_merge: 37`）。
  4. **Stage 4 SSoT・団体間突合改善（Drop 175 → Drop 176、`317.82s`、`0円完全一致 18,505 / 21,283 (86.9%)` 完全維持）**:
     - **`matched`**: `6,232` → `6,224`（他県同名 `1,157` 分離・過年度除外に伴う誤一致解消を含む `-8`；主要ペア `立憲→立憲東京`・`全国商工→自民熊本参1` が新規完全一致）。
     - **`amount_mismatch`**: `3,751` (`¥11.92B`) → **`3,522` ペア / `¥10,972,224,714`（`-229` ペア / `-¥943.2M` / `-7.9%`）**。
     - **`sender_only`**: `16,334` (`¥10.16B`) → **`15,751` ペア / `¥9,588,499,256`（`-583` ペア / `-¥576.2M` / `-5.7%`）**。
     - **`receiver_only`**: `7,701` (`¥6.75B`) → `7,790` ペア / `¥6,662,100,802`（`-¥87.9M`）。
     - **非一致合計 `ABS(diff_amount)`**: `27,786` (`¥28.83B`) → **`27,063` ペア / `¥27,222,824,772`（`-723` ペア / `-¥1.61B` / `-5.6%`）**（`actionable >5万円`: `17,161` ペア / `¥27,008,169,485`）。
     - **属性別改善**: **P1 `政党` `matched 500 → 545 (+45 / 3.11倍)`・要解消 `1,655 → 1,550 (-105)`**・**P3 `matched 2,589 → 2,611`・要解消 `6,178 → 5,731 (-447)`**・**P4 要解消 `10,964 → 10,365 (-599)`**・**P6 `matched 1,022 → 1,030`・要解消 `-96`**・**P7 `matched 764 → 787`・要解消 `-38`**・**P8 `matched 2,419 → 2,430`・要解消 `-191`**。
     - **主要ペア改善**: **`立憲民主党 → 立憲民主党東京都総支部連合会`** `¥70.9M 差 → matched (¥150,676,000 == ¥150,676,000)`・**`全国商工政治連盟 → 自由民主党熊本県参議院選挙区第一支部`** `¥70.5M 差 → matched (¥4,500,000 == ¥4,500,000)`・`自由民主党 → 自由民主党山梨県第一選挙区支部` `¥53.2M 差 → ¥13.0M 差 (-¥40.2M)`。
     - 団体数: `org_total 20,732 → 21,010`（他県同名分離）、団体調整中 `2,777 / 21,010 (13.2%)`、他県跨り残 `core_organizations` は `4` 件（`大青会`, `直心会`, `ひまわり会`, `隆盛会`）まで圧縮。
  5. **検証結果**: `testing/dp/test_base_db.py` (`29/29`), `test_core_ssot.py` (`26/26`), `test_inter_org_reconciliation.py` (`1/1`) 全合格、`testing/run_test_suite.py --skip-live-abr` **Gate 1〜4 全合格（`py_compile` 182 件・`20.80s`）**、FundMesh Python **`64/64 OK`**・Vitest **`50/50 OK`**・`tsc -b && vite build` 成功（`5.97s`）、`sync_local_fast.py` **`225.54s`**（`direct-sqlite` `16,966` 件 `52.72s`、`orgs=17,899`, `nodes=257,182`, `edges=341,148`, `inc=¥189.35B`, `exp=¥182.34B`）、Port `8012` `/data/data_quality_R7.json` HTTP `200`（`50,895 B`）確認済。

### 【Drop 175】`[DP]`/`[FM]` 残余 `form_05` 局所再 OCR & 団体間 ditto/二重余剰ゼロ/`| 100 |`/PNG 目視 5 件修復（2026-12-26）
- **主な変更対象**: `pipeline/forms/details.py`, `pipeline/base_db/inserters.py`, `scripts/recover_form05_underextracted.py`, `scripts/repair_drop175_inter_org.py`, `testing/dp/test_base_db.py`, `seijishikin_summary.js`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **主な内容・定量結果**:
  1. **バックアップ & 原本 PNG 目視確認（`\$0`）**:
     - `D:\local_data\Giin\backups\20261226_071213\base.db`（`1,096,101,888 B`、`quick_check=ok`）。
     - `pypdfium2` 描画で原本確認: `1210_chiba_jcp_p29.png`（`id=241737` `2,070,157`）、`2554_sansei_osaka_p30.png`（`id=256864` `64,370`・`R6/5/14`・`参政党大阪第14支部`）、`2554_sansei_osaka_p37.png`（`id=30614` `58,100`・`R6/2/6`・`参政党大阪第5支部`）、`984_sapporo_p35.png`（`id=516907` `200,000`）、`9532_part_p98.png`（`2025_総務省_日本共産党中央委員会（１９／２２）〔支出(19)〕.pdf` p.98、`id=359177` `6,838,166`）、`196_kyoto_jcp_p96.png` / `p114.png`（行 0=`日本共産党京都西地区委員会`、行 1〜11=`〃`）。
  2. **Part 1 — 残余 `form_05` 局所再 OCR & パーサ強化**:
     - `pipeline/forms/details.py`: Pattern A 欠落年号 `令 M.DD` 継承、Pattern C 2 セル分割日付（`| '7' | '5 14' |`、空白区切り `0 0 0` 対応）追加。
     - `scripts/recover_form05_underextracted.py`: 隙間頁上限修正（`f67_after`）、`--max-coverage` 追加、`_solve_page_total_spurious_ones()`（1〜2 行 `'1'` 除去による `page_total <= 0.5%` 厳密照合）、`pt_exact_match` 置換許可。
     - 5 ワーカー（`npu:1,gpu:1,cpu:3`）局所再 OCR 実行（`168.0s`・エラー `0`・膨張 `0`）: `96` 報告書 / `235` 頁（`gap_pages=9`）→ `32` 報告書更新・**`+¥895,604,009`**（`uid=7081` `¥99.6M → ¥692.7M (86.0%)`、`uid=2460` `¥14.3M → ¥66.0M`、`uid=10721` `¥12.2M → ¥57.9M`、`uid=7362` `¥160.9M → ¥205.6M`、`uid=6637` / `13906` / `7072` / `8566` / `551` / `1713` / `1042` / `6516` `100.0%`）。Pre-Stage-4 監査で外れ値 2 行 NULL 化（`id=64640` `uid=7081` `110,827,064`、`id=65027` `uid=10725` `10,176,201`）。
     - `form_05_grant_income`（`row_kind='detail'`）: **`30,364` 行 / `6,161` 報告書 / `¥34,473,862,296`**（`>=¥10M かつ <50%`: **`28` 報告書 / 欠落 `¥900,528,208`**、`>=¥10M かつ <70%`: `50` 報告書 / `¥1,514,376,244`、`gap >= ¥10M`: `49` 報告書 / `¥2,029,078,301`）。
  3. **Part 2 — 団体間突合 3 パス系統的修復（`scripts/repair_drop175_inter_org.py`, `2.73s`）**:
     - `pipeline/base_db/inserters.py`: `repair_comma_extra_zero_amount_from_raw_text()` を二重余剰ゼロ（`10,0000,0000`）およびドット区切り末尾 `.0000`（`10.000.0000`）へ拡張。`repair_unit_100_prefix_amount_from_raw_text()`（`| 100 |` 単位枠混入除去）を新設し `_recover_legacy_detail_fields_from_raw` へ接続。
     - **Pass 1（同一頁 ditto 名称整合）**: **`1,938` 行**（`form_05: 286`, `form_15: 1,264`, `form_16: 388`；`uid=196` `270` 行・`uid=488` `42` 行・`uid=3199` `32` 行等）。
     - **Pass 2（二重余剰ゼロ/`.0000`/`| 100 |` 金額修復）**: **`32` 行 / `-¥1,743,880,000`**。
     - **Pass 3（PNG 目視確定 5 件修復）**: **`5` 行 / `-¥636,607,154`**。
  4. **Stage 4 SSoT・団体間突合改善（Drop 174 → Drop 175、`352.15s`、`0円完全一致 18,505 / 21,283 (86.9%)` 完全維持）**:
     - **`matched`**: `6,216` → **`6,232`（`+16` / Drop 169 `3,570` 比 `+74.6%`）**
     - **`amount_mismatch`**: `3,754` (`¥12.98B`) → **`3,751` ペア / `¥11,915,396,545`（`-¥1.06B` / `-8.2%`）**
     - **`sender_only`**: `16,340` (`¥11.22B`) → **`16,334` ペア / `¥10,164,684,880`**（`counterparty_report_missing 4,686 / ¥5.46B`・`both_parsed_omission_or_ocr_suspect 4,085 / ¥4.53B`・`below_50k 7,563 / ¥177.0M`）
     - **`receiver_only`**: `7,682` (`¥6.88B`) → **`7,701` ペア / `¥6,750,023,011`**（`both_parsed_omission_or_ocr_suspect 2,368 / ¥3.43B`・`counterparty_report_missing 2,869 / ¥3.28B`・`below_50k 2,464 / ¥40.5M`）
     - **非一致合計 `ABS(diff_amount)`**: `¥31.07B` → **`¥28,830,104,436`（`-¥2.24B` / `-7.2%`・`¥30B` 割れ・Drop 169 比 `-80.6%`）**（`actionable` `>5万円`: `17,759` ペア / `¥28,612,672,544`）
     - **属性別 `matched`**: **P1 `政党` `498 → 500`（`500` 到達・`2.86倍`）**・**P3 `2,585 → 2,589`**・**P4 `5,160 → 5,174`**・**P6 `1,020 → 1,022`**・**P8 `2,415 → 2,419`**
     - **主要ペア改善**: `共産京都→与謝` **`¥0`（`¥6,293,920` 完全一致）**・`共産→東京` `¥631.1M → ¥206.6M`・`参政大阪→大阪第14` `¥196.1M → ¥65,679`・`共産千葉→西部` `¥153.0M → ¥2.02M`・`共産→兵庫` `¥152.8M → ¥5.00M`・`参政大阪→大阪第5` `¥127.0M → ¥1.52M`・`共産京都→乙訓` `¥123.0M → ¥13.50M`・`共産湖南→滋賀` `¥107.6M → ¥7.57M`・`自民奈良2区→王寺町` `¥100.2M → ¥199,000`・`自民→熊本` `¥90.7M → ¥742,280`・`自民札幌中央区1→ちば真裕連合後援会` `¥87.2M → ¥248,500`。
  5. **検証結果**: `testing/dp/test_base_db.py`（新規 2 テスト追加・`28/28 OK`）、`test_core_ssot.py`（`25/25 OK`）、`test_cr_ba_05_l0_preprocessing.py`（`13/13 OK`）、`testing/run_test_suite.py --skip-live-abr` **Gate 1〜4 全合格（`py_compile` 181 件・`21.29s`）**、FundMesh Python **`64/64 OK`**・Vitest **`50/50 OK`**・`tsc -b && vite build` 成功（`2.67s`）、`sync_local_fast.py` **`37.39s`**（`direct-sqlite` `6,927` 件 `0.40s`、`orgs=17,665`, `nodes=256,143`, `edges=340,545`, `inc=¥189.34B`, `exp=¥182.45B`）、Port `8012` `/data/data_quality_R7.json` HTTP `200` 確認済。
  6. **残課題（次 Drop 候補）**: `共産→大阪`（`¥269.9M`）・`共産→東京`（`¥206.6M`）・`自民鹿児島参51→秀山会`（`¥91.4M`・相手先未データ化）・`自民→現地プロジェクト実施部`（`¥80.0M`）・`共産→静岡`（`¥74.8M`）・`展政会→自民神奈川9区`（`¥74.0M`）・`共産→埼玉`（`¥72.2M`）・`立憲→東京`（`¥70.9M`）・`全国商工→自民熊本参1`（`¥70.5M`）・`共産大阪→共産`（`¥67.8M`）。

### 【Drop 174】`[DP]`/`[FM]` 受取側 `form_05` 欠落上位 `208` 報告書（`¥6.46B`）の 100% ローカル（`\$0`）系統的修復（2026-12-26）
- **主な変更対象**: `pipeline/extractor.py`, `pipeline/forms/classifier.py`, `pipeline/forms/details.py`, `scripts/recover_form05_underextracted.py`, `testing/dp/test_cr_ba_05_l0_preprocessing.py`, `testing/dp/test_base_db.py`, `seijishikin_summary.js`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **主な内容・定量結果**:
  1. **L0 画像処理・L2 パーサ体系改善**:
     - `_deskew_small_angle()`: 水平プロジェクション法（粗 `0.2°`＋細 `0.05°` スイープ）による微小傾き補正（例: `3199 p.9` `-0.70°` → `19×5` グリッド復元）。
     - `detect_table_cells(..., subdivide_tall_bands=True)`: ヘッダー高とデータ行高の差異に対応した valley-scored 整数 `k` 分割（`7081 p.4` / `3199 p.9` の `476px` 5 行結合ブロックを `19×5` 行に正確分割）。
     - `compact_wide_digit_cell()`: 幅広点線桁枠（`>=400px`）の孤立数字連結成分を閾値 `175`・淡灰除去（`>=185→255`）で抽出・詰合配置し `single_digit` プロファイルで認識（`7081 p.4` 代表スモーク **`¥10,736,417 == ¥10,736,417` 100.000% 完全一致**、2 行ヘッダー `r_idx==2` 対応 `wide_f5_amount_cols`）。
     - `parse_form_detail_grid` / `_match_form_by_title`: `係わる`/`に係る` 両対応、`この頁の小言` 小計認識、空白区切り/3 セル分割和暦日付（Pattern A/B）、`form_05` の `'11'`/`'//'` ditto 継承（行番号列誤判定防止含む）。
  2. **`scripts/recover_form05_underextracted.py` 実行（バックアップ `20261226_062613` 取得後・`form_02`/`form_13` 非変更）**:
     - **Phase 4A（OCR ゼロ・`batch.db` 差分同期）**: `79` 報告書 / `618` 行 / `+¥1,396,901,746`（上限 `102%`・単一行 `101%` ガード、`inflated=0`）。
     - **Phase 4B（OpenVINO 5 ワーカー `npu:1,gpu:1,cpu:3` 局所再 OCR）**: `147` 報告書 / `340` 頁（`gap_pages=5` 含む）を **`238.8s`**（エラー `0`）で処理 → `118` 報告書更新 / `+¥3,046,642,191`（代表例: `6739` 共産新潟・`6062` 広島・`8111` 熊本・`11313` 鹿児島・`11557` 幸福実現党・`11408` 自民鹿児島・`9698`・`227`・`9701`・`9716`・`4409`・`9681` 等が **`100.0%` 完全回収**）。
     - **Pre-Stage-4 監査＆外科的クリーンアップ**: `>=¥5M` 全 `229` 行および `令 M.DD` 混入行を全量監査し、日付混入・Phase 4A ノイズ行 **7 件**（`uid=7081`: `471,380,331→471,380`、`163,520,331→163,520` 修正＋3 件 NULL 化、`uid=10721`: 2 件 NULL 化）を是正。純回収額 **`+¥3.69B`**。
  3. **Stage 4 SSoT・団体間突合改善（Drop 173 → Drop 174、`0円完全一致 18,505 / 21,283 (86.9%)` 完全維持）**:
     - `form_05` 欠落上位（`>=¥10M` かつ `<50%`）: **`208 → 56` 報告書（`-73.1%`）**、欠落額 **`¥6,464,656,382 → ¥2,183,394,024 (-¥4.28B / -66.2%)`**（`form_05 detail`: `30,138` 行 / `6,161` 報告書 / `¥33.89B`）。
     - **`core_inter_org_reconciliation`**: **`matched 6,162 → 6,216 (+54)`**（Drop 169 `3,570` 比 **`+74.1%`**）、**`amount_mismatch diff ¥13.24B → ¥12.98B (-¥260M)`**、**全非一致合計 `¥31.91B → ¥31.07B (-¥840M)`**、**P1 `matched 472 → 498 (+26)`**（`2.85倍`）・要解消 `1,668 → 1,647 (-21)`。
  4. **検証結果**: `testing/dp/test_cr_ba_05_l0_preprocessing.py` & `test_base_db.py` 新規 6 テスト追加（`39/39 OK`）、`testing/run_test_suite.py --skip-live-abr` **全 Gate 1〜4 合格**（`py_compile` 180 件・`51.01s`）、`sync_local_fast.py` **`294.37s`**（`direct-sqlite` `34.19s`、`orgs=17,665`, `nodes=255,958`, `edges=340,324`, `inc=¥189.39B`, `exp=¥183.08B`）、Port `8012` `/data/data_quality_R7.json` HTTP `200` 確認済。
  5. **残課題（次 Drop 候補）**: `form_05` 残 `56` 報告書（`¥2.18B`・主に `7081` 共産東京の `1M` 罫線ティック／`3199` 共産大阪の `page_total` 超過スキップ頁）、および `共産→東京/大阪`・`参政大阪` 別紙等。

### 【Drop 173】`[DP]`/`[FM]` Phase A Pass 4 `form_16` 金額破損重複除去・貸付/返済突合除外・短 `g2`/`1d 1` 垂直罫線（`-¥8.96B`）・`form_07` 単桁枠復元・`9618 p.113` 抹消頁除外（2026-12-26）
- **主な変更対象**: `pipeline/core_etl.py`, `pipeline/base_db/inserters.py`, `pipeline/base_db/metadata.py`, `testing/dp/test_core_ssot.py`, `seijishikin_summary.js`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **バックアップ & 原本 PNG 目視確認（`\$0`）**:
     - `D:\local_data\Giin\backups\20261226_055953\base.db`（`1,094,811,648 B`、`quick_check=ok`）。
     - `石丸伸二後援会` `p.113`/`p.114` を描画・目視確認: `p.113` が全面 X 抹消＋訂正印の無効頁であり `p.114`（`東京新時代の会 ¥4,224,299`・`再生の道 ¥50,000,000`）へ置換されていることを確定 → `p.113` 全行（`id=371513, 371514, 371515`）を `page_subtotal` へ除外。
  2. **恒久修正 & L2 決定的修復（50 報告書分割コミット）**:
     - **Phase A Pass 4 `form_16` 金額破損重複掃討（`core_etl.py`）**: `deduplicate_form16_and_grant_duplicates()` にて、`>=3` 件の重複がある報告書で未消費 `form_15` スロット `(ruid, tgt_ueid, norm_dt)` が残る `form_16` 金額破損コピー **`945` 行**を追加除去（`form16_overlap_deleted = 15,246`、`form_16` 単独明細は 100% 保護）。
     - **団体間貸付/返済の突合除外（`core_etl.py`）**: `build_inter_org_reconciliation()` の `sender_agg` で `貸付|借入金返済|借入返済|借入金返還` を除外（`core_expense_lines`/グラフエッジは維持）。
     - **短 `g2` & `1d 1`/`1 d1` 垂直罫線＋中段カンマ余剰 `0`（`inserters.py`）**: `1 1 1` 短 `g2`・`1{4+}` 短 `g2`・`12 1`/`1 21` で **`619` 行 / `-¥8,962,941,463`**（`f15=395`, `f16=1`, `f14=223`）、中段カンマ余剰 `0`（`6,0000, 000` 等）で **`5` 行 / `-¥90,000,000`**（`f15=4`, `f16=1`）。
     - **`form_07` 単桁枠 `NULL` 厳密復元**: 4〜9 セル全単桁条件で **`157` 行 / `+¥86,076,080`**（`id=933862 石丸伸二後援会 → 再生の道 ¥50,000,000` 含む）を復元（監査で検知した `join_split_amount_cells` フォールバック混入分はバックアップから即時ロールバックの上、厳密単桁枠規則のみ適用）。
     - **フッター/別紙再分類（`metadata.py`）**: `からの年間5万円を超える寄附`・`万円以上の(国会議員関係`・`^(?:別紙明細|別紙明細書)$` を `_SUBTOTAL_FOOTER_DETAIL_RE` へ追加し、`form_16` `40301/39524/43313`・`9618 p.113`・計 **`106` 行**（`f15=4, f07=101, f05=1`）を再分類。
  3. **改善結果（Drop 172 同一 SQL 基準 → Drop 173 最終 Stage 4 `302.45s`）**:
     - **`石丸伸二後援会(9618) → 再生の道(13443)`**: `¥182.2M sender_only` → **`¥50,000,000 == ¥50,000,000 matched`**。
     - **`matched`**: **`6,111` (`¥12.03B`) → `6,162` (`¥12.50B`)（`+51` ペア / `+¥478.4M`）**（Drop 169 `3,570` 比 **`+72.6%`**）
     - **`amount_mismatch`**: **`3,721` (`¥14.68B`) → `3,673` (`¥13.24B`)（`-48` ペア・乖離 `-¥1.44B` / `-9.8%`）**（Drop 169 `¥104.04B` 比 **`-87.3%`**）
     - **`sender_only`**: `16,489` (`¥13.50B`) → `16,476` (`¥12.44B`)（`-13` / **`-7.9%`**）／**`receiver_only`**: `7,636` (`¥6.45B`) → `7,636` (`¥6.45B`)
     - **総 `actionable`（`>5万円`）**: **`17,848` (`¥34.41B`) → `17,733` (`¥31.91B`)（`-115` ペア / `-¥2.50B` / `-7.3%`）**（Drop 169 `¥148.62B` 比 **`-78.5%`**）
     - **属性別 `matched`**: **P1 `政党` `439 → 472`（`+33`・Drop 169 比 `2.70倍`）**・**P3 `2,514 → 2,542`（`+28`）**・**P4 `5,064 → 5,107`（`+43`）**・**P6 `1,016 → 1,020`**・**P7 `761 → 763`**・**P8 `2,408 → 2,416`**
     - **収支一致率 & 全体支出**: **`0円完全一致 18,505 / 21,283 (86.9%)`** 維持（退行ゼロ）、`core_expense_lines SUM(amount)` `¥127.20B → ¥117.70B`（`-¥9.49B`）、FundMesh 全体支出エッジ `¥188.11B → ¥183.08B`（`-¥5.03B`）。
     - Top 12 から `立憲→新潟`・`共産→新潟`・`共産→鹿児島`・`立憲→参比18`・`参政→山梨`・`参政→香川`・`立憲→愛知12`・`維新→広島維新`・`立憲→大阪16`・`共産→静岡`・`参政→愛媛` が退出。
  4. **検証結果**: `testing/dp/test_core_ssot.py` **`25/25 OK`**（Drop 173 回帰テスト追加）、`sync_local_fast.py` **`64.75s`**（`direct-sqlite` `25,051` 件 **`4.30s`**、`orgs=17,665`, `nodes=255,971`, `edges=340,152`）、Port `8012` `/data/data_quality_R7.json` HTTP `200` 確認済。

### 【Drop 172】`[DP]`/`[FM]` カンマ末尾余剰 `0`（`-¥6.90B`）・令和 7 混入・5 群/`1 d 1` 垂直罫線（`-¥9.08B`）・`form_05` 日付/漏出金額復元・維新 `NULL` 復元（2026-12-26）
- **主な変更対象**: `pipeline/base_db/inserters.py`, `pipeline/org_matching.py`, `testing/dp/test_core_ssot.py`, `seijishikin_summary.js`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **バックアップ & 原本 PNG 目視確認（`\$0`）**:
     - `D:\local_data\Giin\backups\20261226_053955\base.db`（`1,094,811,648 B`、`quick_check=ok`）。
     - `pypdfium2` で 3 頁を描画・目視確認: `form_15 id=359091`（共産 p.92 行 416 `日本共産党福岡県委員会`）= **`6,450,981` 円**、`id=378679`（立憲 p.10 行 716 `神奈川県総支部連合会`）= **`5,000,000` 円**（双方で `1 d 1 → d百万` 規則を確認）、`id=379300`（立憲 p.49 行 1298 `長野県参議院選挙区第1総支部`）= **`2,500,000` 円**。
  2. **5 大恒久修正 & L2 決定的修復（50 報告書分割コミット）**:
     - **カンマ末尾余剰 `0` 10 倍修復（`repair_comma_extra_zero_amount_from_raw_text`）**: `14,037,0000 → 14,037,000`、`50,0000 → 50,000` 等 **`705` 行 / `-¥6,897,888,000`**（`f15=96`, `f16=231`, `f14=2`, `f05=73`, `f07=303`）。
     - **令和 7 年号混入修復（`repair_leaked_reiwa_year_amount_from_raw_text`）**: 分割枠 `| 07 | 04 18 |`（`250,000,007 → 2,500,000`＋`R7/4/18`）およびインライン `150,000 R7`（`1,750,007 | R7/8/31` 保護）→ **`159` 行 / `-¥442,597,857`**（`f05=2`, `f07=54`, `f15=103`）。
     - **拡張 5 群 & `1 d 1` 垂直罫線修復（`repair_vertical_rule_amount_from_raw_text`）**: Case B を Case A より優先化し 4/5 群（`1 1 1 | 1 1 | 4 7 | 0 0 0 → 47,000` 等 `11` 行も単体テスト検出後に完全修正）と `1 d 1`（PNG 確認済）を実装 → **`25` 行 / `-¥9,081,100,000`**（`f15=21`, `f14=4`）。
     - **目視/確定個別修復**: `f15 id=378093`（`190,093,000 → 93,000`）、`f15 id=379300`（`215,010,000 → 2,500,000`）、`f16 id=43624`（`¥581,117,773` → `page_subtotal`）、維新→国会議員団 `NULL` 復元 `f15 id=362577`（`140,000,000`）・`f16 id=42832`（`100,000,000`）。
     - **`form_05` 日付/漏出金額復元 & `国会議員団` OCR 補正**: `_recover_legacy_detail_fields_from_raw(5, ...)` 追加により **`6,197` 行更新**（`dates_recovered = 6,169`, `leaked_amts_fixed = 50`, `leaked_amts_nulled = 94`）。`org_matching.py` `_OCR_SHIBU_TAIL_GARBAGE_RE` に `国会議員団` ノイズ除去を追加。
  3. **改善結果（Drop 171 同一 SQL 基準 → Drop 172 最終 Stage 4 `310.12s`）**:
     - **`matched`**: **`5,930` (`¥11.32B`) → `6,111` (`¥12.03B`)（`+181` ペア / `+¥707.0M`）**（Drop 169 `3,570` 比 **`+71.2%`**）
     - **`amount_mismatch`**: **`3,818` (`¥21.29B`) → `3,721` (`¥14.68B`)（`-97` ペア・乖離 `-¥6.61B` / `-31.0%`）**（Drop 169 `¥104.04B` 比 **`-85.9%`**）
     - **`sender_only`**: `16,562` (`¥15.39B`) → `16,489` (`¥13.50B`)（`-73` / **`-12.3%`**）／**`receiver_only`**: `7,783` (`¥6.67B`) → `7,636` (`¥6.45B`)（`-147`）
     - **総 `actionable`（`>5万円`）**: **`18,084` (`¥43.13B`) → `17,848` (`¥34.41B`)（`-236` ペア / `-¥8.72B` / `-20.2%`）**（Drop 169 `¥148.62B` 比 **`-76.9%`**）
     - **属性別 `matched`**: **P1 `政党` `392 → 439`（`+47`・要解消 `-50`）**・**P3 `2,422 → 2,514`（`+92`）**・**P4 `4,899 → 5,064`（`+165`）**・**P6 `1,009 → 1,016`**・**P7 `753 → 761`**・**P8 `2,387 → 2,408`**
     - **収支一致率 & 全体支出**: **`0円完全一致 18,505 / 21,283 (86.9%)`** 維持（退行ゼロ）、`core_expense_lines SUM(amount)` `¥134.56B → ¥127.20B`（`-¥7.36B`）、FundMesh 全体支出エッジ `¥193.66B → ¥188.11B`（`-¥5.55B`）。
     - Top 12 から `国民→香川 (¥295.7M)`・`立憲→栃木2 (¥240.0M)`・`維新→国会議員団 (¥230.0M)`・`立憲→長野参1 (¥215.0M)`・`立憲→神奈川 (¥197.4M)` がすべて解消・退出。
  4. **検証結果**: `testing/dp/test_core_ssot.py` **`24/24 OK`**（Drop 172 回帰テスト追加）、`testing/run_test_suite.py --skip-live-abr` **Gate 1〜4 全合格（`33.79s`・179 ファイル）**、FundMesh Python **`64/64 OK`**・Vitest **`50/50 OK`**・`tsc -b && vite build` 成功、`sync_local_fast.py` **`42.30s`**（`direct-sqlite` `9,886` 件 **`0.49s`**、`orgs=17,666`, `nodes=255,849`, `edges=340,046`）、Port `8012` `/data/data_quality_R7.json` HTTP `200` 確認済。

### 【Drop 171】`[DP]`/`[FM]` `_EntityIndex` 構造衝突遮断・3 群/単位付き垂直罫線修復（`-¥41.04B`）・強化版 `その16` 重複除去・`name_raw` 県矛盾＆ヘッダ漏れ修復（2026-12-26）
- **主な変更対象**: `pipeline/core_etl.py`, `pipeline/base_db/inserters.py`, `pipeline/base_db/metadata.py`, `pipeline/org_matching.py`, `testing/dp/test_core_ssot.py`, `seijishikin_summary.js`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **バックアップ & 原本 PNG 目視確認（`\$0`）**:
     - `D:\local_data\Giin\backups\20261226_050523\base.db`（`1,094,811,648 B`、`quick_check=ok`）。
     - `pypdfium2` で 4 頁を描画・目視確認: `form_15 id=551406`（参政党 p.73 行 16 `参政党京都府支部連合会`）= **`500,000` 円**（`145,010,000 → 500,000`）。`1 11 | 0 0 0 | 0 0 0` 標本 3 件（`form_15 id=362946`, `378104`, `form_16 id=45528`）は**全件 `1,000,000` 円**を確認し、3 群ゼロ末尾自動修復規則を有効化。
  2. **5 大恒久修正 & L2 決定的修復（50 報告書分割コミット）**:
     - **`_EntityIndex` 構造衝突遮断（`core_etl.py`）**: `is_compatible_existing_entity()` に都道府県・選挙区番号（`第N`/非番号接尾辞）・院（`衆`/`参`）・政党衝突ガードを追加 → Stage 4 で **`stale_entity_id_collisions_rejected = 30,019` 件**を遮断。
     - **拡張垂直罫線修復（`inserters.py`）**: 単位見出し/句読点セル前処理・3 群 9 桁 `1 1 1`（`000|000 → 1,000,000`）・空白区切り `1 1d`（`d ∈ 2..9`、空白なし `115` は保護）を追加 → **`form_15` `286` 行（`-¥34,690,111,519`）・`form_16` `7` 行（`-¥770,000,000`）・`form_14` `49` 行（`-¥5,439,000,000`）**＋PNG 目視 `id=551406`（`-¥144,510,000`）＝ **計 `-¥41,043,621,519`（`-410.4億円`）**。
     - **強化版 `その16` 重複除去（`core_etl.py`）**: 日付正規化（`normalize_and_validate_date`）、Phase A Pass 3 断片名（`区支部`）重複除去、1〜2 行誤分類 `その16` 頁（`上納金/交付金 → NULL/寄附金` 切替）、100% NULL 目的頁の日付緩和一致、確定誤分類頁上の金額破損コピー掃討 → **`form16_overlap_deleted = 14,075`（`+567`）・`form15_misclassified_f16_deleted = 1,877`（`+349`、`misclassified_pages = 222`）**。
     - **`name_raw` vs `raw_text` 都道府県矛盾修復 & ヘッダ漏れ除外（`base.db`, `metadata.py`, `core_etl.py`）**: `form_15` **`38` 行**・`form_05` **`34` 行**（計 **`72` 行**）を `raw_text` の正式相手先へ修復しエンティティ列を再解決化。`の14/15/16`・`その14/15/16`（日付空欄）を `page_subtotal` へ再分類（`form_15` **`17` 行**＋`form_16` **`12` 行**、うち `9539-16-43221` `¥105,100,178` 含む）。
     - **OCR 補正拡張（`org_matching.py`）**: `_OCR_SHIBU_RENGO_KO_RE` を `支部連(?:合)?[公令合金]$` へ拡張（国民民主党都道府県総支部連合会 `sender_only` 群を一括解消）、ゼロ幅文字除去、確認済末尾ノイズ除去（`口上砿...`/`製造館町...`/`以上線式...`/`{`、`大分県目田市` 保護維持）。
  3. **改善結果（Drop 170 同一 SQL 基準 → Drop 171 最終 Stage 4 `344.74s`）**:
     - **`matched`**: **`5,858` (`¥10.89B`) → `5,930` (`¥11.32B`)（`+72` ペア / `+¥426.2M`）**
     - **`amount_mismatch`**: **`3,881` (`¥35.70B`) → `3,818` (`¥21.29B`)（`-63` ペア・乖離金額 `-¥14.41B` / `-40.4%`）**
     - **`sender_only`**: `16,590` (`¥19.02B`) → `16,562` (`¥15.39B`)（`-28` ペア / **`-19.1%`**）／**`receiver_only`**: `7,798` (`¥6.69B`) → `7,783` (`¥6.67B`)（`-15` ペア）
     - **総 `actionable`（`>5万円`）**: **`18,193` (`¥61.19B`) → `18,084` (`¥43.13B`)（`-109` ペア / `-¥18.06B` / `-29.5%`）**（Drop 169 基準 `¥148.62B` から累計 **`-71.0%`**）
     - **属性別 `matched`**: **P1 `政党` `365 → 392`（要解消 `1,804 → 1,751`・自民/立憲/国民の既存一致喪失 `0` 件）**・**P3 `2,394 → 2,422`**・**P4 `4,833 → 4,899`**・**P6 `1,005 → 1,009`**・**P7 `749 → 753`**・**P8 `2,359 → 2,387`**
     - **収支一致率 & 全体支出**: **`0円完全一致 18,505 / 21,283 (86.9%)`** 維持（退行ゼロ）、`core_expense_lines SUM(amount)` `¥165.34B → ¥134.56B`（`-¥30.78B`）、FundMesh 全体支出エッジ `¥218.71B → ¥193.66B`（`-¥25.05B`）。
  4. **検証結果**: `testing/dp/test_core_ssot.py` **`23/23 OK`**（Drop 171 回帰テスト追加）、`testing/run_test_suite.py --skip-live-abr` **Gate 1〜4 全合格（`33.86s`・179 ファイル）**、FundMesh Python **`64/64 OK`**・Vitest **`50/50 OK`**・`tsc -b && vite build` 成功、`sync_local_fast.py` **`479.98s`**（`orgs=17,666`, `nodes=255,937`, `edges=340,085`, `direct-sqlite` `16,818` 件 `170.21s`）、Port `8012` `/data/data_quality_R7.json` HTTP `200` 確認済。

### 【Drop 170】`[DP]`/`[FM]` 団体間突合アンマッチ抜本解消（5 大構造修正：`matched +64.1%`・総乖離 `-58.8%`）（2026-12-25）
- **主な変更対象**: `pipeline/core_etl.py`, `pipeline/base_db/inserters.py`, `pipeline/base_db/metadata.py`, `pipeline/org_matching.py`, `testing/dp/test_core_ssot.py`, `seijishikin_summary.js`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **バックアップ**: `D:\local_data\Giin\backups\20261225_220347\base.db`（`1,094,139,904 B`、`quick_check=ok`）。
  2. **5 大構造修正**:
     - **Fix 1（`form_16` 二重計上＆誤分類 `その16` 頁除去 / `core_etl.py`）**: `deduplicate_form16_and_grant_duplicates()` を実装し、`form_16` vs `form_15` の 1 対 1 多重集合重複 **`13,508` 行**、および `form_15` 内に誤分類された `その16` **`159` 頁 / `1,528` 行** を安全除去（法人/広告リピート・`form_16` 単独明細は 100% 保護）。
     - **Fix 2（垂直罫線 `111` 10 億超誤読修復 / `inserters.py`）**: `repair_vertical_rule_amount_from_raw_text()` により `form_15` **`96` 行 / `-¥96,313,077,541`** を修復し、非 `111` 外れ値 8 頁（`u9659 p.67`, `u9404 p.42`, `u4719 p.47`, `u11422 p.12`, `u15858 p.5`, `u8725 p.12`, `u21131 p.5`, `u21178 p.7`）を原本 PDF PNG 目視確定値へ是正（計 `-¥9.4 億+` 削減）。
     - **Fix 3（和暦/罫線日付アンカー＆`form_16` 復元 / `inserters.py`）**: `令 7. M.D`・`71 M D`・曖昧 `7 111 D` アンカー対応＋`form_16` 配線により `form_14` `46` 行・`form_15` `2,166` 行・`form_16` **`13,733` 行** を復元（Fix 3 で罫線数字連結により高額化した `form_16 >=1,000万円` `529` 行および `form_15` `5` 行は `NULL` へ外科的ロールバック＋`inserters.py` に再発防止ガード追加、復元済の名称・日付は保持）。
     - **Fix 4（小計/注記フッター除外 / `metadata.py`）**: `_SUBTOTAL_FOOTER_DETAIL_RE` を `_classify_row_kind()` へ追加し、`base.db` **`960` 行（`¥556,511,189`）** を `'detail' → 'page_subtotal'` へ再分類（`f05=48`, `f07=159`, `f14=80`, `f15=511`, `f16=162`）。
     - **Fix 5（OCR 補正＆個人誤タグ遮断 / `org_matching.py`, `core_etl.py`）**: `自由元主党`・`比例又→比例区`・`文部$→支部`・`支望$→支部`・`支部連合?公$→支部連合会`・`^小明堂$→公明党`（`大分県目田市` 保護維持）を追加し、`build_inter_org_reconciliation()` に未提出・カタログ外の bare 個人名遮断ガードを追加。
  3. **改善結果（Drop 168 基準 → Drop 170 最終 Stage 4 `343.69s`）**:
     - **`matched`**: **`3,570` (`¥7.58B`) → `5,858` (`¥10.89B`)（`+2,288` ペア / `+64.1%` / `+¥3.31B`）**
     - **`amount_mismatch`**: **`5,830` (`¥104.04B`) → `3,881` (`¥35.70B`)（`-1,949` ペア / `-33.4%`・乖離金額 `-65.7%`）**
     - **`sender_only` (omission)**: `¥21.39B → ¥9.23B`（**`-56.8%`**）／**`receiver_only` (omission)**: `¥4.77B → ¥3.26B`（**`-31.6%`**）
     - **総 `diff_amount`（要解消 3 区分）**: **`¥148.62B → ¥61.19B`（`-¥87.44B` / `-58.8%`）**
     - **属性別 `matched`**: **P1 `政党` `175 → 365`（`2.09 倍`）**・**P3 `国会議員関係` `1,616 → 2,394`（`+778`・要解消 `-898`）**・**P4 `政党の支部` `2,650 → 4,833`（`+2,183`・要解消 `-2,487`）**・**P6 `992 → 1,005`**・**P7 `731 → 749`**・**P8 `2,024 → 2,359`（`+335`）**
     - **収支一致率**: `0円完全一致` **`18,505 / 21,283 (86.9%)`** 維持（退行ゼロ）。FundMesh 全体支出エッジ総額も `¥310.52B → ¥218.71B`（**`-¥91.81B`**）へ正常化。
  4. **検証結果**: `testing/dp/test_core_ssot.py` **`22/22 OK`**（Drop 170 統合テスト追加）、`testing/run_test_suite.py --skip-live-abr` **Gate 1〜4 全合格（`59.80s`）**、FundMesh Python **`64/64 OK`**・Vitest **`50/50 OK`**・`tsc -b && vite build` 成功、`sync_local_fast.py` 最終 **`37.68s`**（`direct-sqlite` `4,714` 件 `0.34s`）、Port `8012` `/data/data_quality_R7.json` HTTP `200` 確認済。

### 【Drop 169】`[FM]`/`[DP]` ローカル FundMesh 同期高速化 第2弾（対策 A+B+C：`1,034.82s → 34.99s`・29.6 倍高速化）（2026-12-25）
- **主な変更対象**: `fundmesh/scripts/d1_ledger.py`, `fundmesh/scripts/export_from_giin.py`, `fundmesh/scripts/seed_d1.py`, `fundmesh/scripts/test_sync_local_fast.py`, `requirements.txt`, `THIRD_PARTY_LICENSES.md`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **対策 A（`--reuse-layout` 閾値バグ修正＋全ノード座標キャッシュ）**: `apply_radial_layout()` が合成ノード（`other_income`/`other_expense` `11.0%`）を分母に含めて `89.0% < 90.0%` で無音無効化していた不具合を修正し、分母を `entity_search` 対象ノード限定へ是正（`90%` 未達時は `[WARN][REUSE-LAYOUT]` 出力）。あわせて `d1_ledger.py` に `ledger_layout` テーブル（`d1_ledger_local.sqlite` 内包・`*.sqlite*` Git 除外）を追加し、`#other_in`/`#other_out` 含む全 `254,186` ノード座標を永続キャッシュ化。
  2. **対策 B（`orjson` 導入＋ゼロ JSON 高速 `v2` ハッシュ台帳・`v1` 後方互換）**: `.venv` に `orjson`（`3.13.0`, `Apache-2.0 OR MIT`）を導入し、`requirements.txt`・`THIRD_PARTY_LICENSES.md` へオプション記載（CI 環境の標準ライブラリ互換のため `try/except ImportError` 維持）。`d1_ledger.py` の既定ハッシュを長さプレフィックス UTF-8 `sha256`（`LEDGER_HASH_VERSION = '2'`・標準ライブラリのみ・二重 `json.dumps` 廃止）へ刷新し、旧 `v1` 台帳（リモート用 `d1_ledger.sqlite`）は `ledger_meta.hash_version` 検知で完全互換維持。ローカル用は `ensure_local_ledger_v2_from_sqlite()` で Miniflare SQLite から **`3.98s`** で `v2` へ自動アップグレード（誤差分 `0` 件）。
  3. **対策 C（906 MB `WITHOUT ROWID` SQLite キャッシュ・PK整列・ゼロ差分スキップ）**: `seed_d1.py`（`apply_direct_local_sqlite` / `_run_fast_local_diff_sqlite` / `_run_fast_local_sqlite`）で `timeout=30.0`・`PRAGMA cache_size=-1048576`（1 GiB）・`PRAGMA wal_autocheckpoint=0`（終了時 `1000` 復帰＋安全チェックポイント）、全 `executemany()` 入力の `WITHOUT ROWID` PK 順ソート、差分 0 件時の書込／チェックポイント完全スキップ、およびフル再構築時の `entity_search`/`node_bundles` `DROP`+再作成（`ocr_feedback` 非破壊保持・単一トランザクション `conn.execute()`）を実装。
  4. **実測ベンチマーク（ローカル `data/political_funds_public.db` + 906 MB Miniflare SQLite・Port `8012` 稼働中）**:
     - Drop 167 基準: `928.58s` ／ Drop 168 基準: **`1,034.82s`**
     - **Run 1**（初回 `v1 → v2` 台帳自動アップグレード `3.98s`＋`ledger_layout` 初回保存込）: **`72.86s`**（**14.2 倍高速化**・ゼロ差分）
     - **Run 2**（定常状態 `cached_coords=254,186`・`v2` 台帳・`orjson`）: **`34.99s`**（`export=34.95s`, `seed_d1=0.00s`, `dist=0.04s`・**29.6 倍高速化** / `applied=0` / `skipped=165/167`）
  5. **検証結果**: FundMesh Python **`64/64 OK`（`0.997s`・`orjson=None` 互換テスト含む）**、Vitest **`50/50 OK`**、`tsc -b && vite build` 成功、`testing/run_test_suite.py --skip-live-abr` **Gate 1〜4 全合格（`45.08s`・179 ファイル構文検証）**、Port `8012` `/data/data_quality_R7.json`・`/api/search?fy=R7&q=自由民主` とも HTTP `200` 確認済。

### 【Drop 168】`[DP]`/`[FM]` `政党の支部` 未データ化ゼロ化・`資金管理団体`／`その他の政治団体（総務省）` 調整中完全ゼロ化（2026-12-25）
- **主な変更対象**: `scripts/build_r7_org_catalog.py`, `testing/dp/test_r7_org_catalog.py`, `seijishikin_overrides/R7_verified.json`, `seijishikin_summary.js`, `data/quality_priority_matrix_history.json`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **バックアップ**: `D:\local_data\Giin\backups\20261225_183715\base.db`（`1,094,139,904 B`、`quick_check=ok`）。
  2. **`政党の支部` 未データ化 `1 → 0`（`100.0%`）**: `Reports/2025/` に混在していた過年度 PDF（`公明党石巻総支部`: `uid=21313` R5・`uid=21314` R6）が `U:` 未データ化として計上される不具合を修正するため、`scripts/build_r7_org_catalog.py` へ `_load_non_r7_pdf_filenames()` を追加して非 R7 年度の PDF を除外（`testing/dp/test_r7_org_catalog.py` に単体テスト追加、`11/11 OK`）。
  3. **`資金管理団体`（P6）調整中 `3 → 0 (0.0%)`**: 原本 PDF 目視確認により `u2440`（`全日本不動産政治連盟大阪府本部`：`is_fund_mgmt_org=0`）および `u14201`（`高橋ひであき後援会`：`is_fund_mgmt_org=0, is_diet_clause_1=1, is_diet_clause_2=1`、`batch.db` `job_id=979407` も同期修正）の表紙誤読を解消し、`u2440, u12553, u14201` 全 3 冊を 6 恒等式完全一致化。
  4. **`政党の支部`（P4）調整中 `14 → 4 (0.1%)`**: 9 冊（`u9826, u8503, u2561, u128, u5881, u1802, u196, u1726, u10187`）を 6 恒等式完全一致化（`form_02_summary` / `form_13_expense_summary` / `R7_verified.json` 同期）。`u6566`（`自由民主党千種区支部`）は `令和8年10月23日` 訂正印後の原本記載値へ更新（`inc == inc_sum == ¥7,122,000`, `exp == exp_sum == ¥8,045,888`、原本 `収入総額 9,029,252` 未修正・`翌年繰越 1,118,364` はそのまま記録）。残 4 冊（`u4478, u982, u4911, u11039`）は全件原本記載不整合／添付欠落であることを確認し原本値のまま記録（`u4911` `¥48,400` 空欄、`u11039` 全 13 頁 `その6` 添付なし `¥530`）。
  5. **`その他の政治団体（総務省（全国））`（P7）調整中 `49 → 0 (0.0%)`**: 既データ化残余 49 冊すべてを原本 PDF PNG 目視確認し、**49/49 全冊 6 恒等式完全一致化**（`u9426`/`u9636` 全ゼロ実績なし原本確認、`u13540` `法人寄附 → 政治団体寄附 ¥19,958,000` 修正、`u9425` `党費 ¥68,400 → ¥1,468,400`・`pol ¥59,800 → ¥598,010`、`u13556`/`u13492`/`u13516`/`u13520`/`u9533` 等の `form_13` 桁落ち修正を含む）。
  6. **最終指標 & 検証**: 全体 `0円完全一致` **`18,443 → 18,505 / 21,283 (86.9%, +62)`**、団体ベース調整中 **`2,776 / 20,732 (13.4%)`**、**`P1/P2/P3/P6/P7 = 0.0%` 完全ゼロ化**、**`P4` 未データ化 `0`（`100.0%`）／調整中 `4 / 7,900 (0.1%)`**、`core_inter_org_reconciliation.matched = 3,570` 維持。`testing/run_test_suite.py --skip-live-abr` **Gate 1〜4 全合格（`28.49s`）**、`sync_local_fast.py` **`1,034.82s`**（`orgs=17,665`, `nodes=254,186`, `edges=338,225`）、Giin `dist/` `2.79 MiB`（最大 `2.21 MiB < 25 MiB`）確認済。

### 【Drop 167】`[DP]`/`[FM]` `政治資金団体` 残余 27 ペア徹底解消 & 新規データ化 10 冊 `form_02`/`form_13` 完全一致化（2026-12-25）
- **主な変更対象**: `pipeline/org_matching.py`, `pipeline/core_etl.py`, `pipeline/base_db/inserters.py`, `testing/dp/test_core_ssot.py`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **バックアップ**: `D:\local_data\Giin\backups\20261225_174040\base.db`（`1,093,844,992 B`、`quick_check=ok`）。
  2. **パイプライン恒久改修（3 ファイル）**:
     - `pipeline/org_matching.py`: `_KOKUMIN_SEIJI_KYOKAI_RE` を `^...$` 先頭アンカー化し 47 都道府県語幹・`岐阜支部`/`大分`/`大分 県支県`/`鹿児島県児児...`/`福岡県支部 197` 等の OCR 揺らぎを網羅（`uid=11691` 縦結合セル非マッチ保護）。
     - `pipeline/core_etl.py`: (a) `reconcile_political_org_clusters()` の `is_national_hq` へ `一般財団法人国民政治協会` を追加し地方支部相手先を `D000000023438` へ確実統合、(b) `_EntityIndex.is_compatible_existing_entity()` で `len>=4` 非部分文字列ペアに対し共通文字数にかかわらず `SequenceMatcher >= 0.55` を強制（`民/政/治` 3 文字のみ共有する無関係 `D...` 衝突遮断、`stale_entity_id_collisions_rejected=27,594`）、(c) `_append_expense()` で `exact_org_eid` を `eff_raw_eid` より優先採用し衝突 ID をクリア。
     - `pipeline/base_db/inserters.py`: `_parse_compact_reiwa_date()` に和文月日（`8月8日`, `7年6月30日`, `令和7年8月8日`）対応を追加し、`_is_valid_recovered_payee()` に表頭キーワード除外ガードを追加。差分 L2 修復で **`form_15` `591` 行・`form_14` `7` 行（計 `598` 行）復元**（`uid=13893 id=501893` `¥300,000 R7/8/8 一般財団法人国民政治協会 鹿児島県支部` 含む）。
  3. **原本 PDF 目視確定修復（計 51 頁レンダリング・`read_file` 確認）**:
     - **`uid=9410` Part 20（`file_id=9447` `form_07_donations`）**: `p.62`（`東京北未来同友会 ¥30k×5=¥150k`）、`p.63`（`日本創造研究会 +¥10k×4=¥80k`・`日本薬剤師連盟 +¥5M R7/9/3=¥10M`）、`p.74`（`長野県建設産業政治連盟 ¥100k R7/7/1`）、`p.78`（`鳥取県医師連盟 ¥60k R7/6/26`・`鳥取県歯科医師政治連盟 ¥30k R7/9/19`）、`p.80`（`島根県商工政治連盟 ¥10k×10`・`自民党島根県建設支部 +¥180k R7/12/4=¥360k`）、`p.81`（`自民党島根県歯科医師支部 +¥120k R7/12/26=¥240k`）、`p.85`（`香川県医師連盟 ¥30k×2=¥60k`）、`p.86`（`自民党愛媛県建設関係支部 ¥80k×4=¥320k`）、`p.88`（`誠友会 ¥60k×2=¥120k`）、`p.89`（`佐賀県医師連盟 ¥120k R7/11/13`・`古川康後援会 ¥15k×4=¥60k`）、`p.92`（`大分県医師連盟 ¥120k R7/4/11`・`大分県歯科医師連盟 ¥60k×2=¥120k`）。
     - **送金側 6 冊（`form_15_political_expenses`）**: `u21285 id=550566`（縦罫線混入 `¥1,100,000 → ¥100,000`）、`u21324 p.14`（`訂正削除号` 斜線 X 抹消頁 全 `4` 行削除）、`u11691 id=447014..447017`（縦結合 4 支出先分離）、`u6380 id=288955..288956`（`R7/2/12, R7/5/13`）、`u5527 id=279102`（`¥810,000 → ¥80,000`）、`u13860 id=501556`（`item_category='寄附・交付金'`、原本記載 `2024/6/21` は非改変保持）。
  4. **新規データ化 `10` 冊（`uid=21315..21319, 21323, 21326, 21328, 21329, 21334`）の `form_02` 内訳・`form_13` 完全一致化**:
     - `その2`/`その3`/`その6`/`その13` を目視確認し、6 会計恒等式 `assert` 通過の上で `form_02_summary` `10` 冊・`form_13_expense_summary` `5` 冊（`21315, 21316, 21317, 21319, 21334`）を更新 → **新規 `21/21` 全冊 `0円完全一致`（`idiff=0, ediff=0`）**。
  5. **Stage 4 SSoT・突合改善結果 & 検証**:
     - **収支一致率**: `0円完全一致` **`18,433 → 18,443 / 21,283 (86.7%, +10)`**（P6 `資金管理団体` 調整中 `3 → 1 (0.0%)`、P7 `50 → 49`、P8 `2,784 → 2,775`）。
     - **全体 `core_inter_org_reconciliation.matched`**: **`3,531 → 3,570`（`+39` ペア）**（P1〜P8 全属性で `matched` 増加）。
     - **`政治資金団体` 突合**: **`matched 76 → 92`（`+16`、Drop 166 初期値 `29` から `3.17 倍`）**、要解消 **`27 → 16`**（OCR/名寄せ起因 **0 件**・残内訳: `amount_mismatch=4`［`未来総合研究会`, `日本創造研究会`, `慶友会`, `福島県宅建政治連盟`］、`omission=6`［`長谷川岳連合後援会`, `東朋会`, `自民党大分県土地改良支部`, `井上貴博後援会`, `つつみ泰之後援会`, `山梨県薬剤師連盟`］、`counterparty_missing=6`［うち 4 件は `u9410` 目視で新規復元した未データ化相手先］）。
     - **テスト & ローカル同期**: `testing/run_test_suite.py --skip-live-abr` **Gate 1〜4 全合格（`24.42s`、`test_core_ssot.py` Drop 167 回帰テスト追加 `21/21 OK`）**、`sync_local_fast.py` **`928.58s`**（`direct-sqlite` `271,268` 件適用、`orgs=17,666`, `nodes=254,172`, `edges=338,211`）、Port `8012` `/data/data_quality_R7.json` `HTTP 200`（`report_exact_match=18,443 / 86.7%`）確認済。

### 【Drop 166】`[DP]`/`[FM]` `政治資金団体` 団体間突合ペア抜本解消（`form_14/15` 汎用復元・支部統合・法人除外・21相手先ローカルOCR）（2026-12-25）
- **主な変更対象**: `pipeline/base_db/inserters.py`, `pipeline/org_matching.py`, `pipeline/domain.py`, `pipeline/donor_normalizer.py`, `pipeline/core_etl.py`, `testing/dp/test_core_ssot.py`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **バックアップ**: `D:\local_data\Giin\backups\20261225_155913\base.db`（`1,079,025,664 B`、`quick_check=ok`）。
  2. **`form_14` / `form_15` 汎用 `raw_text` 復元実装 & `base.db` 全量 L2 修復（`inserters.py`）**:
     - `_parse_compact_reiwa_date()` を西暦（`2025.06.25`）・2 桁令和（`07.04.21` / `R7.5.15`）対応へ拡張し、`_find_expense_date_and_payee()`・`_recover_expense_amount_from_left_cells()` を追加（2〜3 セル分割日付、金額＋年号融合、単一セル日付＋相手先融合、カンマ末尾 `0000` 誤読、ピリオド千区切り、日付数値リーク金額）。
     - `base.db` 適用実績（50 報告書分割コミット）: **`form_15` `3,645` 報告書 / `36,135` 行更新**（`payee=28,513`, `date=29,706`, `amt=9,796`）、**`form_14` `744` 報告書 / `6,482` 行更新**（`payee=4,664`, `date=4,366`, `amt=2,027`）。
  3. **`国民政治協会` 都道府県支部統合 & `法人その他の団体` 非政治団体除外（`org_matching.py`, `domain.py`, `donor_normalizer.py`, `core_etl.py`）**:
     - `_KOKUMIN_SEIJI_KYOKAI_RE`（`一版財団法人`・`ギ般財回法人`・句点揺らぎ含む）と `infer_recipient_type()` で全国 47 都道府県支部を `一般財団法人国民政治協会`（`政治団体`）へ統一（単独報告書 0 件を確認済）。
     - `_is_clear_political_org_name()` へ業界団体除外を追加し、`build_inter_org_reconciliation()` の収入側で `donor_type != '個人'` かつ `donor_type == '法人その他の団体'` は提出済／`r7_org_catalog` 掲載政治団体に限定（`official_org_name` 列存在ガード付き）。
  4. **原本 PDF 目視確定修復 & 未データ化相手先 `21` PDF ローカル OCR 追加データ化（コスト `\$0`）**:
     - `uid=9410` Part 20（`p.60,61,64,65,66,68,72,80,94`：`青木一彦後援会 ¥60k`・`自由社会を守る国民会議 ¥79.7M`・`長谷川岳連合後援会 ¥360k`・`北海道を愛するみんなの会 ¥240k`・`栃木県造園建設業協会政治連盟`・`慶友会`・`富山県トラック事業政治連盟`・`島根県薬剤師連盟`・`鹿児島県薬剤師連盟` 等）と送金側（`uid=13483`, `13899`, `16084`, `21268`, `12615`, `11743`）を目視確定修復（`uid=9410 p.93` vs `uid=12256 p.35`、`uid=1926` は双方原本PDF上の実記載相違を確認し原本値保持）。
     - `r7_org_catalog` 未データ化の相手先 `21` 冊（`栃木県造園建設業協会政治連盟` 含む計 `280` 頁）を `run_batch.py` CLI（NPU+GPU+CPU 3 ワーカー、`4m49s`、`error=0`）で追加データ化。新規 7 冊（`uid=21315, 21316, 21319, 21321, 21322, 21334, 21335`）の明細（`uid=21335 p.5=¥79,714,364` / `p.6=¥13,996,000` 含む）および `form_02_summary` 7 冊（`uid=21316, 21317, 21318, 21319, 21321, 21329, 21334`）を目視確定修復後、`build_r7_org_catalog.py --build --apply-org-names`（`953` 報告書名クリーン化）で同期。
  5. **Stage 4 SSoT・突合改善結果 & 検証**:
     - **全体 `core_inter_org_reconciliation.matched`**: **`2,778 → 3,531`（`+753` ペア / `+27.1%`）**。
     - **`政治資金団体` 突合**: **`matched 29 → 76`（`+47` ペア / 2.6 倍）**、要解消 **`72 → 27`（`-45` 件 / `-62.5%`）**、`counterparty_report_missing` **`34 → 2`（`-32` 件 / `-94.1%`）**。
     - **残余 `27` 件の内訳（次 Drop 候補）**: 法定記載基準差・原本実記載相違 `6` 件（`未来総合研究会`・`慶友会`・`日本創造研究会`・`長谷川岳連合後援会`・`東朋会`・`自民党大分県土地改良支部`）、残余 OCR/二重集計等 `21` 件（`日本薬剤師連盟`・`鹿児島県歯科医師連盟`・`東京商工連盟`・`大分県歯科医師連盟`・`東京北未来同友会` 等）。
     - **収支一致率**: `0円完全一致` **`18,422 / 21,262 → 18,433 / 21,283 (86.6%, +11)`**（退行ゼロ、`>=1,000万円=0` 維持；新規 `21` 冊のうち `uid=21316/21317/21319` の `form_13_expense_summary` 旧桁欠落同期は次 Drop にて追補可能）。
     - **テスト & ローカル同期**: `testing/run_test_suite.py --skip-live-abr` **Gate 1〜4 全合格 (`19.54s`)**（`test_core_ssot.py` Drop 166 回帰テスト追加 `20/20 OK`、`test_public_db_contract.py` 列存在ガード修正済）、`sync_local_fast.py` **`939.28s`**（`direct-sqlite` `283,114` 件適用、`orgs=17,666`, `nodes=253,200`, `edges=337,894`）、Port `8012` `/data/data_quality_R7.json` `HTTP 200` 確認済。

### 【Drop 165】`[DP]`/`[FM]` `form_17` 単調昇格バグ根治＆4団体再同期・3桁罫線 `>=4`桁セル＆西暦 `'20'` 混入 L2 是正・`政治資金団体` 突合解消（2026-12-25）
- **主な変更対象**: `pipeline/base_db/metadata.py`, `pipeline/base_db/sync.py`, `pipeline/base_db/inserters.py`, `pipeline/forms/amount_cells.py`, `pipeline/org_matching.py`, `pipeline/core_etl.py`, `seijishikin_overrides/R7_verified.json`, `testing/dp/test_core_ssot.py`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・Muse シート書込ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **バックアップ & 原本 PDF 目視確認**: `D:\local_data\Giin\backups\20261225_151511\base.db`（`quick_check=ok`）取得後、計 17 ページの原本 PDF をレンダリング目視確認（`uid=15588` p.2/3/4、`uid=9691` Part 4 p.12、`uid=9410` Part 20 p.61/62/69/80/81/103、`uid=12804` p.23、`uid=11827` p.20［`21,000` 円確定］、`uid=11497` p.48、`uid=11570` p.33、`uid=11753` p.17、`uid=11771` p.40）。
  2. **`resolve_report_page_forms()` `7 → 17` 単調昇格連鎖バグ根治 & 4 団体 `batch.db → base.db` 再同期（OCR ゼロ）**:
     - DP 前の貪欲 1 桁昇格ループを撤去し、`form=17` に対する明細キーワード拒否ガードと DP 後の孤立 1 桁復元（資産語彙限定）を導入。`sync.py` で `form_no=0` 上書き・`ocr_engine=None` 時の `form_01/02/13` 保護を追加。`inserters.py` に `_parse_compact_reiwa_date()` と `_recover_legacy_detail_fields_from_raw()`（`payer` ずれ・末尾 0 欠落・`form_15` 同上 `"〃"` 復元）を追加。
     - 影響を受けた全 4 報告書（33 ファイル・3,255 頁）を再同期し、`form_17` 誤分類を **`1,671 → 1`（`9410` 国民政治協会：`form_07` `248 → 1,901` 頁 / `9,592` 行、`form_15` `0 → 9` 頁 / `107` 行）・`665 → 0`（`9468` 参政党）・`62 → 1`（`3833` 自民大阪府連）・`53 → 1`（`3210` 共産豊中）** へ解消。`9468`/`3833`/`3210`/`15588` の `form_02_summary` は `R7_verified.json` と同期。
  3. **3桁区切り罫線 `>=4`桁セル & 西暦 `'2025'/'2024' → '20'` 混入のパーサ修正 & L2 体系修復**:
     - `amount_cells.py`: 中位枠の区切り線 `'1'` 除去（`÷1000` 崩壊防止）、`m_tail_sp` 優先順位修正（`'1.4 2 4' | 'P 0 0 0' → 24,000`）、両端罫線 `1...1`（4/5 桁）・右端 `1`（`'213 1' | '9 4 7' → 213,947`）・融合 2 枠 `百万+千` 分割（`'2 0 6 9' | '3 7 3' → 2,069,373`）を実装。
     - `base.db` 全 7 明細テーブルへの厳密検証付き L2 修復（178 報告書・4 分割コミット）：Pass A（西暦 `'20'` 先頭混入）= **金額 `28` 件＋日付 `549` 件復元**、Pass B（3桁罫線 `>=4`桁セル・小計/総括差を厳密縮小）= **`344` 件修復**（既存完全一致 **`6,569` 行** は非破壊保護）。
  4. **名寄せ・同上トークン・ピンポイント原本確認反映**:
     - `org_matching.py`（ハイフン除去・`...創造覚 → ...創造党`・`日木(養豚|...) → 日本...`）、`core_etl.py`（`"II"`, `"FF"`, `"ff"`, `"ll"` 同上判定）、`R7_verified.json`（`uid=15588` 追加：`5,689` 件）。
     - 原本目視確定反映：`uid=15588`（`form_07` 10 行 `未来創造党` 300k）、`uid=9691`（Part 4 p.12 欠落 1 行目 `1.8億円` 復元・計 13 行 `23億円`）、`uid=9410`（p.60 `三訓会`・p.61〜63 `M|00`・統合 3 行分割・p.69 `群馬県医師連盟` 等 4 行・p.103 `自由民主党本部` 13 行 `23億円`）、`uid=11827`（`21,000`）、`uid=11497`（`24,000`）、`uid=11570`（`24,000`）、`uid=12804`（`1,000,000`）、`uid=11771`（`80,000`）。
  5. **Stage 4 SSoT・突合改善結果 & 検証**:
     - 収支一致率: **`0円完全一致 18,422 / 21,262 (86.6%)`**（退行ゼロ、`overrides_applied=5,777`、`>=1,000万円=0`、`inf_count=306`）。
     - **全体 `core_inter_org_reconciliation.matched`**: **`2,745 → 2,778`（`+33` ペア）**（`total_pairs=31,904`）。
     - **`政治資金団体` 突合**: **`matched 1 → 29`（`+28` ペア）**、`sender_only` 要確認残 **`14 → 1` 件**（`青木一彦後援会 ¥60,000` のみ・原本 PDF 島根県頁に未記載）。主要完全一致：`国民政治協会→自由民主党 ¥2,300,000,000 (13tx)`、`未来創造党→あけど亮太後援会-明新会- ¥3,000,000 (10tx)`、`全国農業者農政運動組織連盟 ¥1,000,000`、`日本養豚振興政治連盟 ¥500,000`、`全国中小企業政治協会 ¥300,000`、`群馬県医師連盟 ¥240,000`、`富山県医師連盟 ¥100,000`、`三訓会 ¥80,000`、`博仲会 ¥80,000`、`飛雄会 ¥80,000`、`拓翔会 ¥70,000`。（補足：`国民政治協会` の `form_07` 1,901 頁復元により新たに `receiver_only` 69 件［`日本医師連盟 ¥300M`・`北海道を愛するみんなの会 ¥30M`・`日本商工連盟 ¥12M` 等］が顕在化したため次期 Drop 候補として記録。）
     - テスト & ローカル同期: DP 単体 **`26/26 OK`**、Giin Gates 1〜4 **PASS**、`sync_local_fast.py` **`179.23s`**（`direct-sqlite` `224,994` 件 **`9.63s`**）、FundMesh Python **`61/61 OK`**・Vitest **`50/50 OK`**・`npm run build` Exit `0`・Port `8012` `/data/data_quality_R7.json` `HTTP 200` 確認済。

### 【Drop 164】`[DP]`/`[FM]` 政治団体名 OCR 誤読補正・連番 `entity_id` 衝突根治・政治団体間 `(日付, 金額)` 決定論的突合（2026-12-25）
- **主な変更対象**: `pipeline/org_matching.py`, `pipeline/donor_normalizer.py`, `pipeline/core_etl.py`, `testing/dp/test_core_ssot.py`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・Muse 書込ゼロ・原票 `form_*` 非破壊・本番デプロイ/リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **政党・政治団体 OCR 誤読正規化と照合キー強化（`pipeline/org_matching.py`, `pipeline/donor_normalizer.py`）**:
     - `clean_listed_org_name()`: 沖縄県一覧由来の先頭 1〜3 桁連番を明確な政党名直前に限定して除去（`21世紀政策研究所` 等は保護）。
     - `normalize_political_org_ocr_name()`: 表頭混入・`【署名】` ノイズ、政党名フル文脈アンカー誤読（`目田氏主`/`目田氏王`/`白山民主`/`立憲氏主` 等、**`大分県目田市`＝日田市 保護**）、支部接尾辞誤読（`総文部`/`古部`/`寸部`/`支鄂`/`笛N寸部`/`支部巡合会`）を正規化（`donor_normalizer.py` からも呼出統合）。
     - `build_political_org_reconcile_key()`: `_int_to_kanji_ordinal()` により `第15` ⇔ `第十五`・`第48` ⇔ `第四十八` の算用/漢数字序数を照合キー上で統一。
  2. **`batch.db` 由来連番 `entity_id` 衝突ガード追加（`pipeline/core_etl.py`）**:
     - `_EntityIndex.is_compatible_existing_entity()` を `ensure_counterparty()` と `_append_expense()` `rec_org_eid` 判定の両方へ適用し、無関係団体/個人への連番 ID 衝突 **`8,845` 件を遮断**。
  3. **政治団体間 `(日付, 金額)` 決定論的突合・正式団体名反映（`reconcile_inter_org_transfers_by_date_amount`）**:
     - 7 つの安全ガード（既解決他団体保護・法人格除外・代表者/会計責任者/個人名保護・序数/院区分衝突拒否・都道府県/政党/地域ブロック/ABR 自治体衝突拒否・固有語幹 Stem 類似度・行単位更新＆孤立時のみクラスタ統合）を実装し、`build_inter_org_reconciliation()` の `recipient_type IN ('政治団体', 'political_org')` 漏れも修正。
     - **Stage 4 再構築実測（`build_core=332.79s`・`public.db=313.55 MiB`）**:
       - `political_org_reconcile`: **`6,522` 件統合**（`exact=5,725` / `fuzzy=564` / `corp_to_core=602` / `corp_to_cp=107` / `org_dedup=233`）
       - `inter_org_transfer_name_reconcile`: **2A `192` 取引（`195` 行）・2B `245` 行・3 `33` ペア（`68` 行）・孤立統合 `196` 件**、クラスタ統合済表示統一（収入 **`4,123` 行** / 支出 **`2,833` 行**）、安全ガード拒否 **`128` 件**、要確認候補 CSV **`200` 件**（`inter_org_transfer_review_candidates.csv`・UTF-8 BOM・2 行ヘッダ）。
       - **`core_inter_org_reconciliation.matched`**: **`2,525 → 2,745`（`+220` ペア / `+8.7%`）**（`total_pairs=31,803` / `amount_mismatch=4,655` / `sender_only=13,010` / `receiver_only=11,393` / `below_50k=10,240`）。
       - 収支一致率: **`0円完全一致 18,422 / 21,262 (86.6%)`**（退行ゼロ、`overrides_applied=5,776`、`>=1,000万円=0`、`inf_count=306`）。
       - スポットチェック: `自由民主党大分県目田市第一支部`（日田市）非破壊確認、政治団体行の `目田氏主/目田氏王` 残存 **`0` 件**、`民主党党` 誤変換 **`0` 件**。
  4. **検証 & ローカル FundMesh 同期**:
     - DP 単体 **`25/25 OK`**（新規 3 テストケース追加）、Giin Quality Gate (`--scope giin`) **Gate 1〜4 全合格**。
     - `fundmesh/scripts/sync_local_fast.py`: **`166.35s`**（`direct-sqlite` `262,768` 件適用 **`17.68s`**・`dist` 差分 `1.58s`）、FundMesh Python **`61/61 OK`**・Vitest **`50/50 OK`**・`npm run build` Exit `0`。

### 【Drop 163】`[FM]` ローカル FundMesh 同期高速化（案 3：S-1 チャンク＋台帳一括 / S-2 直接 SQLite 投入 / A レイアウト安定化）（2026-12-25）
- **主な変更対象**: `fundmesh/scripts/d1_ledger.py`, `fundmesh/scripts/seed_d1.py`, `fundmesh/scripts/export_from_giin.py`, `fundmesh/scripts/sync_local_fast.py`, `fundmesh/scripts/test_sync_local_fast.py`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0`・リモート D1 経路非破壊・本番デプロイなし**）
- **到達成果・定量数値**:
  1. **優先度 S-1（SQL バッチ差分経路の高速化）**:
     - `d1_ledger.py` に `apply_batch_deltas_bulk()` / `apply_diff_plan_to_ledger()` を追加し、650 回ループしていた `open → fsync → close` を **1 接続・1 トランザクション**へ統合。
     - `seed_d1.py` `_run_fast_local_diff_sqlite()` に `PRAGMA journal_mode=MEMORY`（`finally` で復元）・`chunk_size=50` トランザクション集約・メモリ上での行数カウント（二重読込廃止）を適用。
  2. **優先度 S-2（`--target local` 直接 SQLite `executemany()` 投入）**:
     - `seed_d1.py` `apply_direct_local_sqlite()` および `export_from_giin.py` `--direct-local-sqlite`（`--target local` 限定ガード付き）を実装し、SQL 650 ファイル・`batch_deltas.json` 書出→再読込→パースを完全バイパス（`ocr_feedback` テーブルは非破壊維持）。
     - `sync_local_fast.py` の `diff` モード既定ルートを `--direct-local-sqlite --reuse-layout` へ切替（切替用 `--legacy-sql` / `--recompute-layout` オプション併設）。
  3. **優先度 A（レイアウト安定化）**:
     - `apply_radial_layout()` の `disc_radii` を **200.0 単位切り上げ量子化**（1 政党の団体数微増による他政党ハブ座標の玉突きシフトを防止、リモート `--diff` にも有効）。
     - `load_existing_layout_from_sqlite()`＋`--reuse-layout` を追加（`reuse_layout_coords` が全ノードの 90% 以上カバー時に既存座標を再利用；※ 実測ローカル環境では `entity_search=207,406` / `all_nodes=235,908`［87.9%］のため再配置フォールバック動作だったが、量子化＋決定論的配置でゼロ差分を達成）。
  4. **実データベンチマーク結果**:
     - **改善前（Drop 162・旧差分ルート）**: 合計 **`493.46s`**（`export=156.14s` / **`seed_d1=336.80s`**［650 バッチ / 258,176 行］/ `dist=0.53s`）。
     - **改善後 Bench 1（`--recompute-layout`・全 `257,720` 行直接投入）**: 合計 **`167.65s`**（`export=166.24s`［うち直接 SQLite **`9.07s` / 37.1 倍高速化**］/ `seed_d1=0.00s` / `dist=1.41s`）。
     - **改善後 Bench 2（既定 `--direct-local-sqlite --reuse-layout`・ゼロ差分）**: 合計 **`149.70s`（3.3 倍高速化）**（`export=149.65s`［うち直接 SQLite **`0.02s`**・`upserts=0, deletes=0`・静的 JSON `changed=2, skipped=174`］/ `dist=0.04s`）。
  5. **検証結果**: FundMesh Python 単体 **`61/61` OK**（`1.236s`）、Vitest **`10` ファイル / `50` テスト OK**、`npm run build` Exit `0`（`7.93s`）。

### 【Drop 162】`[DP]`/`[FM]` Phase 4 Wave 3D（P4 `1万円未満` `873` 件）Batch API 検証 & 全 `82` 件直接目視確認（2026-12-25）
- **主な変更対象**: `seijishikin_overrides/R7_verified.json`, `seijishikin_summary.js`, `data/giin/member_name_db.json`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**実費 `\$9.724958`・Muse シート追記ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **バックアップ取得**: `D:\local_data\Giin\backups\20261225_132235\base.db`（`1,062,461,440` bytes・`quick_check=ok`）。
  2. **Phase 4 Wave 3D Batch API 検証（`P4 政党の支部` `1万円未満` `873` 報告書・`gemini-helium`・`--batch --side-specific`・上限 `\$13.00`）**:
     - **Tier 1**（`batches/b6trrrf3pxm8v5nzaj0tq9ocnb9iztuq7lg7`、`minimal/MEDIUM`、`2,163` 頁、`761.93 MiB`）: **`644` pass** — **`\$6.75060`**。
     - **Tier 2**（`batches/axf0egsj772velshktrrcarmuhaqp89qf8au`、`high/HIGH`、`626` 頁、`242.04 MiB`、`181` リクエスト）: **`147` pass**（うち案 A 18 項目完全一致昇格 **`12` 件**）— **`\$2.97434`**。
     - **合計**: **`791 / 873 (90.6%)` `R7_verified.json` 自動反映**、フォールバック **`82` 件**（`guard_reject: 77`［`zero_vs_positive_db`/`all_zero`: `53`、`magnitude_ratio`: `24`］、`parse_fail: 5`、`identity_fail: 0`）。実費 **`\$9.724958`**（**`\$0.01114/件`**、上限 `\$13.00` 内・`budget_stopped=false`・暴走課金ゼロ）。ログ: `D:\local_data\Giin\private\gemini_verify\verify_20261225_132320.{jsonl,csv}`。
  3. **フォールバック全 `82` 件の直接 PDF 画像目視確認（`\$0`・Muse シート書込ゼロ）**:
     - 全 `82` 報告書 / `365` PNG（コンタクトシート併用）を直接目視確認し、**`81 / 82`** を 6 恒等式エラー `0` で `R7_verified.json` へアトミック統合（`5,607 → 5,688`）。
     - **Group A（`53/53`）**: 全件 Gemini `parsed_nums` と完全一致（`UID=1365` は `p.3` `その13-1` 直接確認済）。
     - **Group B（`4/5`）**: `UID=5711`（訂正印反映 `G=1,383,382`/`I=394,201`）、`UID=10152`、`UID=10272`、`UID=10286` を 1 円単位で確定。
     - **Group C（`24/24`）**: 全件 `p.2` および `その13` とも Tier 2 `parsed_nums` と完全一致（`UID=724` 訂正印 `3,265,000` 注記）。
     - **保留 `1` 件（`unresolved_visual.json`）**: **`UID=11039` 公明党西高知総支部** — 原本 PDF 全 5 頁に `その6` が未添付（`F=1,507,564` vs `K=571,000 + S=936,034 = 1,507,034`、`¥530` 不足）のため推測補完せず保留。
     - **Wave 3D 反映合計**: `791 + 81 =` **`872 / 873 (99.9%)`**。
  4. **Stage 4 SSoT 再構築（`223.32s`）& ローカル FundMesh 同期（`sync_local_fast.py`・`493.46s`［`export=156.14s` / `seed_d1=336.80s` / `dist=0.53s`］/ `650` バッチ / `258,176` 行）後メトリクス（団体ベース）**:
     - `base_reports=21,264`、`reports_synced=21,262`、`overrides_applied`: `4,904 →` **`5,776`**（**`+872`**）。
     - **`0円完全一致`**: `17,550 →` **`18,422 / 21,262 (86.6%, +872)`**、団体調整中: `3,704 →` **`2,838 / 20,714 (13.7%, -866)`**（`3,000` 団体・`15%` 割れ）。
     - **P4 `政党の支部`**: `880 →` **`14 / 7,900 (0.2%, -866)`**（Wave 3A〜3D 通算 `3,023 → 14`、`1M〜10M: 1` / `100k〜1M: 7` / `10k〜100k: 3` / `<10k: 3`）。
     - **P6 `資金管理団体`**: `1 / 3,897 (0.0%)`／**P1/P2/P3**: `0.0%`／`C1 = 0 / 998` 維持。
     - 全報告書乖離帯: `>=1,000万円: 0`（`max_diff = ¥9,999,994`）/ `100万〜1,000万円: 343` / `10万〜100万円: 518` / `1万〜10万円: 442` / `1万円未満: 1,537`（`2,409 → 1,537`）、`zero_denom = 306`。
     - ローカル FundMesh: `orgs=17,621, nodes=235,908, edges=311,601`（`public/data` & `dist/data` `174` 静的 JSON / `158.14 MB` 同期済）。

### 【Drop 161】`[DP]`/`[FM]` Phase 4 Wave 3C（P4 `1万〜10万円` `747` 件）Batch API 検証 & 全 `36` 件直接目視確認（2026-12-25）
- **主な変更対象**: `seijishikin_overrides/R7_verified.json`, `seijishikin_summary.js`, `data/giin/member_name_db.json`, `data/quality_priority_matrix_history.json`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**実費 `\$8.19483`・Muse シート追記ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **バックアップ取得**: `D:\local_data\Giin\backups\20261225_124229\base.db`（`1,062,412,288` bytes・`quick_check=ok`）。
  2. **Phase 4 Wave 3C Batch API 検証（`P4 政党の支部` `1万〜10万円` `747` 報告書・`gemini-helium`・`--batch --side-specific`・上限 `\$12.00`）**:
     - **Tier 1**（`batches/67hjzpx6rn1njxp9mmlk9zmpf18dp0n2i2ar`、`minimal/MEDIUM`、`2,010` 頁、`748.69 MiB`）: **`598` pass** — **`\$5.77793`**。
     - **Tier 2**（`batches/2ktthh0a2jp3flhxusgm6qrqrc3sjfnjjaww`、`high/HIGH`、`504` 頁、`205.96 MiB`、`140` リクエスト）: **`113` pass**（うち案 A 18 項目完全一致昇格 **`16` 件**）— **`\$2.41690`**。
     - **合計**: **`711 / 747 (95.2%)` `R7_verified.json` 自動反映**、フォールバック **`36` 件**（`guard_reject: 27`［`zero_vs_positive_db`/`all_zero`: `9`、`magnitude_ratio`: `18`］、`parse_fail: 8`、`identity_fail: 1`）。実費 **`\$8.19483`**（**`\$0.01097/件`**、上限 `\$12.00` 内・`budget_stopped=false`・暴走課金ゼロ）。ログ: `D:\local_data\Giin\private\gemini_verify\verify_20261225_124308.{jsonl,csv}`。
  3. **フォールバック全 `36` 件の直接 PDF 画像目視確認（`\$0`・Muse シート書込ゼロ）**:
     - 全 `36` 報告書 / `200` PNG をレンダリングし直接目視確認（`visual_verified.json` **`35` 件**・6 恒等式エラー `0` で `R7_verified.json` へアトミック統合、`4,781 → 4,816`）。
     - **Group A（`zero_vs_positive_db`/`all_zero` `9/9`）**: 全件 Gemini `parsed_nums` と完全一致。
     - **Group B（`parse_fail`＋`identity_fail` `8/9`）**: `UID=3288, 5511, 5997, 6429, 7962, 8451, 8957, 10663` を原本 PDF から 1 円単位で確定（`UID=8451` 訂正印反映、`UID=3288`/`8957` 添付未渡しページ補完読取を含む）。
     - **Group C（`magnitude_ratio` `18/18`）**: 全件 `p.2` および `その13` とも Tier 2 `parsed_nums` と完全一致（`UID=5226` `その13` 2(3)計 0 円注記、`UID=10725` 寄附小計 N 空欄注記を含む）。
     - **保留 `1` 件（`unresolved_visual.json`）**: **`UID=4911` 自由民主党山口県防府市第二支部** — 原本 PDF `p.2` で前年繰越 `E`・党費 `J`・寄附 `K〜P` が空欄の一方、`F=G=748,456`・`I=348,456` に対し `その5`（`700,000`）＋`その6`（`56`）＝`700,056` で **`¥48,400` 不足**し、項目特定不能のため推測補完せず保留。
     - **Wave 3C 反映合計**: `711 + 35 =` **`746 / 747 (99.9%)`**。
  4. **Stage 4 SSoT 再構築（`237.56s`）& ローカル FundMesh 同期（`sync_local_fast.py`・`587.49s` / `644` バッチ / `255,733` 行）後メトリクス（団体ベース）**:
     - `base_reports=21,264`、`reports_synced=21,262`、`overrides_applied`: `4,158 →` **`4,904`**（**`+746`**）。
     - **`0円完全一致`**: `16,804 →` **`17,550 / 21,262 (82.5%, +746)`**、団体調整中: `4,433 →` **`3,704 / 20,714 (17.9%, -729)`**（`4,000` 団体・`20%` 割れ）。
     - **P4 `政党の支部`**: `1,609 →` **`880 / 7,900 (11.1%, -729)`**（`10k〜100k`: **`749 → 3` 件**）。
     - **P6 `資金管理団体`**: `1 / 3,897 (0.0%)` 維持。P1/P2/P3 `0.0%`・`C1 = 0 / 998` 維持。
     - 全報告書乖離帯: `>=1,000万円: 0`（`max_diff = ¥9,999,994`）/ `100万〜1,000万円: 343` / `10万〜100万円: 518` / `1万〜10万円: 442`（`1,188 → 442`）/ `1万円未満: 2,409`、`zero_denom = 418`。
     - ローカル FundMesh: `orgs=17,613, nodes=235,760, edges=311,435`（`public/data` & `dist/data` `176` 静的 JSON / `158.15 MB` 同期済）。

### 【Drop 160】`[FM]` `/venues` ピン選択後の InfoWindow `×` 閉じ・選択解除時の地図ズーム・中心位置維持 & 本番反映（2026-12-25）
- **主な変更対象**: `fundmesh/src/components/VenuesView.tsx`, `DROPS.md`, `TRACKS.md`（**本番 D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **`MapViewportFitter` の `useEffect` 分離**: 単一 `useEffect([map, venues, selected])` により `×` 閉じや選択再クリックで `selected` が `null` に戻った際に `fitBounds` が再実行されていた問題を解消し、`[map, venues]`（初期・絞り込み変更時のみ `fitBounds`・選択中は `selectedRef` でスキップ）と `[map, selected]`（選択時のみ `panTo`＋ズーム、解除時は何もしない）に分離。
  2. **検証・本番反映**: Vitest **`10` ファイル / `50` テスト合格**、`npm run build` Exit `0`（`dist/assets/index-DVBDyStL.js`）、`https://fundmesh.sibw.dev/` へ本番 D1 操作なしでデプロイ。

### 【Drop 159】`[DP]`/`[FM]` Phase 4 Wave 3B（P4 `10万〜100万円` `1,006` 件）Batch API 検証 & 全 `62` 件直接目視確認（2026-12-25）
- **主な変更対象**: `seijishikin_overrides/R7_verified.json`, `seijishikin_summary.js`, `data/giin/member_name_db.json`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**実費 `\$12.26926`・Muse シート追記ゼロ・本番デプロイなし・リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **バックアップ取得**: `D:\local_data\Giin\backups\20261225_111749\base.db`（`1,062,264,832` bytes・`quick_check=ok`）。
  2. **Phase 4 Wave 3B Batch API 検証（`P4 政党の支部` `10万〜100万円` `1,006` 報告書・`gemini-helium`・`--batch --side-specific`・上限 `\$16.00`）**:
     - **Tier 1**（`batches/1zirra7memwf079ur9ylge3s9ixdgzqmbs3m`、`minimal/MEDIUM`、`2,918` 頁、`1,099.75 MiB`）: **`759` pass** — **`\$8.06427`**。
     - **Tier 2**（`batches/3moap408piphmqngpxcwt3etl3ibqow49uvq`、`high/HIGH`、`877` 頁、`343.93 MiB`、`239` リクエスト）: **`185` pass**（うち案 A 18 項目完全一致昇格 **`54` 件**）— **`\$4.20499`**。
     - **合計**: **`944 / 1,006 (93.8%)` `R7_verified.json` 自動反映**、フォールバック **`62` 件**（`guard_reject: 47`［`zero_vs_positive_db: 9` / `magnitude_ratio: 38`］、`parse_fail: 13`、`identity_fail: 2`）。実費 **`\$12.26926`**（`\$0.01220/件`、Wave 3A の `\$0.01646/件` 比 `-25.9%`・上限 `\$16.00` 内・暴走課金ゼロ。`UID=13127` の `4,712` 桁応答 1 件を `ValueError`＋`maxOutputTokens=8192` ガードで安全捕捉）。ログ: `D:\local_data\Giin\private\gemini_verify\verify_20261225_111834.{jsonl,csv}`。
  3. **フォールバック全 `62` 件の直接 PDF 画像目視確認（`\$0`・Muse シート書込ゼロ）**:
     - 全 `62` 報告書 / `298` PNG をレンダリングし直接目視確認（`visual_verified.json` **`61` 件**・6 恒等式エラー `0` で `R7_verified.json` へアトミック統合、`total keys = 4,070`）。
     - **Group A（`zero_vs_positive_db` `9/9`）**: 全件 Gemini `parsed_nums` と完全一致。
     - **Group B（`parse_fail`＋`identity_fail` `14/15`）**: 原本 PDF から 1 円単位で確定（`UID=1501`［交付金 `200,000` の `その2(ウ)`/`その5` 重複計上記録］、`UID=8129`［`その2` 寄附計印字誤り `2,492,500` vs 訂正印 `2,472,500`］の原本誤記注記を含む）。
     - **Group C（`magnitude_ratio` `38/38`）**: 全件 Tier 2 `parsed_nums` と完全一致（`--side-specific` により Tier 1 の U/V が旧 OCR 値由来となったため案 A 非昇格）。
     - **保留 `1` 件（`unresolved_visual.json`）**: **`UID=2561` 参政党大阪第16支部** — 原本 PDF p.2 訂正後 `F=620,425` に対し収入内訳合計 `620,000`（寄附 `10,000`＋交付金 `610,000`）で `¥425` 不足、`その6` が PDF 未添付のため推測補完せず保留。
     - **Wave 3B 反映合計**: `944 + 61 =` **`1,005 / 1,006 (99.9%)`**。
  4. **Stage 4 SSoT 再構築（`194.78s`）& ローカル FundMesh 同期（`sync_local_fast.py`・`519.67s` / `608` バッチ / `240,893` 行）後メトリクス（団体ベース）**:
     - `base_reports=21,264`、`reports_synced=21,262`、`overrides_applied`: `3,111 →` **`4,158`**（**`+1,047`**）。
     - **`0円完全一致`**: `15,757 →` **`16,804 / 21,262 (79.0%, +1,047)`**、団体調整中: `5,463 →` **`4,433 / 20,714 (21.4%, -1,030)`**。
     - **P4 `政党の支部`**: `2,638 →` **`1,609 / 7,900 (20.4%, -1,029)`**（`100k〜1M`: **`1,012 → 7` 件**）。
     - **P6 `資金管理団体`**: `2 →` **`1 / 3,897 (0.0%)`**。P1/P2/P3 `0.0%`・`C1 = 0 / 998` 維持。
     - 全報告書乖離帯: `>=1,000万円: 0`（`max_diff = ¥9,999,994`）/ `100万〜1,000万円: 343` / `10万〜100万円: 518`（`1,523 → 518`）/ `1万〜10万円: 1,188` / `1万円未満: 2,409`。
     - ローカル FundMesh: `orgs=17,607, nodes=235,605, edges=311,276`（`public/data` & `dist/data` `178` 静的 JSON / `158.14 MB` 同期済）。
  5. **検証結果**: `testing/run_test_suite.py --skip-live-abr` **`scope=all` PASS**（`34.09s`）。

### 【Drop 158】`[DP]`/`[FM]` Phase 4 Wave 3A（P4 `100万〜1,000万円` `434` 件）Batch API 検証 & `maxOutputTokens=8192`・巨大整数 `ValueError` 防御（2026-12-25）
- **主な変更対象**: `pipeline/gemini_summary_verifier.py`, `testing/dp/test_gemini_summary_verifier.py`, `seijishikin_overrides/R7_verified.json`, `seijishikin_summary.js`, `data/giin/member_name_db.json`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**実費 `\$7.144299` / 本番デプロイなし・リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **バックアップ取得**: `D:\local_data\Giin\backups\20261225_103756\base.db`（`1,062,236,160` bytes・`quick_check=ok`）。
  2. **Phase 4 Wave 3A Batch API 検証（`P4 政党の支部` `100万〜1,000万円` `434` 報告書・`gemini-helium`・`--batch --side-specific`）**:
     - **Tier 1**（`batches/s984aij8uiqrg85j6tpt6man8wftbpue8pel`、`minimal/MEDIUM`、`1,370` 頁）: **`290` pass** / `144` 昇格（`33.2%`）— **`\$3.573667`**。
     - **Tier 2**（`batches/30e7x3vihfk0l86nv0mukt3tntfgrp1wjm7p`、`high/HIGH`、`542` 頁）: **`103` pass**（うち案 A 18 項目完全一致昇格 **`77` 件**） / `41` 未通過 — **`\$3.570629`**（うち 4 件［`UID=5599, 4781, 11083, 10792`］が約 63,000 桁の暴走整数出力で **`\$1.00805`** を消費し、予算上限 `\$6.00` を `\$1.14` 超過）。
     - **合計**: **`393 / 434 (90.6%)` `R7_verified.json` 自動反映**（**`identity_fail = 0` 件**）、**`41` 件** `[GeminiFallback]` を **Muse シート `1562〜1602` 行**へ追記完了（`magnitude_ratio: 31` / `parse_fail: 10`［うち暴走整数 4・`needs_part2`/`unreadable` 等の `None` 6］）。ログ: `D:\local_data\Giin\private\gemini_verify\verify_20261225_103834.{jsonl,csv}`。
  3. **暴走整数・出力上限の恒久防御**:
     - `parse_gemini_json_response()` で Python 3.11 の `int_max_str_digits`（4,300 桁）`ValueError` を捕捉し `parse_fail` へ安全誘導。
     - `build_gemini_request_payload()` に既定 `maxOutputTokens=8192` を追加し、65,536 トークン暴走課金を防止（`test_gemini_summary_verifier.py` **`18/18` OK**）。
  4. **Stage 4 SSoT 再構築（`218.11s`）& ローカル FundMesh 同期（`497.07s` / `580` バッチ / `229,635` 行）後メトリクス（団体ベース）**:
     - `overrides_applied`: `2,718 → 3,111`（**`+393`**）、**`0円完全一致`**: `15,364 →` **`15,757 / 21,262 (74.1%, +393)`**、団体調整中: `5,848 →` **`5,463 / 20,714 (26.4%, -385)`**。
     - **P4 `政党の支部`**: `3,023 →` **`2,638 / 7,900 (33.4%, -385)`**（`1M〜10M`: **`435 → 42` 件**）。
     - 全報告書乖離帯: `>=1,000万円: 0`（`max_diff = ¥9,999,994`）/ `100万〜1,000万円: 384`（`777 → 384`）/ `10万〜100万円: 1,523` / `1万〜10万円: 1,188` / `1万円未満: 2,410`。
     - P1/P2/P3 `0.0%`・`C1 = 0 / 998`・P6 `2 / 3,897 (0.1%)` 維持。ローカル FundMesh: `orgs=17,606, nodes=235,277, edges=310,949`。
  5. **検証結果**: `testing/run_test_suite.py --skip-live-abr` **`scope=all` PASS**（`18.79s`、全 `179` Python ファイル `py_compile` OK）。

### 【Drop 157】`[DP]` Muse `Description` 新規様式 4 件取り込み（`91 → 95` 件）& `--org-category` フィルタ追加（2026-12-25）
- **主な変更対象**: `pipeline/cleansing/dictionaries/prefecture_format_notes.json`, `scripts/verify_reports_gemini.py`, `testing/dp/test_gemini_summary_verifier.py`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0` / 本番デプロイなし**）
- **到達成果・定量数値**:
  1. **`Description` タブ再同期（`--sync-pref-notes`）**: **`91 → 95` エントリ**（`47` 自治体維持・既存削除/変更なし）。新規 4 件を取り込み: `toyama_print_format`（富山県・行1284/1286/1294）、`osaka_online_print_format`（大阪府・行1328）、`chiba_print_format_nocode`（千葉県・行1299）、`tokushima_dot_format`（徳島県・行1506）。
  2. **`--org-category` 対象抽出フィルタ追加（`scripts/verify_reports_gemini.py`）**: Phase 4 Wave 3（P4 `政党の支部`）の Batch API 実行準備として `--org-category` を `_select_targets` / CLI 引数に追加し、`--estimate-only` 動作確認（未反映 `3,060` 報告書［既反映 `11` 件除外］・`8,461` 頁）。
  3. **検証結果**: `testing/dp/test_gemini_summary_verifier.py` **`17/17` OK**（`0.061s`）、`testing/run_test_suite.py --skip-live-abr` **`scope=all` PASS**（`18.06s`）。

### 【Drop 156】`[DP]`/`[FM]` Muse シート更新分 `370` 件反映（P3 完全ゼロ化・P6 `0.1%`・`0円完全一致 72.3%`）& ローカル FundMesh 同期（2026-12-25）
- **主な変更対象**: `seijishikin_overrides/R7_verified.json`, `seijishikin_summary.js`, `data/giin/member_name_db.json`, `fundmesh/src/data/meta_summary.json`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0` / 本番デプロイなし・リモート D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **バックアップ取得**: `scripts/backup_private_dbs.py` により `D:\local_data\Giin\backups\20261225_101247\base.db`（`1,062,236,160` bytes・`quick_check=ok`）を作成。
  2. **Muse シート反映（`scripts/sync_muse_sheet_overrides.py --sync-overrides --execute`）**:
     - `rows_scanned: 1,559` / **`applied_count: 370`** / `already_synced: 1,185` / **`identity_failed: 0`** / `incomplete_skipped: 1` / `unresolved_rows: 3`。
     - 非反映 4 行（変更・推測補完なし）: `ROW 16`（`UID=1923` 自由民主党大分県参議院選挙区第一支部、`未紐付`）、`ROW 33`（`UID=10299` 自由民主党長崎県参議院選挙区第二支部、`未紐付`）、`ROW 68`（`UID=13647` 長崎政策研究会、`未紐付`）、`ROW 1476`（`UID=13953` 日本共産党日高町後援会、U/V 空欄のため `incomplete_skipped`）。
  3. **Stage 4 SSoT 再構築（`154.1s`）& ローカル FundMesh 同期（`sync_local_fast.py`・`514.84s` / `651` バッチ / `258,419` 行）後メトリクス（団体ベース）**:
     - `overrides_applied`: `2,358 → 2,718`（**`+360`**）。
     - **`0円完全一致`**: `15,004 →` **`15,364 / 21,262 (72.3%, +360)`**、団体調整中: `6,208 →` **`5,848 / 20,714 (28.2%, -360)`**（`6,000` 団体・`30%` 割れ）。
     - **P3 `国会議員関係政治団体`**: `57 →` **`0 / 2,813 (0.0%)`（完全ゼロ化達成）**、`P3 ∩ P4` 調整中重複 `7 → 0`。
     - **P6 `資金管理団体`**: `305 →` **`2 / 3,897 (0.1%)`**（残 2 件: `UID=2440 全日本不動産政治連盟大阪府本部`［差額 `¥913,491`］、`UID=13953 日本共産党日高町後援会`［Muse 1476 行 U/V 空欄・差額 `¥12`］）。
     - P4 `政党の支部`: `3,030 → 3,023 / 7,900 (38.3%)`、P5: `689 → 664 / 2,707 (24.5%)`、P7: `58 → 49 / 787 (6.2%)`、P8: `3,120 → 2,776 / 12,011 (23.1%)`。
     - 全報告書乖離帯: `>=1,000万円: 0`（`max_diff = ¥9,999,994`）/ `100万〜1,000万円: 777` / `10万〜100万円: 1,523` / `1万〜10万円: 1,188` / `1万円未満: 2,410`、`zero_denom = 536`。
     - ローカル FundMesh: `orgs=17,606, nodes=235,193, edges=310,865`、`public/data` & `dist/data` 177 ファイル同期済。
  4. **検証結果**: `testing/run_test_suite.py --skip-live-abr` **`scope=all` PASS**（`18.26s`、全 `179` Python ファイル `py_compile` OK）。
  5. **GitHub Issue クローズ**: `muse-sync` ラベルの `#3`〜`#8` 全件クローズ対象（反映済）。

### 【Drop 155】`[DP]`/`[FM]` 住所 OCR/旧字体エッジケース補正 & L2 `45` 行追加修復・`dining_venues` 他県誤変換ゼロ化・本番反映（2026-12-25）
- **主な変更対象**: `pipeline/cleansing/address.py`, `scripts/repair_bare_ward_addresses.py`, `testing/dp/test_abr_and_nta_api.py`, `DROPS.md`, `TRACKS.md`（**本番 D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **決定的 OCR / 旧字体補正ルール追加（`pipeline/cleansing/address.py`）**: 旧字体 `靑`（U+9751）→ `青` 正規化、先頭孤立数字除去（`1 東京都港区...`）、および決定的 OCR 補正 7 ルール（`東喜喜→東京都`、`睛海→晴海`、`E本橋→日本橋`、`箱崎町→日本橋箱崎町`、`日本橋石町→日本橋本石町`、`日本橋大社馬町→日本橋大伝馬町`、`日本橋法形町→日本橋人形町`）を追加。
  2. **L2 追加修復・Stage 4 再構築**: `scripts/repair_bare_ward_addresses.py` を拡張し、`base.db` 候補 `728` 行から **`45` 行**を追加修復（`form_01_cover: 2`, `form_07_donations: 4`, `form_14_ordinary_expenses: 13`, `form_15_political_expenses: 26`）。Stage 4 再構築（`142.49s`）で **`dining_venues` の東京23区→他県政令市区誤変換を `0` 件化**（`67 → 1 → 0` 件、`ビアンクレール`・`炬屋`・`ちゃんこ玉海力赤坂店` すべて `東京都`・東京座標へ修正、`1,977 / 2,027` 店地図プロット済）、`core_expense_lines` `大阪府大阪市港区`＋東京港区町名 **`0` 行**（`1,194 → 3 → 0` 行）。
  3. **検証・本番反映**: `test_abr_and_nta_api.py`＋`test_dining_venues.py` **`11/11` 合格**、`https://fundmesh.sibw.dev/` へ本番 D1 操作なしでデプロイ。

### 【Drop 154】`[DP]` Muse 実務 SOP v2 出力形式補足 & `Description` シート再同期（2026-12-25）
- **主な変更対象**: `pipeline/gemini_summary_verifier.py`, `pipeline/cleansing/dictionaries/prefecture_format_notes.json`, `testing/dp/test_gemini_summary_verifier.py`, `TRACKS.md`, `DROPS.md`（**外部有料 API 呼出ゼロ `\$0` / 本番デプロイなし**）
- **到達成果・定量数値**:
  1. **SOP v2 出力契約の後方互換統合（`pipeline/gemini_summary_verifier.py`）**:
     - `SYSTEM_INSTRUCTION` ルール 15 に分冊（`needs_part2`）時の U/V `null`・逆算禁止を明記し、`出力ステータス規約（Muse 出力形式補足準拠）`（`status` / `source_pages` / `checks`）を追加。
     - `build_response_schema()` は既存 `ALL_18_KEYS`・`R7_verified.json` 互換キー名を維持したまま、任意・nullable の `status`（`ok` / `source_error_corrected` / `needs_part2` / `unreadable`）、`source_pages`（`sono2`, `sono3`, `sono4`, `sono5`, `sono6`, `sono13`）、`checks`（6 会計恒等式真偽値）を `additionalProperties` なしで拡張。
     - `evaluate_safety_guards()` / `extract_guard_types()` / `should_skip_tier2_for_guard()` を拡張し、全 18 項目が 6 式一致していても `status="needs_part2"`・`status="unreadable"` は `guard_reject` として Muse 送りへ誘導（`needs_part2` は Tier 2 スキップ、`unreadable` は高解像度 Tier 2 へ昇格）。`verify_single_report()`・`evaluate_batch_output_rows()` で `model_status`・`source_pages` を保持。
  2. **Muse `Description` タブ再同期（`prefecture_format_notes.json`）**:
     - `sync_prefecture_format_notes_from_sheet()` の読取範囲を `A31:H200 → A31:H300` へ拡張し、`--sync-pref-notes` を実行。
     - **`89 → 91` エントリ**（`47` 自治体維持・既存欠落ゼロ）へ更新し、新規 **`aomori_format_print`**（青森県様式の印字変種・確認例: 行1243）・**`kagoshima_format_14_print`**（鹿児島県第14号様式の印字変種・確認例: 行1224）を取り込み。
  3. **検証結果**: `testing/dp/test_gemini_summary_verifier.py` **`16/16` OK**（`0.055s`）、`testing/run_test_suite.py --skip-live-abr` **`scope=all` PASS**（`19.12s`）。

### 【Drop 153】`[DP]`/`[FM]` ABR 都道府県省略区名ガード実装 & `base.db` L2 `3,527` 行修復・本番反映（2026-12-25）
- **主な変更対象**: `pipeline/cleansing/abr_geocoder.py`, `scripts/repair_bare_ward_addresses.py`, `testing/dp/test_abr_and_nta_api.py`, `DROPS.md`, `TRACKS.md`（**本番 D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **ABR 都道府県省略区名ガード（`abr_geocoder.py`）**: 収支報告書で「東京都」が省略され `港区` / `中央区` / `北区` から始まる住所が大阪市・名古屋市・京都市・岡山市へ誤解決される問題に対し、`東京都` 前置での ABR 照会と `match_level` / 町名長を比較して厳密に精度が向上する場合のみ採用するガードを追加（非東京の実在住所の誤上書きゼロ）。
  2. **L2 既存誤解決行の一括修復（`scripts/repair_bare_ward_addresses.py`）**: `form_01_cover`〜`form_16_grants_detail` の候補 `3,775` 行から **`3,527` 行**を修復（OCR ゼロ・WAL 50 件分割コミット・`match_level >= 4` 衝突 `0` 件）。
  3. **Stage 4 再構築・`dining_venues` 改善**: `dining_venues` の東京23区→他県政令市区誤変換を **`67 → 1` 件（`-98.5%`）**へ削減（`大阪府大阪市港区` `52 → 0`、`愛知県名古屋市港区` `2 → 0`、`大阪府大阪市中央区` `13 → 1`、`東京都` `952 → 997` 店 / `大阪府` `164 → 98` 店、`1,978 / 2,029` 店地図プロット済）。`core_expense_lines` `大阪府大阪市港区` `1,194 → 3` 行、`core_income_lines` `477 → 2` 行。
  4. **検証・本番反映**: `test_abr_and_nta_api.py`＋`test_dining_venues.py` `10/10` 合格、`https://fundmesh.sibw.dev/` へ本番 D1 操作なしでデプロイ。

### 【Drop 152】`[DP]`/`[FM]` Phase 4 Wave 2：P6 `資金管理団体` `875` 件 Batch API 検証（2026-12-25）
- **主な変更対象**: `seijishikin_overrides/R7_verified.json`, `seijishikin_summary.js`, `data/giin/member_name_db.json`, `data/quality_priority_matrix_history.json`, `TRACKS.md`, `DROPS.md`（**実費 `\$7.675941` / 本番デプロイなし**）
- **到達成果・定量数値**:
  1. **Muse シート拡張**: `gsheets mutate raw-batch` により `Muse` タブ行数を `1,257 → 2,000` 行へ拡張。
  2. **P6 `資金管理団体` `875` 報告書 Batch API 検証（`gemini-helium`・`--batch --side-specific`・上限 `\$10.00`・`--to-muse-sheet` なし）**:
     - **Tier 1**（`batches/t9f7p99cuejjl5z8qenqwehf17tecruvrqfr`、`minimal/MEDIUM`、`1,506` 頁、`inc_only=637 / exp_only=102 / full=136`）: **`417` pass** / **`224` Tier 2 スキップ** / `234` 昇格 — **`\$4.62006`**。
     - **Tier 2**（`batches/psr4xxpopxogpvo98r9p728wa0zhddsmhz71`、`high/HIGH`、`593` 頁）: **`154` pass**（うち案 A 18 項目完全一致昇格 **`47` 件**） / `80` 未通過 — **`\$3.05588`**。
     - **合計**: **`571 / 875 (65.3%)` `R7_verified.json` 自動反映**（**`identity_fail = 0` 件**）、**`304` 件** `[GeminiFallback]` を **Muse シート `1258〜1561` 行**へ追記完了（`all_zero_guard: 177` / `tier1 zero_vs_positive_db: 71` / `tier2 magnitude_ratio: 46` / `tier2 parse_fail: 10`）。総実費 **`\$7.675941`**（平均 **`\$0.00877/件`**）。ログ: `D:\local_data\Giin\private\gemini_verify\verify_20261225_090816.{jsonl,csv}`。
  3. **Stage 4 SSoT 再構築（`147.72s`）・ローカル FundMesh 同期（`464.88s` / `651` バッチ・`258,481` 行）後メトリクス（団体ベース）**:
     - `overrides_applied`: `1,787 → 2,358`、**`0円完全一致`**: `14,433 → 15,004 / 21,262 (70.6%, +571・70% 突破)`、全体調整中: `6,779 → 6,208 / 20,714 (30.0%, -571)`。
     - **P6 `資金管理団体` 調整中率**: `876 → 305 / 3,897`（**`22.5% → 7.8%`**、`304` 件 Muse 確認待ち）。
     - P5: `849 → 689 (25.5%)`、P7: `74 → 58 (7.4%)`、P8: `3,675 → 3,120 (26.0%)`。`>=1,000万円 = 0`・`P3 >=100万円 = 0`・`C1 = 0 / 998` 維持。
  4. **検証結果**: `testing/run_test_suite.py --skip-live-abr` **`scope=all` PASS**（`19.01s`、全 `178` Python ファイル `py_compile` OK）。

### 【Drop 151】`[DP]`/`[FM]` `/venues` 飲食店全件 GSI ジオコード化 & `@googlemaps/markerclusterer` 導入・本番反映（2026-12-25）
- **主な変更対象**: `pipeline/dining_venues.py`, `fundmesh/package.json`, `fundmesh/package-lock.json`, `fundmesh/src/components/VenuesView.tsx`, `DROPS.md`, `TRACKS.md`（**本番 D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **全件 GSI ジオコード化（`pipeline/dining_venues.py`）**: `max_gsi_venues` 既定上限（`250` 件）を撤廃（`None`）し、`100` 件毎のキャッシュ原子的フラッシュを追加。`gsi_geocode_cache.json` `1,811` 件（ヒット `1,776` 件・`98.1%`）を永続化し、`dining_venues` の地図プロット数を **`247 → 2,001 / 2,052` 店（`97.5%`）**へ拡大（東京 `952/952`・大阪 `164/164`・福岡 `92/92`・神奈川 `88/88` 等）。
  2. **クライアント側クラスタリング導入（`VenuesView.tsx`）**: `120` 件描画キャップを撤廃し、`@googlemaps/markerclusterer`＋`AdvancedMarkerElement`＋`PinElement` で全 `2,001` 件を API 課金増ゼロで描画。選択店舗は独立アンバーピン＋`InfoWindow` で常時最前面表示。
  3. **検証・本番反映**: `testing/dp/test_dining_venues.py` `4/4` 合格、Vitest `10` ファイル / `50` テスト合格、`npm run build` Exit `0`、ローカルブラウザ検証（全 `2,001` 店クラスタ表示・都道府県絞り込み・ピン選択ズーム）通過、`https://fundmesh.sibw.dev/` へ本番 D1 操作なしでデプロイ。

### 【Drop 150】`[DP]`/`[FM]` Phase 4 Wave 1：残余 P3 Batch API 検証（`259` 件）& Drop 140 案 A 厳密昇格（`10` 件）（2026-12-25）
- **主な変更対象**: `seijishikin_overrides/R7_verified.json`, `seijishikin_summary.js`, `data/giin/member_name_db.json`, `data/quality_priority_matrix_history.json`, `TRACKS.md`, `DROPS.md`（**実費 `\$2.165256` / 本番デプロイなし**）
- **到達成果・定量数値**:
  1. **Drop 140 既存ログ案 A 厳密 18 項目一致昇格（`\$0`）**:
     - `can_promote_crosschecked_magnitude` 厳密判定により **`10` 件**（`UID=[300, 912, 1200, 4475, 9956, 10287, 10938, 12350, 14160, 20472]`）を `R7_verified.json` へ反映。`UID=10090` は Tier 1（`ordinary=5,757 / political=655,794`）と Tier 2（`ordinary=57,577 / political=603,974`）の不一致を検知し安全に Muse 維持（残 `5` 件）。
  2. **残余 P3 未送付 `259` 報告書 Batch API 検証（`gemini-helium`・`--batch --side-specific`・上限 `\$3.50`）**:
     - **Tier 1**（`batches/3vexulokr08oj998pc3qs2bnj89tj4ru3vzx`、`minimal/MEDIUM`、`578` 頁、`inc_only=194 / exp_only=44 / full=21`）: **`180` pass** / **`45` Tier 2 スキップ**（`all_zero`/`zero_vs_positive_db`・鹿児島等の空枠 `20` 円ノイズ） / `34` 昇格、**`\$1.536580`**。
     - **Tier 2**（`batches/ai43iz6lg7i044f7m66nv7fdn1c148fi4km8`、`high/HIGH`、`113` 頁）: **`27` pass** / **`7` `guard_reject`**（全件 `t1_eq_t2=False`）、**`\$0.628676`**。
     - **合計**: **`207 / 259 (79.9%)` 自動反映**（**`identity_fail = 0` 件**）、**`52` 件** `[GeminiFallback]` を **Muse シート `1206〜1257` 行**へ追記確認済。総実費 **`\$2.165256`**（平均 **`\$0.00836/件`**）。ログ: `D:\local_data\Giin\private\gemini_verify\verify_20261225_083318.{jsonl,csv}`。
     - ※ 末尾の任意ミラー（`--to-muse-sheet` で通過済 `207` 件を `A1258:AF1464` へ転記）はシート上限（`1,257` 行）で停止したが、`R7_verified.json` 反映・`52` 件 Muse 追記とも完了確認済。
  3. **Stage 4 SSoT 再構築（`242.53s`）・ローカル FundMesh 同期（`524.61s` / `649` バッチ・`257,874` 行）後メトリクス（団体ベース）**:
     - `overrides_applied`: `1,575 → 1,787`、**`0円完全一致`**: `14,216 → 14,433 / 21,262 (67.9%, +217)`、全体調整中: `6,990 → 6,779 / 20,714 (32.7%, -211)`。
     - **P3 `国会議員関係政治団体` 調整中率**: `268 → 57 / 2,813`（**`9.5% → 2.0%`**、`1号: 0.9%`・`1号・2号: 0.2%`・`2号: 2.7%`・`P3 ∩ P4` 重複 `128 → 7`・全 `57` 件 Muse 確認待ち）。
     - `>=1,000万円 = 0`（`max_diff = ¥9,999,994`）・`P3 >=100万円 = 0`・`C1 = 0 / 998` 維持。P4: `3,151 → 3,030`、P7: `85 → 74`、P8: `3,754 → 3,675`。
  4. **検証結果**: `testing/run_test_suite.py --skip-live-abr` **`scope=all` PASS**（`22.08s`、全 `178` Python ファイル `py_compile` OK）。

### 【Drop 149】`[FM]` ナビ・見出し・共有文言の「会合・飲食店」→「飲食店」変更 & 食べログリンク完全撤去・本番反映（2026-12-25）
- **主な変更対象**: `fundmesh/src/components/RouteNav.tsx`, `fundmesh/src/components/VenuesView.tsx`, `fundmesh/src/lib/venues.ts`, `fundmesh/src/lib/api.ts`, `fundmesh/src/lib/__tests__/venues.test.ts`, `TRACKS.md`, `DROPS.md`（**本番 D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **表記変更**: ナビタブ（`RouteNav.tsx`）、ヘッダーサブタイトル（`VenuesView.tsx`）、X 共有文言（`venues.ts`）、エラーメッセージ（`api.ts`）の `会合・飲食店` を `飲食店` へ統一（`h1` の「会合費・飲食費のよく使われる飲食店」および説明文は集計対象の説明のため維持）。
  2. **食べログリンク撤去**: 一覧カードおよび詳細カードの食べログリンクと `buildTabelogSearchUrl` を削除し、テストも更新（`fundmesh/src` 全 29 ファイルで `会合・飲食店`・`食べログ`・`tabelog` **0 件**）。
  3. **検証・本番反映**: Vitest **10 ファイル / 50 テスト合格**、`npm run build` Exit `0`、ローカルブラウザ検証（デスクトップ `1280×800`・スマホ `375×812`・コンソール/HTTP エラー 0 件）、`https://fundmesh.sibw.dev/` へ本番 D1 操作なしでデプロイ。

### 【Drop 148】`[FM]`/`[GI]` ツール名「メクル（Mekuru） — 政治資金フロー可視化」変更・フィルタ簡素化・スマホナビ修正・ヘッダー折りたたみ・読込統計最下部移動 & 本番反映（2026-12-25）
- **主な変更対象**: `fundmesh/src/lib/useHeaderCollapsed.ts`（新規）, `fundmesh/src/components/RouteNav.tsx`, `fundmesh/src/components/HeaderBar.tsx`, `fundmesh/src/App.tsx`, `fundmesh/src/components/DataQualityView.tsx`, `fundmesh/src/components/DonorAnalyticsView.tsx`, `fundmesh/src/components/VenuesView.tsx`, `fundmesh/src/components/__tests__/DataQualityView.test.tsx`, `fundmesh/index.html`, `index.html`, `app.js`, `TRACKS.md`, `DROPS.md`（**本番 D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **ツール名統一**: `fundmesh/src/lib/useHeaderCollapsed.ts` に `HEADER_BRAND_TITLE`（`メクル（Mekuru）`）・`HEADER_BRAND_TAGLINE`（`政治資金フロー可視化`）を定義し、全 4 ビュー・`fundmesh/index.html`（`<title>` / `og:title` / `og:site_name`）・Giin 側相互リンク（`index.html` / `app.js`）へ反映（`fundmesh/src`・`fundmesh/index.html` 全 30 ファイルで旧名称 `0 件`）。
  2. **区分選択フィルタ 3 種廃止**: `HeaderBar.tsx` から `政党`・`収入・支出`・`支出区分` を削除し、`App.tsx` の URL `?party=` / `?flow=` 読込・書込および不要 `parties` state・props を整理（年度・金額下限・個人・エッジ・リセットは維持）。
  3. **スマホナビ見切れ解消**: `RouteNav.tsx` で `sm`（640px）未満を幅いっぱい等幅 4 タブ・アイコン非表示・`text-[11px]` とし、`375×812` の全 4 ルートで 1 行収まりを確認。
  4. **上部メニュー折りたたみ（全 4 ページ共通）**: `useHeaderCollapsed()`（`localStorage`: `mekuru_header_collapsed`）を追加。折りたたみ時は 1 行（ロゴ・`メクル（Mekuru）`・展開ボタン、資金フローのみデータ品質ページへの ⚠ ボタン付）へ縮小し、リロード後も状態を保持。
  5. **読込統計の最下部移動**: 資金フローページの `読込済 (全体俯瞰 (Tier 1)): Nノード / Mエッジ` をヘッダーから外し、`#load-stats-footer` として画面最下部中央へ薄く表示。
  6. **検証・本番反映**: Vitest **10 ファイル / 50 テスト合格**、`npm run build` Exit `0`、`testing/run_test_suite.py --scope giin` **Gate 1〜4 合格**、ローカルブラウザ検証（デスクトップ `1280×800`・スマホ `375×812`・全 4 ルート・コンソール/HTTP エラー 0 件）、GitHub Actions `ci-tests.yml`（Run ID `51685770425`）両ジョブ合格。本番デプロイ（**本番 D1 操作ゼロ**）:
     - **FundMesh (`https://fundmesh.sibw.dev/`)**: Current Version ID **`0efd8e04-a27a-4bd0-93da-66305cf5b5f5`**（`verify:public`: 173 ファイル / 個人匿名化 132,507 件確認、`/assets/index-CGrmJLl8.js` 配信・API キー埋込確認済）
     - **Giin (`https://giin.sibw.dev/`)**: Cloudflare Pages **`https://cea9e82a.giin-sibw.pages.dev`**（8 ファイル / 2.79 MiB）

### 【Drop 147】`[DP]`/`[GI]`/`[FM]` `AGENTS.md` に SpannerCG / ローカル Spanner Omni 活用規約（4.3 節）を追加（2026-12-25）
- **主な変更対象**: `AGENTS.md`, `DROPS.md`
- **到達成果**:
  1. 全セッションで構築済みの SpannerCG コードグラフ（`spannercg.json` / ローカル Spanner Omni `localhost:15000` / グローバル `mcp_config.json` `--path D:\dev\Giin`）を確実に活用するため、`AGENTS.md` §4.3 として探索時の `spannercg_explore` 優先利用（英語シンボル・ファイル名指定）・`spannercg sync` 差分同期・共有 `spannercg-omni` コンテナ保護および WSL2 停止時復旧手順を明文化。

### 【Drop 146】`[DP]`/`[FM]` 任意 Wave 3C ローカル再 OCR＋`f13.expense_grand_total` 膨張ガード＋L2 カスケード（2026-12-25）
- **主な変更対象**: `pipeline/base_db/reconcile_summary.py`, `scripts/reocr_100m_targets.py`, `testing/dp/test_cr_ba_05_l0_preprocessing.py`, `seijishikin_summary.js`, `data/giin/member_name_db.json`, `data/quality_priority_matrix_history.json`, `TRACKS.md`, `DROPS.md`（**外部 API コスト `\$0`・本番デプロイなし・`R7_verified.json` `1,485` 件除外**）
- **到達成果・定量数値**:
  1. **`f13.expense_grand_total` 5 倍膨張ガード & SSoT 優先順位統一**:
     - `pipeline/base_db/reconcile_summary.py`（`sanitize_form02_impossible_amounts`）: `expense_grand_total >= 10,000,000` かつ `!= ord + pol` かつ `f2.total_expense` / `ord+pol` 双方の 5 倍以上の場合に `None` へクリア（`f13_grand_ge_10M_5x_inflated_vs_f2_and_bd`）。非検証 `>=10M` 全 `1,263` 件監査で鹿児島 `UID=21016`（`12,291,525`）・`UID=21258`（`11,121,810`）を正確にクリア。
     - `scripts/reocr_100m_targets.py`: `compute_effective_summary_diff` の `te` 優先順位を `v_base_report_summary`（`COALESCE(f13.expense_grand_total, f2.total_expense)`）と一致させ、`--exclude-pref` / `--exclude-p3-p6` 逆フィルタを追加。
  2. **Wave 3C 再 OCR 実行結果（`npu:1,gpu:1,cpu:4`・`--skip-pass-b`・エラー `0` 件・`\$0`）**:
     - **Wave 3C-1**（上位 10 県以外・非 P3/P6・`1万〜100万円` `2,378` 件）: 改善 **`928 (39.0%)`**、`exact0=241 (10.1%)`、`-¥142,808,570`（`3,815.9s` / `1.60s/件`）。
     - **Wave 3C-2**（全県・非 P3/P6・`1万円未満` `2,493` 件）: 改善 **`575 (23.1%)`**、`exact0=279 (11.2%)`、`-¥530,839`（`3,637.9s` / `1.46s/件`）。
     - **Wave 3C 累計**: **`4,871` 件** → 改善 **`1,503` 件**・`exact0=520` 件・乖離削減 **`-¥143,339,409`**。
     - **L2 カスケード**（`run_l2_repairs.py --execute` / `79.5s`）: 改善 **`10` 件**・`exact0=+7` 件・`-¥1,296,632`。
  3. **Stage 4 SSoT 再構築（`744.54s`）・ローカル FundMesh 同期（`585.62s` / `653` バッチ・`259,071` 行）後メトリクス（団体ベース）**:
     - **`0円完全一致`**: `13,688 → 14,216 / 21,262 (66.9%, +528)`、全体調整中: `7,511 → 6,990 / 20,714 (33.7%, -521・7,000 団体割れ)`。
     - **`>=1,000万円`**: `2 → 0` 件（`max_diff = ¥9,999,994` 復帰）、`P3 >=100万円 = 0`、`C1 = 0 / 998` 維持。
     - P4: `3,271 → 3,151 / 7,900 (39.9%, -120)`、P5: `904 → 849 / 2,707 (31.4%, -55)`、P7: `86 → 85 / 787 (10.8%)`、P8: `4,154 → 3,754 / 12,011 (31.3%, -400)`。
  4. **検証結果**: `test_cr_ba_05_l0_preprocessing.py` **`9/9` PASS**、`test_summary_top10_fixes.py` **`22/22` PASS**、`testing/run_test_suite.py --skip-live-abr` **`scope=all` PASS**（`30.34s`、全 `178` Python ファイル `py_compile` OK）。

### 【Drop 145】`[DP]`/`[GI]`/`[FM]` SpannerCG ローカル Spanner Omni 導入 & Antigravity MCP 連携（2026-12-24）
- **主な変更対象**: `spannercg.json`（新規）, `.gitignore`, `DROPS.md`
- **到達成果**:
  1. Windows + WSL2 `Ubuntu`（`networkingMode=mirrored`）へ Docker Engine を導入し、ローカル Spanner Omni コンテナ（`spannercg-omni` / 永続ボリューム `spannercg-omni:/spanner` / `--network host`）を起動・疎通確認。
  2. `@google-cloud/spannercg` v`0.1.19` を導入し、`spannercg setup --backend omni`・`census`・`index --store-source` により `sibw-dev/Giin`（218 ファイル / 5,201 シンボル / 15,976 関係）をインデックス化。
  3. リポジトリ自動バインド用の `spannercg.json`（`{"repoId": "sibw-dev/Giin"}`・クラウド座標/機密情報なし）を追加し、`.gitignore` へ `.spannercg/` を除外追記。Antigravity MCP 設定（`mcp_config.json` `--path D:\dev\Giin`）および `spannercg_list_repos` / `spannercg_explore` の動作を確認。

### 【Drop 144】`[DP]`/`[FM]` `/quality` 属性別・優先順位別 Matrix 表・時系列推移折れ線グラフ・MECE 4区分積み上げ面グラフ追加 & 本番反映（2026-12-24）
- **主な変更対象**: `data/quality_priority_matrix_history.json`（新規）, `pipeline/exporters.py`, `testing/dp/test_quality_priority_matrix_history.py`（新規）, `fundmesh/scripts/export_from_giin.py`, `fundmesh/scripts/test_analytics_and_quality.py`, `fundmesh/src/types/graph.ts`, `fundmesh/src/components/DataQualityView.tsx`, `fundmesh/src/components/PriorityMatrixTrendChart.tsx`（新規）, `fundmesh/src/components/MeceStackedAreaChart.tsx`（新規）, `fundmesh/src/components/__tests__/DataQualityView.test.tsx`, `TRACKS.md`, `DROPS.md`（**本番 D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **SSoT 履歴・片方向エクスポート**: `data/quality_priority_matrix_history.json` に Git 履歴実測 5 時点（`12/22 Drop 129`〜`12/24 Drop 143`）を収録し、`pipeline/exporters.py` へ `quality_priority_matrix`・`quality_priority_matrix_history`（自動追記・重複抑止）・`quality_mece_history`（`_compute_live_mece_rows()` による最新 6 階層算出）を実装。`fundmesh/scripts/export_from_giin.py` により `data_quality_R7.json` へ `priority_matrix` / `priority_matrix_history` / `mece_history` を出力。
  2. **時系列推移グラフ（`PriorityMatrixTrendChart.tsx`）**: `調整中率 (%)` / `カバー率 (%)` / `収支一致団体数` 指標切替、P1〜P8 チップ（既定 P3〜P8）、増減サマリーカード、時点クリック/ホバー縦ガイド線＆前回比詳細バーを実装。
  3. **MECE 4区分 積み上げ面グラフ（`MeceStackedAreaChart.tsx`）**: 各区分色相内で高品質ほど濃い色（最濃＝`収支一致・突合ペア一致・要解消なし` → `収支一致・要解消なし` → `収支一致・突合残` → `データ調整中` → `0円除外` → 最淡＝`未データ化`）の 6 段階濃淡グラデーションで表示。`実数 (団体数)` / `構成比 (%)` 切替、4 区分フィルタ、`未データ化を含める` トグル、選択時点 6 階層内訳テーブルを実装（Drop 143 実測: 合計 **53,606** 団体）。
  4. **検証・本番反映**: DP・FundMesh 全単体テスト合格（`test_quality_priority_matrix_history.py` **3/3**、Vitest **49/49**）、匿名化アセット検証（`verify:public`）合格、`https://fundmesh.sibw.dev/` へ本番 D1 操作なしでデプロイ。

### 【Drop 143】`[DP]`/`[FM]` 低コスト全件整備 Phase 3（`CR-BA-05`）：L0 画像前処理強化＋対象頁限定ローカル再 OCR＋L2 カスケード（2026-12-24）
- **主な変更対象**: `pipeline/column_constraints.py`, `pipeline/extractor.py`, `scripts/reocr_100m_targets.py`, `testing/dp/test_cr_ba_05_l0_preprocessing.py`（新規）, `TRACKS.md`, `DROPS.md`（**外部 API コスト `\$0`・本番デプロイなし・`R7_verified.json` `1,485` 件除外**）
- **到達成果・定量数値**:
  1. **L0 画像前処理 & PARSeq ロジットマスク強化（`CR-BA-05`）**:
     - `pipeline/column_constraints.py`: 数字単枠専用プロファイル `"single_digit"`（`0-9` / `０-９`）を追加。
     - `pipeline/extractor.py`: `remove_dashed_vertical_lines` に 3 セグメント短縦破線除去パスを追加（`n_segs >= 3 and ink_rows <= 0.78` ガードで数字 `'1'` 保護）、`detect_table_cells` の `tall_gap`（`max(105, int(h * 0.032))`）・`min_sub_h`（`max(28, int(h * 0.011))`）を引き下げ結合セル内点線横罫線を分割。`_infer_summary_column_profiles` を新設し、`extract_structured_form_page`（`form_no in (2, 13)`）で `"single_digit"` / `"amount"` プロファイルを配線（見出し行・中段見出し行・`備考`・`党費/会費` 員数 `"人"`・広幅枠の安全ガード付き）。
  2. **`scripts/reocr_100m_targets.py` 拡張・高速化**:
     - 収入片側不一致（`exp_diff == 0`）時の無駄な `form_13` スキャンを除去し、`page_jobs.form_no=2` を優先参照。`--pref`, `--diet-related-only`, `--fund-management-only`, `--include-verified`（既定除外）, `--workers-spec`（マルチプロセス OpenVINO）、`p0` 取得時の隣接頁スキップ、`--skip-pass-b` を追加。
  3. **再 OCR 実行結果（`npu:1,gpu:1,cpu:4`・50 件分割コミット・非退行 `SAVEPOINT`・エラー `0` 件・`\$0`）**:
     - **パイロット（50 件 `--dry-run`・県 `42,34,22,46`）**: 改善 `28/50 (56.0%)`、`exact0=4`、`-¥72,033,253`（`252.2s` / `5.04s/件`）。
     - **Wave 3A-1（P3 `273` 件）**: 改善 `16 (5.9%)`、`exact0=3`、`-¥100,162`（`506.1s` / `1.85s/件`）。
     - **Wave 3A-2（P6 `992` 件・`--skip-pass-b`）**: 改善 `383 (38.6%)`、`exact0=116 (11.7%)`、`-¥163,781,073`（`1,280.1s` / `1.29s/件`）。
     - **Wave 3B-1（`100万〜1,000万円` `1,103` 件・`--skip-pass-b`）**: 改善 `495 (44.9%)`、`exact0=76 (6.9%)`、`-¥891,097,636`（`1,787.5s` / `1.62s/件`）。
     - **Wave 3B-2（上位 10 県 `46,34,31,01,42,41,21,06,11,22`・`1万〜100万円` `945` 件・`--skip-pass-b`）**: 改善 `332 (35.1%)`、`exact0=37 (3.9%)`、`-¥43,034,646`（`1,132.0s` / `1.20s/件`）。
     - **再 OCR 累計**: 延べ **`3,313` 件** → 改善 **`1,226` 件**・`exact0=232` 件・乖離削減 **`-¥1,098,013,517`（-¥10.98 億）**。
     - **L2 修復カスケード（`run_l2_repairs.py --execute` / `81.14s`）**: 改善 **`5` 件**・`exact0=+3` 件・乖離削減 **`-¥103,652,357`（-¥1.04 億）**。
  4. **Stage 4 SSoT 再構築・ローカル FundMesh 同期後メトリクス（団体ベース）**:
     - **`0円完全一致`**: `13,444 → 13,688 / 21,262 (64.4%, +244)`、全体調整中: `7,755 → 7,511 / 20,714 (36.3%, -244)`。
     - P3: `271 → 268 / 2,813 (9.5%)`、P4: `3,308 → 3,271 / 7,900 (41.4%)`、P6: `999 → 876 / 3,897 (22.5%, -123)`、P8: `4,359 → 4,154 / 12,011 (34.6%, -205)`、`P3 ∩ P4` 重複: `131 → 128`、`C1=0 / 998` 維持。
     - **補足（`>=1,000万円` `2` 件）**: 鹿児島県 `UID=21016`（`td=¥12,194,847`）・`UID=21258`（`td=¥11,121,185`）が Stage 4 `core_etl` にて `f2.total_expense`（`UID=21258` は `136+144=280` 完全一致）より `f13.expense_grand_total` を優先採用したため表面上 `>=10M` に浮上。次工程で優先度ガードを点検予定。
  5. **残余（任意 Wave 3C `\$0`）**: 上位 10 県以外の `1万〜100万円` 帯および `<1万円` 帯（`3,179` 件）。
  6. **検証結果**: `test_cr_ba_05_l0_preprocessing.py` **`7/7` PASS**、`testing/run_test_suite.py --skip-live-abr` **`scope=all` PASS**（`29.84s`、全 `177` Python ファイル `py_compile` OK）。

### 【Drop 142】`[DP]`/`[FM]` 低コスト全件整備 Phase 2：決定的 L2 修復 7 ルール実装・全量適用（2026-12-24）
- **主な変更対象**: `pipeline/forms/summary.py`, `pipeline/base_db/reconcile_summary.py`, `scripts/run_l2_repairs.py`（新規）, `testing/dp/test_phase2_l2_repairs.py`（新規）, `seijishikin_summary.js`, `data/giin/member_name_db.json`, `TRACKS.md`, `DROPS.md`（**OCR ゼロ・外部 API コスト `\$0`・本番デプロイなし**）
- **到達成果・定量数値**:
  1. **決定的 L2 修復 7 ルール実装（`L2-1`〜`L2-7`）**:
     - `L2-1`（`pipeline/forms/summary.py`）: 三重県等の番号付き行コード様式（`1/2/3/4/5` 列が金額前に混入し `20/30/40/50` 化）を検出し除去再パース。
     - `L2-2`（`M2`）: `E+F≠G` かつ `G-E==inc_bd`（過剰決定一致）。
     - `L2-3`（`N2`）: `G-H≠I` かつ `G-I==exp_bd`（`form_13.expense_grand_total>0` 非破壊ガード付き）。
     - `L2-4`（`P1/P2`）: 単一非ゼロ寄附区分の小計/合計一致復元＆寄附小計/合計とも 0 かつ `form_07` 明細 0 円時のノイズ除去。
     - `L2-5`（`Q`）: `form_13` 片側が `H` 一致かつ相手側内訳・明細とも 0 円時の混入ノイズ除去。
     - `L2-6`（`R1/R2`）: `E+F==G` / `G-H==I` 確定下で一意の 1 項目のみ先頭罫線桁 `1/4/7` 除去。
     - `L2-7`（`S`）: `E+F==G` 確定下で明細裏付のない 10 べき乗空枠ノイズ除去。
  2. **非退行 `SAVEPOINT` 実行結果（`run_l2_repairs.py --execute` / `45.19s`、`R7_verified.json` 非接触、バックアップ `20261224_042759`）**:
     - 対象 `7,983` 件 → 改善 **`304` 件**（Pass 1 行コード `58` / Pass 2 ルール `247`）、`0円完全一致` 獲得 **`+180` 件**（Stage 4 統合後 **`+183` 件**）、乖離削減 **`¥273,411,364`（¥2.73 億）**。
     - 主な内訳: `M2: 65` / `L2-1: 58` / `N2: 50` / `P1(sub): 41` / `P1(tot): 32` / `R1: 29` / `R2: 17` / `raw再抽出: 6` / `P2: 6` / `S: 6` / `Q: 1`。
  3. **Stage 4 SSoT 再構築・数値改善（団体ベース）**:
     - **`0円完全一致`**: `13,261 → 13,444 / 21,262 (63.2%, +183)`、全体調整中: `7,936 → 7,755 / 20,714 (37.4%, -181)`。
     - P3: `278 → 271 / 2,813 (9.6%)`、P4: `3,372 → 3,308 / 7,900 (41.9%)`、P6: `1,019 → 999 / 3,897 (25.6%・1,000 件割れ)`、P8: `4,476 → 4,359 / 12,011 (36.3%)`。
  4. **検証結果**: `test_phase2_l2_repairs.py` + `test_drop122_l2_repairs.py` + `test_phase_a_l2_repairs.py` **`27/27` PASS**、`testing/run_test_suite.py --skip-live-abr` **`scope=all` PASS**（`23.45s`）。

### 【Drop 141】`[DP]` 低コスト全件整備 Phase 1：Tier 2 無駄省き・案 A ガード最適化 & `TRACKS.md` 5 Phase 方針改定（2026-12-23）
- **主な変更対象**: `pipeline/gemini_summary_verifier.py`, `scripts/verify_reports_gemini.py`, `testing/dp/test_gemini_summary_verifier.py`, `TRACKS.md`, `DROPS.md`（**オフライン検証完了・外部 API コスト `\$0`**）
- **到達成果・定量数値**:
  1. **構造化 `guard_types` & Tier 2 無駄省き**:
     - `evaluate_safety_guards` へ `guard_types`（`all_zero`, `zero_vs_positive_db`, `magnitude_ratio`）を追加し、旧 JSONL 互換の `extract_guard_types` を整備。
     - `should_skip_tier2_for_guard` を追加し、`all_zero` / `zero_vs_positive_db` を含む `guard_reject` は同期・Batch 両ルートで **Tier 2 をスキップし即 Muse 送り**へ変更。
  2. **案 A `magnitude_ratio` 2 段階独立一致昇格ガード**:
     - `can_promote_crosschecked_magnitude` を追加し、Tier 1・Tier 2 双方が 6 会計恒等式通過＋`guard_types == {"magnitude_ratio"}` のみ＋**全 18 項目 1 円単位完全一致**時のみ `pass`（`guard_promoted=True`）へ昇格。`--no-crosscheck-promote-magnitude` で無効化可。
  3. **Drop 140 JSONL オフライン再生検証（`verify_20261223_122944.jsonl`、`\$0`）**:
     - `t1_pass=97`、`t2_pass=11`、**`promoted_mag=11`**、**`skipped_t2=2`**（`UID=7028`, `UID=20412`）→ 合計通過 **`108 → 119 / 123 (96.7%)`**、Muse 送り **`15 → 4 / 123 (3.25%)`**（`UID=4038`, `UID=4409`, `UID=7028`, `UID=20412`）。
  4. **`TRACKS.md` 進行方針改定（5 Phase 体制・案 A／案 1）**:
     - Phase 1（完了）→ Phase 2（L2 修復 `\$0`）→ Phase 3（`CR-BA-05` L0 強化・対象頁再 OCR `\$0`）→ Phase 4（残余 P3 Batch 検証→P4/P6→全体）＆ Phase 5（強化済 L0 で P7 `1,718` 団体→P8 `27,545` 団体ローカル OCR `\$0`）へ更新。
  5. **検証結果**: `test_gemini_summary_verifier.py` **`14/14` PASS**（`0.399s`）、`testing/run_test_suite.py --skip-live-abr` **`scope=all` PASS**（`31.67s`）。

### 【Drop 140】`[DP]`/`[FM]` Gemini Batch API（50% OFF）ルート＋片側限定モード整備 & 残余 P3 `10万〜100万円` `123` 報告書検証・反映（2026-12-23）
- **主な変更対象**: `pipeline/gemini_summary_verifier.py`, `scripts/verify_reports_gemini.py`, `testing/dp/test_gemini_summary_verifier.py`, `seijishikin_overrides/R7_verified.json`, `seijishikin_summary.js`, `TRACKS.md`, `DROPS.md`（**実費 `\$1.283134` / Stage 4 & FundMesh ローカル反映済・本番デプロイなし**）
- **到達成果・定量数値**:
  1. **機能整備（Batch API 50% OFF＋片側限定モード＋安全性強化）**:
     - `pipeline/gemini_summary_verifier.py` に `render_pages_jpeg_b64` の `_PDFIUM_LOCK`、`form_13` フォールバックの既分類他様式除外（`480 → 470` 頁）、`determine_side_mode` / `merge_side_specific_fields`（`inc_only` で `その13` 省略・`exp_only` で `その3〜6` 省略、全 6 恒等式＋`tokyo_org`/`tottori_org` 直読保護）、および `httpx` ベースの Gemini Batch API REST 一式（`build_batch_jsonl_file`, `upload_file_resumable`, `create_batch_job`, `poll_batch_job`, `download_batch_results`, `evaluate_batch_output_rows`、`BATCH_STATE_*`/`JOB_STATE_*` 両対応）を実装。
     - `scripts/verify_reports_gemini.py` に `--batch` / `--side-specific` / `--resume-batch-state` / Tier 2 全頁エスカレーション / `httpx` 遅延 import を追加。
  2. **残余 P3 `10万〜100万円`（`123` 報告書）Batch 実行結果**:
     - **Tier 1**（`gemini-helium / minimal / MEDIUM`、`--side-specific`: `inc_only=95, full=23, exp_only=5`、`371` 頁）: **`97 / 123 (78.9%)` 通過** / **`\$0.83950`**（`batches/2p62956ejzaiokpqci98j021vkqbluljt17f`、約 2 分）。
     - **Tier 2**（`gemini-helium / high / HIGH`、全頁 `91` 頁 / `26` 件）: **`11 / 26 (42.3%)` 通過** / **`\$0.44364`**（`batches/14xmouvejqwiwsci9gdowaotb7n8n8vae8k3`、約 4 分）。
     - **合計**: **`108 / 123 (87.8%)` 自動確定・`R7_verified.json` 反映**、残 **`15` 件**（`guard_reject=14`［6 恒等式全通過・DB 側桁欠落疑い］＋真の `identity_fail=1` [`UID=4038`]）を **Muse シート `1191〜1205` 行**へ自動追記。総実費 **`\$1.283134`**（平均 **`\$0.01043/件`**、`prompt=786,798 / cand=54,488 / thoughts=130,321`、`budget_stopped=false`）。
     - 出力ログ: `D:\local_data\Giin\private\gemini_verify\verify_20261223_122944.{jsonl,csv}`（2 行ヘッダ UTF-8-BOM）。
  3. **Stage 4 SSoT 再構築・数値改善（団体ベース）**:
     - `overrides_applied`: `1,471 → 1,575`、`0円完全一致`: `13,153 → 13,261 / 21,262 (62.4%, +108)`。
     - **P3 `国会議員関係政治団体` 調整中率**: `385 → 278 / 2,813`（**`13.7% → 9.9%`・一桁台突入**）。
     - 全体調整中（団体ベース）: `8,043 → 7,936 / 20,714 (38.3%, -107)`、`P3 ∩ P4` 重複: `205 → 134` 団体、残余 P3 報告書: `393 → 285` 件（`100k〜1M`: `17`［うち `15` 件 Muse 送付済］、`10k〜100k`: `57`、`<10k`: `211`）、`C1=0 / 998` 維持、`>=1,000万円=0` 維持。
  4. **検証結果**: `test_gemini_summary_verifier.py` **`13/13` PASS**（`0.047s`）、`testing/run_test_suite.py --skip-live-abr` **`scope=all` PASS**（`18.30s`）。

### 【Drop 139】`[DP]` Gemini 検証基盤 Phase 2 実行完了（`CR-GV-02`）：残存未分類 `4,273` 頁の `gemini-decision-2` 様式分類 & `TRACKS.md` Matrix 最新化・冒頭移設（2026-12-23）
- **主な変更対象**: `scripts/classify_unclassified_pages_gemini_decision2.py`（`_PDFIUM_LOCK` スレッドセーフ修正）, `TRACKS.md`, `DROPS.md`（**`base.db` `page_jobs.form_no` 反映済・実費 `\$0.510559`**）
- **到達成果・定量数値**:
  1. **スレッドセーフ修正（`scripts/classify_unclassified_pages_gemini_decision2.py`）**:
     - 初回並列実行時に `pypdfium2` 同時呼出で発生した `PdfiumError: Data format error`（全 `3,121` PDF は順次読込で `bad target pages: 0`）に対し、`render_page_jpeg_b64` に `_PDFIUM_LOCK`（`threading.Lock`）を追加し、`--resume-jsonl` で既処理 `10` 件（`\$0.001191`）を再利用して完走。
  2. **`gemini-decision-2` 全量様式分類・`base.db` 恒久キャッシュ反映（`--all-unclassified --execute --apply-base-db --max-cost-usd 0.60`）**:
     - 対象 **`4,273` 頁 / `4,273` 頁処理完了**（API エラー **`0` 件**、`5,105,469` 入力 tok、実費 **`\$0.510559`**、`budget_stopped=false`）。
     - `base.db` 更新: **`updated_rows = 3,768`（`88.2%`）** / `skipped_low_conf = 235` / `skipped_struck = 0` / `skipped_zero_or_err = 270`（うち JSONL 全体で `confidence < 0.75`: `366`、`is_struck_prob >= 0.5`: `9`）。
     - 分類内訳（全体 → `base.db` 反映済）: `form_17_20_assets_oath (17)`: `3,604 → 3,445`、`non_form_or_blank (0)`: `248 → 0`、`form_14_16_expense_detail (15)`: `196 → 132`、`form_07_12_income_detail (7)`: `74 → 65`、`form_05_grants (5)`: `61 → 60`、`form_03_business (3)`: `29 → 29`、`correction_or_struck (0)`: `22 → 0`、`form_06_other_income (6)`: `15 → 15`、`form_13_expense_summary (13)`: `10 → 8`、`form_01_cover (1)`: `10 → 10`、`form_02_summary (2)`: `4 → 4`。
     - 残存未分類（`page_jobs.form_no IS NULL / 0`）: 全体 `8,469 → 4,273`（Phase 1）→ **`505` 頁 / `429` 報告書（全 `263,424` 頁中、分類率 `99.81%`）**。P3 調整中内残存 **`292 → 27` 頁 / `25` 報告書（`-90.8%`）**。
     - 出力ログ: `D:\local_data\Giin\private\gemini_page_classify\pages_all_unclassified_20261223_080856.{jsonl,csv}`（2 行ヘッダ UTF-8-BOM）。
  3. **`TRACKS.md` 属性別・優先順位別 データ整備状況 Matrix 最新化・移設**:
     - `public.db` `quality_priority_matrix`（`non_report` `81` 件除外）の最新実測値（2026-12-23 時点、P6 資金管理団体カバー率 `17.8% → 100.0%`、P3 調整中率 `21.9% → 13.7%`、P4 `47.3% → 43.6%`、P8 カバー率 `14.2% → 35.8%`）へ更新し、冒頭 `> [!NOTE]` と `## 1. 今後の改善・開発構想` の間へ移設。完了した `CR-GV-02` 行を `TRACKS.md` から削除。
  4. **検証結果**: `testing/dp/test_classify_unclassified_pages.py` **`3/3` PASS**（`0.003s`）。

### 【Drop 138】[DP]/[GI]/[FM] Drops.md の TRACKS.md / DROPS.md 分離 & 参照更新（2026-12-23）
- **主な変更対象**: TRACKS.md（新規）, DROPS.md（旧 Drops.md からリネーム・再編成）, AGENTS.md, undmesh/AGENTS.md, README.md, docs/ssot_architecture_and_er.md, .agents/skills/muse-worksheet/SKILL.md
- **到達成果**:
  1. 肥大化した Drops.md（1,682 行）を、進行中・未着手のロードマップ正本 **TRACKS.md**（1節・2節＋未コミット反映済の 推奨実行ロードマップ Step 1〜6）と、実装済アーカイブ **DROPS.md**（旧 3節・4節を 1節・2節へリナンバリング、Drop 1〜138 完全保持）へ分離。
  2. AGENTS.md・undmesh/AGENTS.md・README.md・docs/ssot_architecture_and_er.md・.agents/skills/muse-worksheet/SKILL.md の参照リンクを TRACKS.md / DROPS.md へ更新。

### 【Drop 137】`[DP]` Gemini 検証基盤 Phase 2（`CR-GV-02`）：`gemini-decision-2` 残存未分類ページ様式分類基盤（2026-12-23）
- **主な変更対象**: `scripts/classify_unclassified_pages_gemini_decision2.py`（新規）, `testing/dp/test_classify_unclassified_pages.py`（新規）, `Drops.md`（**基盤実装・オフライン検証完了：実 API 呼び出しゼロ・コスト \$0**）
- **到達成果・定量数値**:
  1. **様式分類スクリプト（`scripts/classify_unclassified_pages_gemini_decision2.py`）**:
     - `gemini-decision-2`（`choice` 12 区分＋`is_struck_through` `noul`、`dpi=120`）で `page_jobs.form_no IS NULL / 0` のみを分類。
     - 安全設計: 既定 `--estimate-only`、`--execute` 必須、`--max-cost-usd`＋並列事前予約 `reserved_usd`、Resumable JSONL（`job_id` キー）、2 行ヘッダ UTF-8-BOM CSV、`httpx` 遅延 import。
     - `--apply-base-db` は `confidence >= 0.75` かつ `is_struck_through < 0.50` かつ `mapped_form_no > 0` のみ、既存正値を上書きせず 50 件分割コミット。
  2. **検証・事前費用見積り（オフライン `\$0`）**:
     - ローカル `testing/run_test_suite.py --skip-live-abr`: **`scope=all` 全 PASS**（`18.84s`、新規単体テスト `3/3` PASS）。
     - `--p3-adjusting-only --estimate-only`: **`292` 頁 / `200` 報告書 / `286,160` 入力 tok / 推定 `\$0.02862`**
     - `--all-unclassified --estimate-only`: **`4,273` 頁 / `3,104` 報告書 / `4,187,540` 入力 tok / 推定 `\$0.41875`**

### 【Drop 136】`[DP]`/`[CI]` GitHub Actions `ci-tests.yml` 失敗修正（`httpx` 追加・遅延 import 化）& Push 後 CI 確認必須化（2026-12-23）
- **主な変更対象**: `.github/workflows/ci-tests.yml`, `pipeline/gemini_summary_verifier.py`, `AGENTS.md`, `Drops.md`
- **到達成果・定量数値**:
  1. **CI 失敗原因**: run `51185974577` の `test` ジョブにて `testing/dp/test_gemini_summary_verifier.py` → `pipeline/gemini_summary_verifier.py` がトップレベル `import httpx` を実行し、`ModuleNotFoundError: No module named 'httpx'` で失敗（`fundmesh` ジョブは `35s` で合格済）。
  2. **修正内容**:
     - `.github/workflows/ci-tests.yml`: 軽量 CI 依存パッケージへ `httpx` を追加。
     - `pipeline/gemini_summary_verifier.py`: `httpx` を `call_gemini_generate_content` 内の遅延 import へ変更（`client` 型注釈も `Optional[Any]` 化）。オフライン環境でも `httpx` なしで import・単体テストが可能に。
     - `AGENTS.md` §4.2: 第 6 項として「`git push` 後の GitHub Actions `ci-tests.yml` 実行結果確認（`gh run list` / `gh run watch --exit-status`）の必須化」を明文化。
  3. **検証結果**: ローカル `testing/run_test_suite.py --skip-live-abr` 合格確認および GitHub Actions CI 再実行結果を確認。

### 【Drop 135】`[DP]` Gemini 検証基盤 Phase 1：`page_jobs.form_no` 同期ガード・バックフィル修復・`select_summary_pages` 一次参照化（2026-12-23）
- **主な変更対象**: `pipeline/base_db/sync.py`, `scripts/backfill_page_jobs_form_no.py`（新規）, `pipeline/gemini_summary_verifier.py`, `scripts/verify_reports_gemini.py`, `testing/dp/test_gemini_summary_verifier.py`, `Drops.md`（**Phase 1 完了：実 API 呼び出しゼロ・コスト \$0**）
- **到達成果・定量数値**:
  1. **非破壊 `page_jobs.form_no` 同期ガード（`pipeline/base_db/sync.py`）**: `ON CONFLICT(file_id, page_no) DO UPDATE` にて既存正値を `NULL/0` で上書きせず、`p.1=1` を `15` で破壊しないよう保護。
  2. **`batch.db → base.db` 非破壊バックフィル（`scripts/backfill_page_jobs_form_no.py`、`10` バッチ分割コミット）**:
     - `page_jobs.form_no IS NULL / 0`: **`8,469 → 4,273`（`4,196` 頁修復）**
     - `page_jobs p.1 == 15`: **`347 → 39`（`308` 頁を `1` へ修復）**
     - 残存未分類（P3 調整中報告書内）: **`292` 頁**（Phase 2 `CR-GV-02` `gemini-decision-2` 対象）
  3. **`select_summary_pages` の `page_jobs.form_no` 一次参照化 & 並列予算予約ガード**:
     - `form_*` 行テーブルと `page_jobs.form_no` を統合参照し、行 0 件の `その3〜6`/`その13` を漏れなく捕捉＋`unclassified_pages` 追跡＋収入専用分冊ファイル名判定強化。
     - パイロット未通過 5 件の解消確認（すべてサマリー隙間ゼロ化）: `UID=9408: [2,8]→[2,3,4,8]` (`omitted=['その4','その5']`), `UID=9400: [2]→[2,3,4,5]` (`omitted=['その3','その4']`), `UID=9394: [2]→[2,3,6]` (`omitted=['その3','その4','その5']`), `UID=9411: [2]→[2,3,4,8]` (`omitted=['その4','その5']`), `UID=9404: multi_part_pdf=True`（API スキップ・Muse 送り）。
     - `verify_reports_gemini.py` `_execute_batch` に `reserved_usd` 事前予約を追加し並列実行時の `--max-cost-usd` 超過を防止。
  4. **検証結果**: 単体テスト `test_gemini_summary_verifier.py` + `test_core_ssot.py` **`25/25` PASS**（`8.222s`）。
  5. *(参考: Drop 134 後 Pilot C Run 2 `gemini-helium / minimal / MEDIUM` 実測: `22/29 (75.9%)`, 頁完備非ゼロ **`22/22=100.0%`**, サイレント誤確定 **`0`**, 真の算術不一致 **`0`**, `avg_thoughts_tokens=658.8`, `avg_cost=\$0.016137`, 総実費 `\$0.467976`)*

### 【Drop 134】`[DP]` Gemini API 検証ルートへ Muse 実務 SOP＋`Description` 都道府県様式辞書統合 & ページ選定強化（2026-12-22）
- **主な変更対象**: `pipeline/cleansing/dictionaries/prefecture_format_notes.json`（新規）, `pipeline/gemini_summary_verifier.py`, `scripts/verify_reports_gemini.py`, `testing/dp/test_gemini_summary_verifier.py`, `Drops.md`（**Step A 完了：実 API 呼び出しゼロ・コスト \$0**）
- **到達成果・定量数値**:
  1. **Muse `Description` タブ都道府県様式辞書のローカル取込（`--sync-pref-notes` 対応）**:
     - `Description!A31:H200` から **`89` 件（46 都道府県＋総務省、共通注記 `5` 件、`静岡県` のみ固有様式なし）** を [prefecture_format_notes.json](file:///d:/dev/Giin/pipeline/cleansing/dictionaries/prefecture_format_notes.json) へ保存。API 実行時は対象自治体ヒントのみ動的注入。
  2. **Muse 実務 SOP（`fundmesh_api_system_prompt.md`）統合**:
     - `SYSTEM_INSTRUCTION` / `FIELD_DESCRIPTIONS` へ厳守 15 条・誤読／原本誤り 6 実例（訂正願・全面取消線不採用・累計型/合算型判別・`都団体用`/`県団体用` 2 欄・`P=小計(ア+イ)`・内数非加算・原本小計誤記/空欄時の記録付き採用）を反映。
     - `responseSchema`・`verify_single_report`・`R7_verified.json`・2 行ヘッダ CSV へ `source_error_note`（Muse 列 `AG` 相当）を追加。
  3. **`select_summary_pages` 改修**:
     - `before_form14` / `before_form15` が空のとき `after_last_income` → `mid_window` へ連鎖修正（`UID=9394`: `[2]→[2,7,8,9,10]`, `UID=9400`: `[2]→[2,5,6,7,8]`, `UID=9411`: `[2]→[2,13,14,15,16]`）。
     - `form_03..06` は `<=3` 頁で全頁送信（合算型対応）、`>3` 頁で `[min, max]`。
     - 分冊 PDF 判定（`total_parts > 1` または分割ファイル名かつ `form_13` 欠損時は API 送信せず Muse 送り）と、隙間ゼロ証明時のみの `[省略確認]` 注記注入を実装。
  4. **検証結果（オフライン `\$0`）**:
     - 単体テスト: `test_gemini_summary_verifier.py` + `test_core_ssot.py` **`25/25` PASS**（`4.229s`）。
     - パイロット C 案再計測見積り（`30` 件 / `132` 頁 / 平均 `4.4` 頁）: **`\$0.25938`**。
  5. *(参考: Drop 133 後に実施した初回パイロット `30` 件 × A/B/C 実費 `\$0.350821`: A `14/30` サイレント `0` / B `13/30` サイレント `1` (`UID=23 ±2円`) / **C `gemini-helium` `21/30` (`91.3%` on valid 23) サイレント `0`・`\$0.008496/件`**)*

### 【Drop 133】`[DP]` Gemini API（`gemini-3.5-flash-lite` → `gemini-helium`）Muse チェック自動化ルート基盤実装 & オフライン検証（2026-12-22）
- **主な変更対象**: `pipeline/gemini_summary_verifier.py`（新規）, `scripts/verify_reports_gemini.py`（新規）, `testing/dp/test_gemini_summary_verifier.py`（新規）, `Drops.md`（**Step 1 完了：実 API 呼び出しゼロ・コスト \$0**）
- **到達成果・定量数値**:
  1. **現行モデル 2 段階検証コア（`pipeline/gemini_summary_verifier.py`）**:
     - 廃止済 `gemini-2.5-*` を排除し、Tier 1 `gemini-3.5-flash-lite`（`minimal` / `MEDIA_RESOLUTION_MEDIUM`）→ Tier 2 `gemini-helium`（`medium` / `MEDIA_RESOLUTION_HIGH`）を実装。既定で `temperature` 非送信、`thinkingConfig.thinkingLevel`・`mediaResolution` 明示制御、`thoughtsTokenCount` を出力単価で合算計上。
     - 同一モデル算術フィードバック再試行を廃止し、誤差額を伝えず即 Tier 2 へエスカレーション。
     - 6 会計恒等式ゲートに加え、**`all_zero_guard`**（`G=0 & H=0` 拒否）および **`order_of_magnitude_guard`**（元 DB 値との極端桁乖離・片側 0 化拒否）を実装。
     - `form_13` 欠損フォールバックを `base.db` 実測（`n=15,082`）に基づき中盤〜後半 4 優先順（`min(form_14)-1` `95.8%`, `min(form_15)-1` `69.5%`, 収入明細直後, 中央値 `0.50`）で統一。
  2. **CLI & 課金ガード（`scripts/verify_reports_gemini.py`）**:
     - 既定 `--estimate-only`、`--execute` 必須、`--max-cost-usd` ハード上限、Resumable JSONL キャッシュ、2 行ヘッダ UTF-8-BOM CSV 出力、`--pilot-benchmark`（A/B/C 比較＋`U/V` & `K/L/M` 入れ替わり監査）、`--apply-verified-json`（`.tmp` アトミック置換）、`--fallback-muse` を実装。
  3. **検証結果（オフライン `\$0`）**:
     - 単体テスト: `test_gemini_summary_verifier.py` + `test_core_ssot.py` **`23/23` PASS**（`4.060s`）。
     - 事前見積り: パイロット `30` 件（`111` 頁 / 平均 `3.7` 頁）× 3 設定（A `\$0.05165` / B `\$0.07790` / C `\$0.21024`）= 計 **`\$0.33979`**。残余 P3 `10万〜100万円` `123` 件（`443` 頁）= 計 **`\$0.53169`**（Tier 2 15% 想定）。

### 【Drop 132】`[DP]`/`[FM]` Muse `[Step2-P3-1M]` 全 `149` 件反映（全報告書 `>=1,000万円 0` 件・P3 `>=100万円 0` 件）（2026-12-22）
- **主な変更対象**: `seijishikin_overrides/R7_verified.json`, `seijishikin_summary.js`, `data/giin/member_name_db.json`, `fundmesh/src/data/meta_summary.json`, `Drops.md`（**外部有料 API 不使用・コスト \$0、ローカル反映まで**）
- **到達成果・定量数値**:
  1. **Muse 確認結果 `149` 件反映（`[Step2-P3-1M]`、`1042〜1,190` 行）**:
     - `sync_muse_sheet_overrides.py --sync-overrides --execute`: **`applied_count=149` / `identity_failed=0` / `incomplete_skipped=0` / `already_synced=1,036` / `unresolved_rows=3`** / `failed_rows=[]`。
     - `overrides_applied`: **`1,334 → 1,471`**。
  2. **Stage 4 再構築（`137.44s`）& FundMesh ローカル同期（`seed_d1.py --fast-local`: `9.5s`, `808.59 MiB`, `npm run build`: `3.96s`）**:
     - **`0円完全一致`: `13,004 → 13,153 / 21,262`（`+149`, `61.9%`）**
     - **`max_diff`: `¥17,089,628 → ¥9,999,994`**、**全報告書 `>=1,000万円`: `1 → 0` 件**、**P3 `>=100万円`: `149 → 0` 件**
     - 団体ベース調整中: **`8,190 → 8,043 / 20,714`（`38.8%`, `-147`）**（`国会議員関係=1`: `532 → 385 (-147)`、`政党の支部`: `3,551 → 3,443 (-108)`、`P3 ∩ P4` 重複: `313 → 205 (-108)`、`C1=0 / 998` 維持）。
     - FundMesh ローカル: `orgs=17,929, nodes=235,734, edges=311,122, SQLバッチ=667, 静的JSON=179 / 158.26 MB`。

### 【Drop 131】`[DP]`/`[FM]` Step 1 完了 & Step 2 推進：Muse `184` 件反映・決定的 L2 修復・P3 Dual-Pass 再 OCR・残余 P3 `>=100万円` `149` 件 Muse 追記（2026-12-22）
- **主な変更対象**: `pipeline/forms/amount_cells.py`, `pipeline/base_db/reconcile_summary.py`, `testing/dp/test_drop122_l2_repairs.py`, `seijishikin_overrides/R7_verified.json`, `seijishikin_summary.js`, `data/giin/member_name_db.json`, `fundmesh/src/data/meta_summary.json`, `Drops.md`（**外部有料 API 不使用・コスト \$0、ローカル反映まで**）
- **到達成果・定量数値**:
  1. **Muse 確認結果 `184` 件反映（`[PlanE1-P1]` 49 件＋`[PlanE1-C2]` 135 件）**:
     - `backup_private_dbs.py`（`20261222_190804`, `1,058,787,328` bytes, `quick_check: ok`）取得後、`sync_muse_sheet_overrides.py --sync-overrides --execute` にて **`applied_count=184` / `identity_failed=0` / `incomplete_skipped=0` / `already_synced=852` / `unresolved_rows=3`** を反映（`overrides_applied: 1,150 → 1,334`）。
  2. **Stage 1（決定的 L2 修復 & `base.db` 再パース、`287.5s`）**:
     - `pipeline/forms/amount_cells.py`: `2,000,00,00` 等のカンマ分割ゼロ誤読正規化および行頭 `(1) ` 注記マーカー除去を追加（`_split_multi_number_cell_candidates` 含む）。
     - `pipeline/base_db/reconcile_summary.py`: `repair_income_detail_forms_from_raw` で `raw_text` が 2 セル以上ある `NULL` 行スキップ緩和、および `,0000` 起因の厳密な 10 倍過大抽出是正を許可。
     - `base.db` 生 `either_mismatch`: **`8,929 → 8,734`（`-195` 件）**（`updated=1,205`, `detail_rows_repaired=1,544`, `improved=259`, `exact_gained=195`, `rolled_back=21`, 乖離削減 **`¥780,357,147`**）。
  3. **Stage 2（P3 残余 `566` 件 Dual-Pass 再 OCR、`2,487.1s` / コスト \$0）**:
     - `reocr_100m_targets.py --device auto --commit-batch-size 50`: **`improved=137`（`24.2%`）・`exact_zero_gained=29`・乖離削減 `¥650,973,994`**（主例: `UID=6295` `186,758,068→2,514`, `UID=4599` `121,446,200→3,216,200`, `UID=689` `111,589,615→49,950`, `UID=10853` `31,280,000→0`）。
  4. **Stage 3（統合 Stage 4 再構築・FundMesh ローカル同期・Muse 追記）**:
     - `run_phase1_refresh.py --production --stage4-only`（`249.67s`）: **`0円完全一致 12,650 → 13,004 / 21,262`（`+354`, `61.2%`）**、**`max_diff ¥675,001,000 → ¥17,089,628`**、**`>=1,000万円 134 → 1` 件**（`UID=6661` のみ）、**`C1 (資金管理=1 × 国会議員関係=1) 48/998 → 0/998` 再ゼロ化**、団体調整中 **`8,540 → 8,190 / 20,714`（`39.5%`, `-350`）**、`P3 ∩ P4` 調整中重複 **`313`** 団体。
     - FundMesh ローカル同期（`export_from_giin.py --target local` → `seed_d1.py --fast-local` `667/667` `27.0s` / `808.43 MiB` → `npm run build` `12.43s`）: `orgs=17,929, nodes=235,694, edges=311,082`。
     - `Muse` タブを `+200` 行拡張（`1,041 → 1,241` 行）し、残余 P3 `>=100万円` **`149` 件**（`1042〜1,190` 行、`UID=6661` `¥17,089,628` 含む）を `[Step2-P3-1M]` として追記済。
  5. **検証ゲート**: `test_drop122_l2_repairs.py` + `test_core_ssot.py` **`25/25` PASS**（`6.990s`）、`testing/run_test_suite.py --scope giin` **全 Gate PASS**（`6.39s`）。

### 【Drop 130】`[DP]`/`[FM]`/`[GI]` Muse `C2` `153` 件反映・Plan E-1 新規 `P1`/`C2` Muse 追記 & 本番 `--no-db` 反映（2026-12-22）
- **主な変更対象**: `seijishikin_overrides/R7_verified.json`, `seijishikin_summary.js`, `data/giin/member_name_db.json`, `fundmesh/src/data/meta_summary.json`, `Drops.md`（**外部有料 API 不使用・コスト \$0、本番 D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **Step 1（Plan E-1 新規 Priority 1 追記）**: `sync_muse_sheet_overrides.py --append-top 60 --fund-management-only --diet-related-only --min-diff 1 --sort-by diff --note-prefix "[PlanE1-P1]" --execute` により **`49` 件**を Muse シート **`858〜906` 行**へ追記（`max_diff=¥27,989,136` / `min_diff=¥1`）。
  2. **Step 2（既追記 `C2` `153` 件反映 & 新規 Plan E-1 `C2` 追記）**:
     - `backup_private_dbs.py`（`20261222_085508`, `1,058,750,464` bytes）取得後、`--sync-overrides --execute` により **`applied_count=153` / `identity_failed=0` / `already_synced=699` / `incomplete_skipped=49` / `unresolved_rows=3`** を反映（`overrides_applied=1,150`）。
     - Stage 4（`137.93s`）＋ FundMesh ローカル更新（`seed_d1.py --fast-local`: `9.9s`, `808.02 MiB`）: **`0円完全一致: 12,497 → 12,650 / 21,262`（`+153`, `59.5%`）**、**`C2 (>=1,000万円): 276 → 134`**、`fund=0×diet=1: 644 → 586 (-58)`、`fund=0×diet=0: 6,917 → 6,832 (-85)`、`fund=1×diet=0: 1,078 → 1,074 (-4)`。
     - 新規 Plan E-1 `C2 (>=1,000万円)` **`135` 件**を Muse シート **`907〜1,041` 行**へ追記（`[PlanE1-C2]`, `max_diff=¥675,001,000` / `min_diff=¥10,000,000`）。
  3. **Step 3（本番 `--no-db` 反映 & ライブ疎通確認）**:
     - `fundmesh.sibw.dev`: `deploy_prod.py --no-db` Exit `0`（Version ID: `46a5ff39-a3f9-4ee6-a36c-0bfd66f99429`、匿名化静的 JSON `172` / `137.91 MB`・`individuals_verified=132,407`・`SQLバッチ=0`）。`GET /data/data_quality_R7.json` HTTP `200`（`org_total=20,714`, `org_adjusting=8,540 (41.2%)`, `report_total=21,262`, `report_exact_match=12,650 (59.5%)`, `資金管理団体 undigitized=0 / 6,638 (100.0%)`, `国会議員関係政治団体 undigitized=0 / 2,969 (100.0%)`）。
     - `giin.sibw.dev`: `build_pages_dist.py`（`8` / `2.78 MiB`）→ `wrangler pages deploy dist --project-name giin-sibw --branch main` Exit `0`（[`985c9e1f.giin-sibw.pages.dev`](https://985c9e1f.giin-sibw.pages.dev)）。`seijishikin_summary.js` = **`2,303,156` bytes**（ローカル完全一致）。
     - テスト: FundMesh Vitest **`49/49` PASS**（`1.32s`）。

### 【Drop 129】`[DP]`/`[FM]` Plan E-1：`--fund-only` 追加 & 未データ化 `資金管理団体` 全件ローカル OCR データ化（2026-12-22）
- **主な変更対象**: `scripts/digitize_catalog_targets.py`, `testing/dp/test_digitize_catalog_targets.py`, `Drops.md`（外部有料 API 不使用・コスト \$0、ローカル反映まで）
- **到達成果・定量数値**:
  1. **`--fund-only` オプション追加（`digitize_catalog_targets.py`）**: `r7_org_catalog` の `is_fund_management_org = 1 AND status = 'undigitized'` を直接対象化するフラグと単体テスト（`4/4` OK）を追加。
  2. **ローカル OCR＋L1 エンリッチ＋`base.db` 差分同期（`10h 3m 26s`, `error=0`, `interrupted=0`）**:
     - `9,334` 団体 / `9,352` PDF / `61,156` ページ（`missing_sample_fns=0`, `bad_pdfs=0`, `son2_zero_skip=True`）を `--device auto --workers 6` で完了（収支あり `6,790` / 収支 0 円 `2,561` / 非報告書 `1`、`processed_in_run=52,960` ページ）。
     - `base.db` 差分同期: **`reports=6,789`**, `files=6,790`, `pages=50,387`, `fixed_forms=30,300`, `detail_rows=64,294`, `commits=2,110`（`472.96s`）。
  3. **L2 再パース＋`r7_org_catalog` 再構築＋Stage 4＋FundMesh ローカル更新**:
     - L2 再パース（`reparse_summary_from_raw.py`）: `either_mismatch: 8,951 → 8,761`（**`-190`**, `updated=557`, `345.0s`）。
     - `r7_org_catalog`（論理団体 `53,900`）: **`政党` (`13/13`), `政治資金団体` (`3/3`), `政党の支部` (`8,229/8,229`), `国会議員関係政治団体` (`2,805/2,805`), `資金管理団体` (`4,640/4,640`, `dig=1,898`, `zero=2,741`, `non=1`) の全 5 軸で `undigitized = 0`（`100.0%` 処理完了）**。残未データ化は `その他の政治団体` `29,263` 団体のみ。
     - `public.db`: データ化済団体 `14,017 → 20,714`（**`+6,697` / `+47.8%`**）、報告書 `14,473 → 21,262`（**`+6,789`**）、`0円完全一致` `8,772 → 12,497 / 21,262`（**`+3,725`, `58.8%`**）、新規流入に伴う `C1`: `48 / 998` 団体（`49 / 1,059` 報告書）・`C2 >=1,000万円`: `276` 件。
  4. **検証ゲート**: `testing/run_test_suite.py --scope all --skip-live-abr` 全 PASS（`26.94s`）、FundMesh Python テスト `55/55` PASS（`0.881s`）。

### 【Drop 128】`[DP]`/`[FM]` 片側 0 円政治団体 `1,189` 件の Dual-Pass 再 OCR & Pattern B2 修復（2026-12-21）
- **主な変更対象**: `pipeline/base_db/reconcile_summary.py`, `testing/dp/test_drop122_l2_repairs.py`, `Drops.md`（外部有料 API 不使用・コスト \$0、ローカル反映まで）
- **到達成果・定量数値**:
  1. **Pattern B2 追加（`reconcile_summary.py`）**: `total_income == carry_over_next` かつ `form_13/14/15/16` に正の支出が存在しない場合、罫線ノイズの `total_expense` を `0` に是正。
  2. **4 工程ローカル Dual-Pass 再 OCR（`ndlocr-lite`・`--device auto`・非退行 `SAVEPOINT`・50 件分割コミット）**:
     - Bucket A 欠損走査（`recover_missing_form13.py` 上位 `180/612` 件・`10万円以上` 全件）: `recovered=6`
     - Buckets B & D（`reocr_100m_targets.py --zero-denom-only`）: **`89 / 451`** 改善（`19.7%`・乖離削減 `¥6,842,159`）
     - Bucket A 既知 `form_13`（`reocr_100m_targets.py`）: **`55 / 241`** 改善（`22.8%`・乖離削減 **`¥325,338,067`**）
     - Bucket C（`reocr_100m_targets.py --form02-only`）: **`38 / 170`** 改善（`22.4%`・乖離削減 `¥4,862,587`）
     - 再パース（`reparse_summary_from_raw.py`）: `either_mismatch: 5,766 → 5,697`（`-69`、`updated=35`）
  3. **団体ベース Before / After（`public.db`）**:
     - **いずれか片側 0 円団体**: `1,189`（`20.9%`）→ **`1,083`（`19.2%`）**（**`-106` 団体解消**）
     - 収入片側 0 円: `552`（`10.9%`）→ **`492`（`9.8%`）**（`inc=0&bd>0: 384→353`, `inc>0&bd=0: 170→141`）
     - 支出片側 0 円: `699`（`40.5%`）→ **`644`（`38.8%`）**（`exp=0&bd>0: 84→71`, `exp>0&bd=0: 615→573`）
     - 調整中団体全体: `5,699 → 5,633 / 14,017`（`-66`, `40.2%`）
     - 報告書 `0円完全一致`: `8,703 → 8,772 / 14,473`（**`+69`, `60.6%`**）／`C1`: **`0 / 951`**／`C2 >=1,000万円`: `153 → 152`
  4. **検証ゲート**: `testing/run_test_suite.py --scope all --skip-live-abr` 全 PASS（`24.87s`）、FundMesh Python テスト `55/55` PASS（`1.802s`）。

### 【Drop 127】`[FM]` ローカル更新パイプライン高速化（Step 1＋Step 2 統合実装）（2026-12-21）
- **主な変更対象**: `fundmesh/scripts/export_from_giin.py`, `fundmesh/scripts/seed_d1.py`, `fundmesh/scripts/sync_local_fast.py`（新規）, `fundmesh/scripts/test_sync_local_fast.py`（新規）, `fundmesh/package.json`, `fundmesh/tsconfig.json`, `.agents/skills/muse-worksheet/SKILL.md`, `Drops.md`
- **到達成果・定量数値**:
  1. **Step 1（自動差分＆ビルドスキップ）**: `scripts/sync_local_fast.py`（`npm run sync:local:fast`）を新設。台帳とローカル Miniflare SQLite 存在時は自動で `--diff` モード（不在時・`--full` 時はフル）を選択し、コード未変更（`src/data/meta_summary.json` 除く）かつ `dist/index.html` 最新時は `npm run build` をスキップして `public/data` → `dist/data` の差分同期（`sync_dir_diff`）のみ実行。`.agents/skills/muse-worksheet/SKILL.md` Step B5 も同スクリプトへ更新。
  2. **Step 2（`export_from_giin.py` / `seed_d1.py` / `tsconfig.json` 最適化）**:
     - `export_from_giin.py`: 任意 `orjson` 高速パス、単一パス JSON シリアライズ（二重 `json.dumps` 排除）、`write_static_snapshots()` の同一内容スキップ＆陳腐ファイル掃除、`build_compact_d1_records()` のソート統合＆タプルキャッシュ、読取専用年次集計 4 関数の `ThreadPoolExecutor(max_workers=4)` 並列化（`build_dining_venues_for_year` / `_open_ro_conn` へ `sqlite3.Row` 明示設定）、`--auto-diff` オプション追加。
     - `seed_d1.py`: 既存ローカル SQLite 検出時の `0001_init.sql` / `0002_local_feedback.sql` 直接適用（`npx wrangler` 2 回起動回避）、50 ファイル単位のバッチトランザクション化（一時 `journal_mode=MEMORY` → `WAL` 復帰）、`VACUUM` の既定スキップ（`--vacuum` 指定時のみ）。
     - `tsconfig.json`: `incremental: true` / `tsBuildInfoFile: ./node_modules/.tmp/tsconfig.tsbuildinfo` を追加。
  3. **検証・実データ計測（`political_funds_public.db`: `orgs=12,697`, `nodes=210,882`, `edges=286,905`, `168 files / 147.09 MB`）**:
     - Python 単体テスト **55/55 合格**（`1.793s`）・Vitest **49/49 合格**（`3.11s`）。
     - `export_from_giin.py --target local --static-only`: 初回 `156.81s` → 2 回目差分 `138.23s`（**`changed=2, skipped=166, removed=0`**）。
     - `sync_dir_diff(public/data → dist/data)`: 初回コピー **`0.50s`**（`copied=168`）→ 再同期 **`0.10s`**（`skipped=168`）。
     - `npm run build`（`tsc -b && vite build`）: 初回 `6.37s` → 増分 **`3.48s`**。

### 【Drop 126】`[FM]` `/venues` 政治団体クリック時の資金フロー詳細遷移修正 & 本番デプロイ既定規約更新（2026-12-21）
- **主な変更対象**: `fundmesh/src/App.tsx`, `fundmesh/src/components/VenuesView.tsx`, `AGENTS.md`, `fundmesh/AGENTS.md`, `Drops.md`（本番 D1 操作ゼロ）
- **到達成果・定量数値**:
  1. **`/venues` → 資金フロー詳細遷移修正**: `VenuesView.tsx` の政治団体ボタンが `onNavigate('flow', '?node=...')` を直接呼んでいた問題を解消し、`App.tsx` から `onOpenNodeInFlow={handleOpenNodeInFlow}` を配線（初回未初期化時・再遷移時とも該当ノードの詳細ポップアップ＆フォーカスが表示されることをローカル検証済、Vitest **49/49 合格**）。
  2. **本番デプロイ既定範囲の明文化**: ルート `AGENTS.md`（4.2 節）および `fundmesh/AGENTS.md`（3.2 節・5 節）へ、「本番デプロイ」の既定範囲は本番 DB（リモート D1）を含まない Workers・静的アセットのみ（`npm run deploy` / `npm run deploy:no-db`）とし、`seed_d1.py --remote` 等は明示指示時のみ実行する規約を追記。
  3. **本番反映**: `https://fundmesh.sibw.dev/` へ本番 D1 操作なしでデプロイ（`npm run deploy`）。

### 【Drop 125】`[DP]`/`[FM]`/`[GI]` `C2 (>= 1,000万円)` 全 `153` 件の Muse 追記 & 本番環境 `--no-db` 反映（2026-12-21）
- **主な変更対象**: `Drops.md`（運用反映のみ、外部有料 API 不使用・コスト \$0、**本番 D1 操作ゼロ**）
- **到達成果・定量数値**:
  1. **Muse 追記（`[PlanC-C2]`）**: `sync_muse_sheet_overrides.py --append-top 153 --min-diff 10000000 --sort-by diff --note-prefix "[PlanC-C2]" --execute` により、残 `C2 (>= 1,000万円)` **全 `153` 件**を Muse シート **`705`〜`857` 行**へ追記完了（`max_diff=¥189,476,103` / `min_diff=¥10,030,372`）。
  2. **`fundmesh.sibw.dev` 本番デプロイ（`--no-db`）**: `fundmesh/scripts/deploy_prod.py --no-db` により、匿名化公開静的 JSON（`166` ファイル / `128.28 MB`・`orgs=12,697` / `nodes=210,882` / `edges=286,905`・`individuals_verified=122,072`・`SQLバッチ=0`）＋フロント＋Worker のみ反映（Version ID: `d8f45539-d6cf-4f0e-8a3e-452890fbe827`）。本番疎通確認 `https://fundmesh.sibw.dev/data/data_quality_R7.json` HTTP `200`（`org_adjusting=5,699 / 14,017 (40.7%)`, `report_exact_match=8,703 / 14,473 (60.1%)`, `資金管理=1 × 国会議員関係=1: 0 / 899`, `国会議員関係政治団体 undigitized=0 / 2,751 (100.0%)`）。
  3. **`giin.sibw.dev` Cloudflare Pages 反映**: `giin-sibw` の Git 自動デプロイが `5e9e426`（1 日前）で停止していたことを検知したため、`scripts/build_pages_dist.py`（`8` ファイル / `2.75 MiB`）後に `wrangler pages deploy dist --project-name giin-sibw --branch main` で直接反映完了（Deployment: `https://6022f80f.giin-sibw.pages.dev`）。本番疎通確認（`seijishikin_summary.js` = `2,266,000` bytes 完全一致）。

### 【Drop 124】`[DP]`/`[FM]` `dining_venues` の `main` 統合 & `/venues` UI 改善・本番反映（2026-12-21）
- **主な変更対象**: `pipeline/dining_venues.py`, `pipeline/exporters.py`, `testing/dp/test_dining_venues.py`, `fundmesh/src/components/VenuesView.tsx`, `Drops.md`
- **到達成果・定量数値**:
  1. **`dining_venues` の `main` 統合**: `feature/drop104-expense-details-recovery`（`23e6579`）から `pipeline/dining_venues.py`・`testing/dp/test_dining_venues.py` を `main` へ統合し、`pipeline/exporters.py` で `populate_public_dining_venues()` を呼出すよう接続（単体テスト **4/4 OK**、法人格除去済 `dining_venues` **2,015** 件・GSI ジオコード **246** 件）。
  2. **`/venues` UI 改善**: 初期表示時の先頭店舗自動選択を廃止し未選択状態へ変更。選択中店舗の再クリック（および `InfoWindow` 閉じるボタン）での選択解除と `?venue=` URL クエリ同期を実装。ルートコンテナへ `w-screen h-screen overflow-y-auto overflow-x-hidden` を適用し右カラムの `lg:sticky` を解除して詳細カード最下部までの縦スクロールを有効化。API キー未設定時の案内パスを `D:\dev\Giin\.env.local` へ更新。
  3. **検証・本番反映**: Vitest **49/49 合格**・`npm run build` Exit `0`・`verify_public_assets.py` 合格（匿名化確認済）・`https://fundmesh.sibw.dev/` へ本番デプロイ。

### 【Drop 123】`[DP]`/`[FM]` Plan C 第2弾：Muse Priority 1 全 `48` 件反映（再ゼロ化）& 決定的 L2 パーサ・リコンサイラ 4 パターン改善（2026-12-21）
- **主な変更対象**: `pipeline/forms/summary.py`, `pipeline/base_db/reconcile_summary.py`, `testing/run_test_suite.py`, `testing/dp/test_drop122_l2_repairs.py`, `seijishikin_overrides/R7_verified.json`, `Drops.md`（外部有料 API 不使用・コスト \$0、ローカル反映まで）
- **到達成果・定量数値**:
  1. **Muse Priority 1 反映（`R7_verified.json`・`AC:AF` 書き戻し）**: `backup_private_dbs.py`（`20261221_193627`）取得後、`sync_muse_sheet_overrides.py --sync-overrides --execute` により **`applied_count=48` / `identity_failed=0` / `already_synced=651` / `incomplete_skipped=0` / `unresolved_rows=3`** を反映（`overrides_applied: 959 → 1,007`）。
  2. **決定的 L2 パーサ・リコンサイラ 4 改善（`summary.py` / `reconcile_summary.py`）**:
     - `parse_son13_expense_summary_structured`: セル分割漢字ラベル・ドット区切り桁（`9,559.506` / `18.050.532`）・誤読小計/合計（`/よ ヽ | 計`, `/Jヽ | 計`, `ハ | 計`, `△ | 計` 等）抽出対応および OCR 誤字variant（`組繊活動費`, `備晶消耗品費`）追加。
     - `reconcile_son13_with_summary2`: `grand == s2_total_expense` 時の微小ノイズ（`<1,000` 円）ゼロ化および `cands13` からの一意候補一致復元。
     - `repair_form02_summary_identities`（Pattern M / N）: 繰越・収入総額恒等式が証明する `inc_sum` / `form_13` `exp_sum` による `income_current_year` / `total_expense` 復元。
     - `validate_income_breakdown_consistency`（Pattern O / P）: 5項目恒等式完全一致下での列固有 `raw_text` 候補一致修復（`uid=4209`: `791,606 → 11,791,606`）と、明細裏付けゼロの微小ノイズセル（`<10,000` 円）除去。
  3. **再パース＋Stage 4＋検証ゲート結果**:
     - `base.db`: `inc_mismatch: 5,215 → 5,108 (-107)` / `exp_mismatch: 1,835 → 1,731 (-104)` / `either_mismatch: 5,894 → 5,766 (-128)`（`updated=277`）。
     - `public.db` `0円完全一致`（報告書）: `8,575 → 8,703 / 14,473`（**`+128`, `60.1%`**、`調整中: 5,898 → 5,770`）。
     - **`C1 (資金管理=1 × 国会議員関係=1)`**: **`0 / 951` 報告書 (`0.00%`) / `0 / 899` 団体 (`0.0%`) — 完全ゼロ化達成**。
     - **`C2 (乖離 1,000万円以上)`**: `162 → 153`（**`-9`**、`10億以上=0`）。
     - テスト高速化: `testing/run_test_suite.py` の `excluded_dirs` に `.venv_npu` を追加し、`--scope all --skip-live-abr` を **`27.70s`**（`py_compile` `166` ファイル）で全合格。FundMesh Python テスト `50/50` 合格。

### 【Drop 122】`[FM]` Google Maps API キー管理一元化・GCP 制限設定・CI 環境変数連携（2026-12-21）
- **主な変更対象**: `fundmesh/vite.config.ts`, `.github/workflows/ci-tests.yml`, `Drops.md`（GCP `api-project-207406934008` キー制限・GitHub Actions シークレット設定含む）
- **到達成果・定量数値**:
  1. **環境変数の一元化**: `fundmesh/vite.config.ts` に `envDir: '..'` を追加し、モノレポルート `D:\dev\Giin\.env.local` の `VITE_GOOGLE_MAPS_API_KEY` を Vite ビルド時に直接読み込む構成へ統一（`VITE_` 接頭辞のみクライアント公開）。
  2. **GCP API キー制限**: `api-project-207406934008` の `Google Map API key 2` に対し、HTTP リファラー制限（`https://fundmesh.sibw.dev/*`, `http://localhost:8012/*`, `http://localhost:5178/*`, `http://127.0.0.1:8012/*`）および API 制限（`maps-backend.googleapis.com` のみ）を適用。
  3. **CI シークレット連携**: GitHub Actions リポジトリシークレット `VITE_GOOGLE_MAPS_API_KEY` を登録し、`.github/workflows/ci-tests.yml` の `fundmesh` ジョブ `Build TypeScript & Vite bundle` ステップへ環境変数を注入。

### 【Drop 121】`[DP]`/`[FM]` 開発優先度改定（Plan C → Plan D & 夜間 Plan E-1）& Plan C 第1弾（L2 再パース・Priority 1 残余 Muse 追記）（2026-12-21）
- **主な変更対象**: `Drops.md`（コード変更なし、外部有料 API 不使用・コスト \$0、ローカル反映まで）
- **到達成果・定量数値**:
  1. **進行方針改定**: `Drops.md` 冒頭の「現在の開発優先度・進行方針」を **Plan C（Priority 1 再ゼロ化＋高額乖離 L2 是正＋本番反映判断）→ Plan D（`CR-OC-03` / 政党連結収支 / `CR-CP-04〜06`）& 夜間 Plan E-1（未データ化 `資金管理団体` `9,334` 団体）** へ更新。
  2. **既存 L2 再パース本実行（`reparse_summary_from_raw.py`）＋ Stage 4 再構築（`136.34s`）＋ FundMesh ローカル反映**:
     - `base.db` `either_mismatch`: `5,921 → 5,894`（`-27`、`updated=57`、`inc_mismatch: 5,239 → 5,215`、`exp_mismatch: 1,844 → 1,835`）
     - `public.db` `0円完全一致`（報告書）: `8,550 → 8,575`（**`+25`**、`adjusting: 5,923 → 5,898`）
     - `C1 (資金管理=1 × 国会議員関係=1)` 調整中報告書: **`51 → 48`（`-3`）**
     - `C2 (乖離 1,000万円以上)` 調整中報告書: **`167 → 162`（`-5`）**
  3. **Muse 追記（`[PlanC-P1]`）**: Priority 1 残余 `48` 件（`--min-diff 1 --sort-by diff`、`max_diff=¥89,864,216` / `min_diff=¥1`）を Muse シート **`657`〜`704` 行** へ追記完了。

### 【Drop 120】`[DP]`/`[FM]` カタログ混在フラグ是正 & 未データ化 `国会議員関係政治団体` ローカル OCR 全件データ化（2026-12-21）
- **主な変更対象**: `scripts/build_r7_org_catalog.py`, `scripts/digitize_catalog_targets.py`, `testing/dp/test_r7_org_catalog.py`, `testing/dp/test_digitize_catalog_targets.py`, `Drops.md`（外部有料 API 不使用・コスト \$0）
- **到達成果・定量数値**:
  1. **混在ラベル是正（`build_r7_org_catalog.py`）**: `is_mixed_src` へ `"国会議員関係・"` / `"・資金管理"` を追加し、岐阜県 `525460.html`（通常その他 509 件・国会議員関係見出し 5 件のみ）および長崎県 `資金管理団体（再掲）`（138 件）の誤フラグを解消。`国会議員関係政治団体` 未データ化数を **`862 → 404`（`-458`）**、総数を **`3,348 → 2,877`（`-471`）** へ是正。
  2. **`--diet-only` オプション追加（`digitize_catalog_targets.py`）**: `r7_org_catalog` の `is_diet_member_related_org = 1 AND status = 'undigitized'` を直接対象化するフラグと単体テストを追加。
  3. **ローカル OCR ＋ L1 エンリッチ ＋ `base.db` 差分同期**: `404` 団体（`416` PDF / `5,721` ページ、`bad_pdfs=0`）を `--device auto --workers 6`（`ndlocr-lite`・`son2_zero_skip=True`）で処理し、`5,568` ページ処理（`1.40 pages/sec`, `3,968.09s`, `error=0`, 収支あり `380` PDF / 収支 0 円 `36` PDF）、`base.db` 差分同期 `370` 報告書・`380` ファイル・`19,306` 明細行・`98` コミット（`121.96s`）。
  4. **Stage 4 & `r7_org_catalog` / `public.db` / `FundMesh` ローカル反映**:
     - `国会議員関係政治団体`: `total=2,751`, `matched=1,951`, `adjusting=644`, `zero_excluded=156`, **`undigitized=0`（100.0% 処理完了）**
     - `資金管理団体`: `total=11,352`, `matched=1,461`, `adjusting=373`, `zero_excluded=184`, `undigitized=9,334`
     - `政党`: `13` / `政治資金団体`: `3` / `政党の支部`: `8,126` / `その他の政治団体`: `45,540`（`undigitized=38,597`） / `未判定`: **`0`**

### 【Drop 119】`[DP]` 軽量 CI 依存パッケージへの `openpyxl` 追加（2026-12-21）
- **主な変更対象**: `.github/workflows/ci-tests.yml`, `Drops.md`
- **背景・内容**: GitHub Actions Run `50751443884` で `fundmesh` ジョブは全工程合格（Node.js 24 / `28s`）、`test` ジョブも `test_pipeline_batch.py`（24件）まで合格したが、`testing/dp/test_template_form_specs.py` のみ `pipeline/build_form_specs.py` の `import openpyxl` で `ModuleNotFoundError` となっていたため、`.github/workflows/ci-tests.yml` の軽量テスト依存 `pip install` へ `openpyxl` を追加。

### 【Drop 118】`[DP]`/`[FM]` CI 修正（`test_pipeline_batch.py` `ndlocr-lite` モック化・Node.js 24 移行）（2026-12-21）
- **主な変更対象**: `testing/dp/test_pipeline_batch.py`, `.github/workflows/ci-tests.yml`, `Drops.md`
- **背景・内容**:
  1. GitHub Actions Run `50750886672` で `test_consolidate_pdf_storage.py`（Drop 117）および `test_abr_and_nta_api.py`（Drop 116）の合格を確認した一方、`test_pipeline_batch.py` の `test_ndlocr_device_selection_and_auto_fallback` が `ModuleNotFoundError: No module named 'ocr'` で失敗していたため、一時ダミーファイルと `patch.dict(sys.modules, {"ocr": ..., "model_download": ...})` でモック化。
  2. `fundmesh` ジョブは Node.js 22（npm 10.9.x）でも `@cloudflare/workers-utils` の任意 peerDependency（`vitest@^4.1.0 || ^5.0.0`）解決に起因する `npm ci` `EUSAGE` で失敗していたため、`.github/workflows/ci-tests.yml` の `node-version` をローカル検証環境と揃えた `'24'`（npm 11）へ更新。

### 【Drop 117】`[DP]`/`[FM]` CI 修正（Windows 8.3 パス正規化・Node.js 22 移行）（2026-12-21）
- **主な変更対象**: `scripts/consolidate_pdf_storage.py`, `.github/workflows/ci-tests.yml`, `Drops.md`
- **背景・内容**:
  1. `windows-latest` CI 上で `tempfile.TemporaryDirectory()` が返す 8.3 短縮パス（`RUNNER~1`）と `Path.resolve()` 後パス（`runneradmin`）が `_norm_key()`（`os.path.abspath` のみ）で不一致となり、`testing/dp/test_consolidate_pdf_storage.py` が `Remaining SS20261127 references in DB after remap` で失敗していたため、`Path(p).resolve()`（`OSError` 時のみ `os.path.abspath` フォールバック）へ変更。
  2. `fundmesh` CI ジョブで `EBADENGINE` 警告および Node 20（npm 10）での `@cloudflare/workers-utils` 任意 peerDependency（`vitest@^4.1.0 || ^5.0.0`）に起因する `npm ci` `EUSAGE` 失敗が出ていたため、`.github/workflows/ci-tests.yml` の `node-version` を `'20'` から `'22'` へ更新（ローカル Node 24 / npm 11 では `package-lock.json` 差分なし・`npm ci` / `npm test` / `npm run build` 合格を確認）。

### 【Drop 116】`[DP]` 軽量 CI 向け `test_abr_and_nta_api.py` の `ndlocr-lite` モック化（2026-12-21）
- **主な変更対象**: [`testing/dp/test_abr_and_nta_api.py`](file:///d:/dev/Giin/testing/dp/test_abr_and_nta_api.py), `Drops.md`
- **背景・内容**: GitHub Actions `CI Tests`（`.github/workflows/ci-tests.yml`）は軽量依存のみをインストールしており `ndlocr-lite`（`ocr` / `model_download`）を含まないため、`test_horizontal_fail_fast_guards_for_required_local_files_and_services` が `pipeline/extractor.py` の `import ocr` で失敗していた。一時ダミーファイルと `patch.dict(sys.modules, {"ocr": ..., "model_download": ...})` によりモック化し、`ndlocr-lite` 未導入環境でも NPU Fail-Fast ガードがそのまま検証されるよう修正。

### 【Drop 115】`[DP]`/`[FM]` Muse worksheet 追記・確認結果反映（Stage 4＋FundMesh ローカル自動更新）Skill 新設（2026-12-21）
- **主な変更対象**: `.agents/skills/muse-worksheet/SKILL.md`（新規）, `Drops.md`
- **到達成果**:
  1. Muse Google スプレッドシート（`A1:AF`）への乖離案件追記（`scripts/sync_muse_sheet_overrides.py --append-top` の dry-run 確認〜本実行・重複除外・検算式自動付与）および確認結果の反映（`scripts/backup_private_dbs.py` → `--sync-overrides` dry-run/本実行 → `seijishikin_overrides/R7_verified.json` アトミック更新 → `run_phase1_refresh.py --production --stage4-only`）を定型化するワークスペース Skill を新設。
  2. 新規反映（`applied_count > 0`）かつ Stage 4 成功後に `fundmesh/` のローカル環境（`export_from_giin.py --target local`＋`seed_d1.py --fast-local`）まで自動更新する手順を統合し、本番リモート操作（`--remote` / `wrangler deploy`）の明示承認ガードおよび恒等式 NG 推測補完禁止ルールを明文化。

### 【Drop 114】`[DP]`/`[FM]` `未判定 158` 件（`zero_excluded`）の表紙区分確定 & `build_r7_org_catalog.py` `batch.db` 表紙読取対応（2026-12-21）
- **主な変更対象**: `scripts/classify_unresolved_zero_covers.py`（新規）, `scripts/build_r7_org_catalog.py`, `testing/dp/test_r7_org_catalog.py`, `Drops.md`
- **原因**: Drop 105 で `son2_zero_skip=True` により `zero_excluded` 判定された 158 団体のうち 157 件で表紙（`page_no=1`）が `is_skipped=1`（残り 1 件はテキスト OCR で区分未検出）。また `build_r7_org_catalog.py` が `batch.db` `page_jobs`（`detected_form_no=1`）の `structured_json` を参照していなかった。
- **到達成果・定量数値**:
  1. `scripts/classify_unresolved_zero_covers.py` を新設し、`gemini-decision-2` により 158 件の表紙画像を判定・`batch.db` `page_jobs`（`page_no=1`）へ 50 件分割コミットで反映（`errors=0`, `unclear=0`, 最低確信度 `0.9883`, 入力 `358,590` tokens, 推定費用 `\$0.03587`）。3 件（`新党大地標茶町支部`・`はぎはら仁後援会`・`佐藤功平後援会`）の原本表紙目視で全件一致を確認。
  2. `scripts/build_r7_org_catalog.py` に `_load_batch_cover_categories()` を追加し、`testing/dp/test_r7_org_catalog.py` に単体テストを追加。
  3. `r7_org_catalog` / `public.db`（`quality_org_coverage`） / `FundMesh` ローカル静的資産を再生成：
     - `未判定`（`zero_excluded`）: **`158 → 0`**（`category_source='batch_cover_f1': 158`、`non_report` の 80 件は分母除外対象）
     - `その他の政治団体`: `45,406`（`zero_excluded=629`） → **`45,564`（`zero_excluded=787`, `+158`）**
     - `資金管理団体`: `11,280`（`zero_excluded=152`） → **`11,297`（`zero_excluded=169`, `+17`）**
     - `国会議員関係政治団体`: `3,292`（`zero_excluded=130`） → **`3,294`（`zero_excluded=132`, `+2`）**

### 【Drop 113】`[DP]`/`[GI]`/`[FM]` モノレポ統合 パターン A (`CR-MC-01`)（2026-12-21）
- **主な変更対象**: `fundmesh/`（`git subtree add` 履歴付き取り込み、`fundmesh/LICENSE`・`fundmesh/.github/workflows/ci-tests.yml` 重複削除）、`fundmesh/scripts/export_from_giin.py`, `fundmesh/scripts/ensure_abr_server.py`, `fundmesh/scripts/test_export_from_giin.py`, `fundmesh/AGENTS.md`, `fundmesh/README.md`, `fundmesh/THIRD_PARTY_LICENSES.md`, `testing/run_test_suite.py`, `.github/workflows/ci-tests.yml`, `.gitignore`, `AGENTS.md`, `README.md`, `Drops.md`
- **到達成果**:
  1. `sibw-dev/FundMesh`（`780bbf5`）のコミット履歴を保持したまま `fundmesh/` へ統合（`git subtree add`、`--squash` なし）。
  2. `resolve_giin_dir()`（`export_from_giin.py` / `ensure_abr_server.py`）を「引数 → `GIIN_DIR` → モノレポ親ディレクトリ → 兄弟 `../Giin`」の互換解決へ更新し、単体テストも更新。
  3. GitHub Actions CI（`.github/workflows/ci-tests.yml`）に `fundmesh` ジョブを統合し、`testing/run_test_suite.py` の `excluded_dirs` に `node_modules` / `.wrangler` を追加。
  4. ルート `LICENSE` へ一本化し、ドキュメント・規約（`AGENTS.md` / `fundmesh/AGENTS.md` / `README.md` / `fundmesh/README.md`）をモノレポ構成へ更新。
  5. **`git-filter-repo` による履歴パージ & 統合後実測**: 全 `40` リモートブランチから `seijishikin_donors.js` および旧 `data/csv/` を完全パージ（ミラー `42.64 → 33.62 MiB`・該当コミット `41 → 0` 件、独立クリーン検証 `0` 件）。パージ・統合後の `sibw-dev/Giin` HEAD 追跡規模は **`260` ファイル・`9.58 MiB`**（`10,046,693 bytes`）。なお過去履歴上の `data/political_funds_public.db`（`84.71 MB`）はパージ不要判断により保持。
  6. **旧 `sibw-dev/FundMesh` アーカイブ化**: `README.md` 先頭へモノレポ移行案内を追記・Push（`14f43f7`）し、Read-Only Archive 化（`isArchived: true`, `archivedAt: 2026-12-21T06:15:25Z`）を完了。

### 【Drop 112】`[DP]`/`[GI]`/`[FM]` コンプライアンス高優先 3 件是正 & モノレポ統合方針反映 (`CR-CP-01`〜`03`)（2026-12-21）
- **主な変更対象**:
  - `Giin`: `seijishikin_donors.js`（削除）、`pipeline/domain.py`, `pipeline/exporters.py`, `scripts/run_phase1_refresh.py`, `.github/workflows/muse-sync.yml`, `AGENTS.md`, `testing/dp/test_core_ssot.py`, `LICENSE`（新規）, `README.md`, `requirements.txt`, `THIRD_PARTY_LICENSES.md`（新規）, `NOTICE`（新規）, `Drops.md`
  - `FundMesh`: `LICENSE`（新規）, `THIRD_PARTY_LICENSES.md`（新規）, `README.md`
- **到達成果・定量数値**:
  1. **`CR-CP-01`（`seijishikin_donors.js` 完全廃止）**: UI 廃止済（Drop 98）かつ個人寄附者実名を含んでいた `seijishikin_donors.js`（`9.40 MiB`）を HEAD から `git rm` し、`DEFAULT_DONORS_JS_PATH`・`export_donors_js()`・`--donors-js`・`muse-sync.yml` 対象配列・`run_phase1_refresh.py` 出力ステップを撤去。再混入防止テスト（`test_retired_donors_js_is_absent_from_repo_root`）を追加（Drop 113 と併せて `git-filter-repo` により全ブランチの履歴から `seijishikin_donors.js` および旧 `data/csv/` を完全パージ済）。
  2. **`CR-CP-02`（MIT License 統一）**: `Giin`・`FundMesh` 両リポジトリに `LICENSE`（MIT License、`Copyright (c) 2026 Kozzy (sibw.dev)`）を新設し、`README.md` にライセンスおよび出典規約セクションを追記。全領域 Public / MIT 方針を確定し、モノレポ統合の前提条件を解消。
  3. **`CR-CP-03`（依存・サードパーティ通知整備）**: `requirements.txt` に `ndlocr-lite`, `cryptography`, `openpyxl`, `PyYAML`, `onnxruntime`（DirectML 注記付）, `tokenizers` を追記。`Giin` に `THIRD_PARTY_LICENSES.md`（`pypdfium2` `LicenseRef-PdfiumThirdParty`・`ndlocr-lite` CC BY 4.0 無改変利用等）と `NOTICE`、`FundMesh` に `THIRD_PARTY_LICENSES.md` を作成。
  4. **ロードマップ更新**: 旧 `Track [Repo-Three-Way-Split]`（`CR-RS-02` 物理 3 分割不採用）を `Track [Repo-Monorepo-Consolidation]`（パターン A：`Giin` へ `fundmesh/` 取り込み）へ差し替え。

### 【Drop 111】`[DP]`/`[FM]` 「データ調整中」Priority 1 完全ゼロ化 & Phase A 横断 L2 修復 (`CR-BA-01` / `CR-BA-04`)（2026-12-20）
- **主な変更対象**: `scripts/recover_missing_form13.py`, `scripts/reocr_100m_targets.py`, `scripts/sync_muse_sheet_overrides.py`, `seijishikin_overrides/R7_verified.json`, `pipeline/forms/amount_cells.py`, `pipeline/forms/summary.py`, `pipeline/forms/legacy.py`, `pipeline/forms/details.py`, `pipeline/validator.py`, `pipeline/base_db/reconcile_summary.py`, `scripts/oneoff/reparse_summary_from_raw.py`, `pipeline/org_matching.py`, `Drops.md`
- **到達成果・定量数値**:
  1. **`CR-BA-01`（Priority 1 完全ゼロ化）**: `資金管理=1 ／ 国会議員関係=1` について、初期 `293 / 921 (31.8%)` 団体・`306 / 970 (31.5%)` 報告書 → NPU 再 OCR＋目視 30 件＋Muse 259 件（Issue #2）反映により **`0 / 921 (0.0%)` 団体・`0 / 970 (0.0%)` 報告書** を達成。
  2. **`CR-BA-04`（横断 L2 Phase A 修復）**: ①単位ヘッダ誤読結合による百万桁脱落修復、②`その13` 1桁枠小計の末尾備考数値優先バグ修正、③3桁枠ゼロ欠落・空白混じり4ゼロ・大阪府4枠行コード正規化と過小抽出明細再パース、④党費見出し行 `1`／`員数` 上書き防止、⑤寄附 `(ア)` ラベル欠損補完＆`小計` 2-of-3 逆算、⑥`form_03..07` 誤混入 `その13` 頁の自動救済・明細除去、⑦`その13` 10細目計一致＆繰越差額一致（Pattern L）ソルバー＋`reparse_summary_from_raw.py` 5列部分オーバーライド保護修正を実施。
  3. **全体改善**: `base.db` L2 更新 **`1,402` 件**（`either_mismatch: 6,608 → 5,725 [-883]`）＋オーバーライド保護再修復 **`28` 件**、`public.db` `0円完全一致: 8,016 → 8,125 (+109)`、団体調整中 **`5,766 → 5,658 / 13,433 (-108)`**。
  4. **付随是正（同スナップショット反映）**: `is_fund_management_org` 法令／ノイズ修正（`資金管理=1`: `2,447 → 1,604`、調整中 `679 → 280`）、`gemini-decision-2` 表紙判定 `241` 件（`0 errors`・計 `\$0.06533`、`form_01_cover` 昇格 `114` 件・誤検出クリア `3` 件、`号数空: 39 → 1`）。

### 【Drop 110】`[DP]`/`[FM]` 政治団体区分 MECE 4区分化 & 総務省 `2025/12/31` 公式名簿 8 PDF 突合 (`CR-OC-01` / `CR-OC-02`)（2026-12-19）
- **主な変更対象**: `pipeline/domain.py`, `pipeline/core_schema.py`, `pipeline/core_etl.py`, `pipeline/exporters.py`, `pipeline/mic_registry.py`, `pipeline/org_matching.py`, `testing/dp/test_mece_org_category.py`, `Drops.md`
- **到達成果・定量数値**:
  1. **`CR-OC-01`（スキーマ再設計）**: `org_category` を MECE 4 区分（`政党` ／ `政党の支部` ／ `政治資金団体` ／ `その他の政治団体`）へ再編し、直交 2 属性フラグ（`is_fund_management_org`・`is_diet_member_related_org`）および `law_clause`（1号/2号/3号/みなし1号）へ分離・拡張。
  2. **`CR-OC-02`（総務省 `2025/12/31` 公式名簿 8 PDF 突合）**: `Reports/List/20251231` 全 8 種（`政党=14`, `政治資金団体=3`, `政党の支部=157`, `その他の政治団体=2,925`, `資金管理団体=522`, `国会議員関係_資金管理団体=597`, `国会議員関係_政治団体（総務省）=816`, `国会議員関係_政治団体（都道府県）=総務539＋都道府県1,370`）を 100% 抽出し `mic_org_registry_20251231.json` へキャッシュ化。括弧付き別団体の誤マッチガード込みで `政党=13`, `政治資金団体=3`, `政党の支部=7,869`, `その他の政治団体=5,548`、`law_clause` 付与 `2,060 / 2,915` 団体（`1号=1,005`, `1号・2号=722`, `2号=263`, `3号=50` 等）。
  3. 残工程 `CR-OC-03`（検索・フィルタ UI の 4区分＋2属性トグル・本番反映）は `Track [DP-FM-MECE-Org-Category]` にて継続管理。

### 【Drop 109】`[FM]` 政治資金フロー可視化ツール UI/UX 改善 (`CR-FMUX-01`〜`11`・Track 完了)（2026-12-21 アーカイブ）
- **主な変更対象**: `FundMesh/index.html`, `FundMesh/src/index.css`, `FundMesh/src/App.tsx`, `FundMesh/src/components/HeaderBar.tsx`, `FundMesh/src/components/DetailPopup.tsx`, `FundMesh/src/components/GraphStage.tsx`, `Drops.md`
- **到達成果（全 11 項目完了）**:
  - `CR-FMUX-01`: ヘッダー・`DetailPopup`・ズームボタン・凡例の重なり解消（`ResizeObserver` 連動）。
  - `CR-FMUX-02`: タイトル統一（「政治資金フロー可視化ツール」）、「データ調整中」重複整理（黄色バナーのみ維持）、凡例折りたたみ化。
  - `CR-FMUX-03`: 25件打ち切り解消（`+25件`／`すべて表示`・インライン絞り込み）。
  - `CR-FMUX-04`: ノード遷移の「戻る／進む」履歴と URL クエリ同期（`?year=&node=&party=&flow=&min=`）。
  - `CR-FMUX-05`: 政党クイックジャンプバー（`#party-jump-rail`）。
  - `CR-FMUX-06`: `DetailPopup` リスト項目ホバー ↔ キャンバス強調連動。
  - `CR-FMUX-07`: キーボードショートカット（`Esc`, `/`, `Ctrl+K`, `↑`/`↓`＋`Enter`）とフィルタ一括リセット。
  - `CR-FMUX-08`: 選択中ノード周辺のラベル重なり抑制（上位 8 件のみ常時表示）。
  - `CR-FMUX-09`: 収支内訳のミニ構成比バー（3px）・コンパクト億円表記・`0円` 項目折りたたみ。
  - `CR-FMUX-10`: 凡例の網羅化（政党・議員・政党系団体・その他の政治団体）。
  - `CR-FMUX-11`: モバイル・狭幅ウィンドウ対応（`.detail-popup-sheet` ボトムシート化・凡例自動退避）。

### 【Drop 108】`[DP]`/`[GI]`/`[FM]` テスト保守性リファクタリング & UI スモークテスト導入（`CR-TA-01..03`・Track 完了）（2026-12-21）
- **主な変更対象**: [`FundMesh/scripts/_test_export_fixtures.py`](file:///D:/dev/FundMesh/scripts/_test_export_fixtures.py), [`FundMesh/scripts/test_export_from_giin.py`](file:///D:/dev/FundMesh/scripts/test_export_from_giin.py), [`FundMesh/scripts/test_d1_diff_and_seed.py`](file:///D:/dev/FundMesh/scripts/test_d1_diff_and_seed.py), [`FundMesh/scripts/test_public_safety_and_feedback.py`](file:///D:/dev/FundMesh/scripts/test_public_safety_and_feedback.py), [`FundMesh/scripts/test_analytics_and_quality.py`](file:///D:/dev/FundMesh/scripts/test_analytics_and_quality.py), [`FundMesh/.github/workflows/ci-tests.yml`](file:///D:/dev/FundMesh/.github/workflows/ci-tests.yml), [`FundMesh/src/components/__tests__/DetailPopup.test.tsx`](file:///D:/dev/FundMesh/src/components/__tests__/DetailPopup.test.tsx), [`FundMesh/src/components/__tests__/DataQualityView.test.tsx`](file:///D:/dev/FundMesh/src/components/__tests__/DataQualityView.test.tsx), [`FundMesh/package.json`](file:///D:/dev/FundMesh/package.json), [`testing/dp/_fixtures.py`](file:///d:/dev/Giin/testing/dp/_fixtures.py), [`testing/dp/test_public_db_contract.py`](file:///d:/dev/Giin/testing/dp/test_public_db_contract.py), [`testing/dp/test_core_ssot.py`](file:///d:/dev/Giin/testing/dp/test_core_ssot.py), [`testing/dp/test_summary_top10_fixes.py`](file:///d:/dev/Giin/testing/dp/test_summary_top10_fixes.py), [`testing/run_test_suite.py`](file:///d:/dev/Giin/testing/run_test_suite.py), [`testing/giin/test_gate1_html_inspector.py`](file:///d:/dev/Giin/testing/giin/test_gate1_html_inspector.py), `Drops.md`
- **到達成果**:
  1. **`CR-TA-01`（肥大テスト分割・共通フィクスチャ化）**:
     - `FundMesh/scripts/test_export_from_giin.py`（約 2,416 行）を共有フィクスチャ `_test_export_fixtures.py`＋機能別 4 モジュール（`test_export_from_giin.py`・`test_d1_diff_and_seed.py`・`test_public_safety_and_feedback.py`・`test_analytics_and_quality.py`）へ分割。CI を `unittest discover -s scripts -p "test_*.py"` 化（全 5 ファイル **50/50 OK / `0.805s`**、警告 0）。
     - `testing/dp/_fixtures.py`（`StubAddrResolver`・`create_minimal_giin_inputs`・`create_base_db_with_core_schema`）を新設し、`test_public_db_contract.py`・`test_core_ssot.py` の重複ボイラープレートを削減。
     - `testing/dp/test_summary_top10_fixes.py`（22 件）を 4 つのパターン別テストクラス（`TestSummaryDuesAndMultiNumberCells` / `TestSummaryPrefectureCodeAndLayout` / `TestSummaryOutlierAndCrossFormRepairs` / `TestSummaryDropPatternGuards`）へ整理。
  2. **`CR-TA-02`（FundMesh 主要 React コンポーネント選択的スモークテスト）**:
     - `@testing-library/react`・`jsdom` を devDependencies へ追加（React 19 競合なし）し、`DetailPopup.test.tsx`（調整中バナー・PDF リンク・本番でのフィードバック UI 非表示／localhost 表示）・`DataQualityView.test.tsx`（MECE 4 区分・属性・都道府県表・エラー時表示）を実装。
  3. **`CR-TA-03`（Gate 1 HTML 構造化検証）**:
     - `testing/run_test_suite.py` に標準ライブラリ `html.parser.HTMLParser` ベースの `_IndexHtmlInspector` / `inspect_index_html()` を導入し、属性順・空白差に耐性ある要素 ID・テキスト・`canonical`・OGP/Twitter・フッターリンク検査へ移行。`testing/giin/test_gate1_html_inspector.py`（3 件）を追加し、Giin 全スイート（147 Python ファイル + Giin 6 + DP 36 + Node.js 3）**`21.55s` 合格**。

### 【Drop 107】`[DP]`/`[GI]`/`[FM]` テスト品質・高速化・カバレッジ補完・GitHub Actions CI 整備（優先度 S＋A 全 7 項目完了）（2026-12-21）
- **主な変更対象**: [`testing/run_test_suite.py`](file:///d:/dev/Giin/testing/run_test_suite.py), [`testing/dp/_test_env.py`](file:///d:/dev/Giin/testing/dp/_test_env.py), [`testing/dp/test_pipeline_batch.py`](file:///d:/dev/Giin/testing/dp/test_pipeline_batch.py), [`testing/dp/test_abr_and_nta_api.py`](file:///d:/dev/Giin/testing/dp/test_abr_and_nta_api.py), [`testing/dp/test_cleansing.py`](file:///d:/dev/Giin/testing/dp/test_cleansing.py), [`testing/dp/test_pipeline_integration.py`](file:///d:/dev/Giin/testing/dp/test_pipeline_integration.py), [`testing/dp/test_r7_org_catalog.py`](file:///d:/dev/Giin/testing/dp/test_r7_org_catalog.py), [`testing/dp/test_ov_backend.py`](file:///d:/dev/Giin/testing/dp/test_ov_backend.py), [`testing/dp/test_digitize_catalog_targets.py`](file:///d:/dev/Giin/testing/dp/test_digitize_catalog_targets.py), [`testing/dp/test_public_db_contract.py`](file:///d:/dev/Giin/testing/dp/test_public_db_contract.py), [`testing/dp/test_core_ssot.py`](file:///d:/dev/Giin/testing/dp/test_core_ssot.py), [`testing/giin/test_render_runtime.js`](file:///d:/dev/Giin/testing/giin/test_render_runtime.js), [`testing/giin/test_build_pages_dist.py`](file:///d:/dev/Giin/testing/giin/test_build_pages_dist.py), [`pipeline/ov_backend.py`](file:///d:/dev/Giin/pipeline/ov_backend.py), [`.github/workflows/ci-tests.yml`](file:///d:/dev/Giin/.github/workflows/ci-tests.yml), [`FundMesh/src/lib/__tests__/workerRoutes.test.ts`](file:///D:/dev/FundMesh/src/lib/__tests__/workerRoutes.test.ts), [`FundMesh/scripts/seed_d1.py`](file:///D:/dev/FundMesh/scripts/seed_d1.py), [`FundMesh/scripts/test_export_from_giin.py`](file:///D:/dev/FundMesh/scripts/test_export_from_giin.py), [`FundMesh/.github/workflows/ci-tests.yml`](file:///D:/dev/FundMesh/.github/workflows/ci-tests.yml), `Drops.md`
- **到達成果・定量 Before / After**:
  1. **S-1（低速実 OCR/NPU 分離 & ABR 拒否ポート待ち解消）**:
     - `testing/run_test_suite.py --scope all`: **`93.08s → 17.53s`（ライブ ABR 込み・`5.3倍`高速化）**、**`--skip-live-abr`: `17.58s`**（145 Python ファイル `py_compile` + Giin 5 ファイル + DP 36 ファイル + Node.js 3 本）。
     - `--include-slow-ocr`（`GIIN_RUN_SLOW_OCR=1`）で実 OCR/NPU 推論テストをオプトイン分離（`test_rapidocr_engine_cell_and_batch` 個別実行 `2.605s` 合格）。
     - `test_abr_and_nta_api.py` の `127.0.0.1:59999` 待機を即時 `ConnectionRefusedError` モックへ置換。`test_pipeline_batch.py` に `_load_test_font()` 導入・未使用変数 `sum_grid` 削除・`--skip-postprocess` による完全オフライン化。
  2. **S-2（`GIIN_SKIP_LIVE_ABR=1` 結線 & オフラインスタブ化）**:
     - `testing/dp/_test_env.py`（`skip_if_live_abr_disabled()`）を新設し、`test_cleansing.py` のライブ ABR 照合 3 テストへ適用・境界系と `validate_records` はスタブ化。`test_pipeline_integration.py` も `_fake_abr_http` + `_StubCorpForBatch` で完全オフライン化。
  3. **S-3（本番生データ・ローカル絶対パス依存の除去）**:
     - `test_render_runtime.js` のハードコード値（`712`名・`66,703,860円`・`61,913,127円`・`合計 (5団体)`・`102430_0022.pdf`）を `window.DIET_DATA` / `window.SEIJISHIKIN_DATA` 由来の動的検証へ置換（PDF リンクは `app.js` 実装に合わせ `source_url` で照合）。
     - `test_r7_org_catalog.py` の `D:\dev\Giin\Reports\err\...` 参照を `tempfile` 最小 HTML フィクスチャへ置換。
  4. **S-4（未テスト重要モジュール・Worker ルート・契約検証補完）**:
     - `FundMesh/src/lib/__tests__/workerRoutes.test.ts`（6 件）を新設: `/api/feedback` の `cf-ray` / `host` / `x-forwarded-host` / `origin` 403 拒否・CRUD/405、`/api/search` の `全国→総務省` / `limit` 上限 / レガシー列フォールバック、`/api/node/:id/neighbors`・`/api/meta`・404・ASSETS 委譲を検証（Vitest **8 ファイル / 44 件 `455ms`** 合格）。
     - `testing/dp/test_ov_backend.py`（4 件・`DEIM`/`PARSEQ` 任意依存ガード併用）、`testing/dp/test_digitize_catalog_targets.py`（2 件）、`testing/giin/test_build_pages_dist.py`（3 件）を新設。
     - `testing/dp/test_public_db_contract.py` に `color_hex`・個人 `office_address` 空文字（`income_lines`/`expense_lines`）・`non_report` 分母除外・合計恒等式アサーションを追加。
  5. **A-1（GitHub Actions 軽量 CI ワークフロー新設）**:
     - `Giin/.github/workflows/ci-tests.yml`（Windows / `python testing/run_test_suite.py --skip-live-abr`）と `FundMesh/.github/workflows/ci-tests.yml`（Ubuntu / `npm ci` + `npm test` + `npm run build` + Python unittest）を新設し `yaml.safe_load` 検証済み。
  6. **A-2 / A-3（エッジケース補強 & `ResourceWarning` 解消）**:
     - `apply_overrides_fast()` の部分内訳上書き・ファイル名マッチ・`core_reports` 不在/空 Fail-Fast 検証を追加。
     - `FundMesh/scripts/seed_d1.py` `_run_fast_local_diff_sqlite()` に `sqlite3.Error` 時 `rollback()` を追加し、バッチ失敗時ロールバック・台帳未更新・`metadata.sqlite*` 保護・個人名リーク拒否テストを追加（FundMesh Python **`50/50 OK` / `0.672s`**、`npm run build` 合格）。
     - `test_core_ssot.py`（2 箇所）および `test_export_from_giin.py`（4 箇所）の `ResourceWarning` を **`6 → 0`** へ解消。
  7. **残作業（優先度 B）**: Track `[Test-Architecture-And-UI-Smoke]`（`CR-TA-01..03`）として `Drops.md` へ記録。

### 【Drop 106】`[DP]`/`[GI]`/`[FM]` PDF読み取り〜FundMesh反映 パイプライン＆テスト全体高速化（全9項目・3-Wave 完了）（2026-12-21）
- **主な変更対象**: [`run_batch.py`](file:///d:/dev/Giin/run_batch.py), [`scripts/run_phase1_refresh.py`](file:///d:/dev/Giin/scripts/run_phase1_refresh.py), [`pipeline/exporters.py`](file:///d:/dev/Giin/pipeline/exporters.py), [`pipeline/core_etl.py`](file:///d:/dev/Giin/pipeline/core_etl.py), [`pipeline/ov_backend.py`](file:///d:/dev/Giin/pipeline/ov_backend.py), [`pipeline/extractor.py`](file:///d:/dev/Giin/pipeline/extractor.py), [`pipeline/db.py`](file:///d:/dev/Giin/pipeline/db.py), [`pipeline/postprocess.py`](file:///d:/dev/Giin/pipeline/postprocess.py), [`pipeline/cleansing/address.py`](file:///d:/dev/Giin/pipeline/cleansing/address.py), [`pipeline/cleansing/abr_geocoder.py`](file:///d:/dev/Giin/pipeline/cleansing/abr_geocoder.py), [`testing/run_test_suite.py`](file:///d:/dev/Giin/testing/run_test_suite.py), [`testing/dp/test_public_db_contract.py`](file:///d:/dev/Giin/testing/dp/test_public_db_contract.py), [`FundMesh/scripts/export_from_giin.py`](file:///D:/dev/FundMesh/scripts/export_from_giin.py), [`FundMesh/scripts/seed_d1.py`](file:///D:/dev/FundMesh/scripts/seed_d1.py), `Drops.md`
- **到達成果・定量 Before / After**:
  1. **Wave 1（優先度 S・`CR-PA-01..04`）**:
     - `run_batch.py`: `base.db` 同期を既定で `only_file_ids` 差分同期化（`--full-base-sync` で全件）。
     - `export_donors_js` / `export_summary_js` 2段 `public.db` 参照化: **`donors.js` `41.38s → 0.54s`（`76.6倍`）**、**`summary.js` `0.40s → 0.07s`（`5.7倍`）**。
     - Stage 4 `--overrides-only`（`apply_overrides_fast`）: **`239.25s → 0.20s`（`1,196倍`）**（`14,103` 報告書・`959` 件照合）。
     - FundMesh `--verify-public-stage`: 1 回のグラフ構築・レイアウト計算を再利用しメモリ上匿名化で `.tmp_public_data_stage` を検証（3 回実行→1 回化、`public/data` 非汚染）。
  2. **Wave 2（優先度 A・`CR-PA-05..07`）**:
     - 独立 GPU（`NVIDIA GeForce GT 1030`）検証: `onnxruntime-directml 1.24.4` 導入により単体 PARSeq **`24.6 inf/s`**（OpenVINO OpenCL `2.2 inf/s` の `11倍`）・全 4 モデル argmax 一致 `100.0%`・CPU 速度退行ゼロ（`34.9 inf/s`）を達成。実 PDF 100 頁 A/B ベンチマークでは `NPU:1+iGPU:1+CPU:6` **`120.77s (0.83 p/s)`** vs `+GT 1030` **`134.47s (0.74 p/s)`**（定常区間 55s で同一・初期化/競合で `+13.7s`）のため、計画基準に従い **`enable_dgpu=False` を既定値** とし `--enable-dgpu` / `--device dgpu` オプトイン対応として保持。
     - `register_pdf_files()` `(file_size, mtime_ns)` 高速スキャン: 666 PDF 再スキャン **`37.83s → 0.255s`（`148.3倍`）**。
     - L1 `only_unenriched=True` 既定化 + `prefetch_batch_addresses()`（ABR Port `8013` 重複排除並列解決）+ 50 ファイル分割コミット化。
  3. **Wave 3（優先度 B・`CR-PA-08..09`）**:
     - FundMesh ローカル D1 `--fast-local --diff`（`wrangler` 起動ゼロ・差分 SQL 直接適用）および `--prune-stale-local`（`metadata.sqlite` 保護付）を実装。実環境で孤立 SQLite **`107.73 MiB` 削除**（`ocr_feedback=36` 保持）。
     - `testing/run_test_suite.py`: Gate 1 `dist/` `(size, mtime_ns)` 差分スキップ（`--force-dist` 対応）、Gate 2 並列 `py_compile`（8 スレッド）＋単一プロセス統合実行（`--skip-live-abr` 対応）、公開 DB スキーマ契約テスト（`test_public_db_contract.py`）新設、旧 `testing/__pycache__` 清掃。
  4. **検証ゲート**: Giin `run_test_suite.py --scope giin` **`4.08s` PASS**・`--scope all`（全 141 Python 構文＋Giin 4 本＋DP 34 本）**`93.08s` 全 PASS**。FundMesh `test_export_from_giin.py` + `test_deploy_prod.py` **`49/49 OK`**。

### 【Drop 105】`[DP]`/`[FM]` 未データ化 `政党の支部` 146件・`未判定` 465件 全件データ化・非報告書 `non_report` 分母除外・`base.db` 差分同期基盤 (`only_file_ids`)（2026-12-21）
- **主な変更対象**: [`pipeline/base_db/sync.py`](file:///d:/dev/Giin/pipeline/base_db/sync.py), [`pipeline/exporters.py`](file:///d:/dev/Giin/pipeline/exporters.py), [`scripts/build_r7_org_catalog.py`](file:///d:/dev/Giin/scripts/build_r7_org_catalog.py), [`scripts/digitize_catalog_targets.py`](file:///d:/dev/Giin/scripts/digitize_catalog_targets.py), [`testing/dp/test_pdf_coverage_export.py`](file:///d:/dev/Giin/testing/dp/test_pdf_coverage_export.py), `Drops.md`
- **到達成果・定量数値**:
  1. **非報告書（`status = 'non_report'`）の分母除外**: `build_r7_org_catalog.py` に `is_non_report_pdf()`（案内・閲覧場所・記載例 PDF 等）および `batch.db` `page_jobs` 全頁完了かつ様式 `1..20` ゼロの自動判定と優先度ランク（`_CATALOG_STATUS_RANK`）を導入。`populate_public_quality_org_coverage()` で `non_report` を `zero_excluded_orgs` に入れず分母（`total_orgs`）加算前にスキップ（`未判定` 内の統計表・索引・要領等 **`80` 件** を分母から除外）。
  2. **マルチデバイス L0 OCR & L1 ENRICH（ローカル `ndlocr-lite` のみ・API コストゼロ）**: `npu:1 gpu:1` 固定で `cpu: 4/6/8` を実測比較し、定常最高速の **`workers=8`（`npu:1 gpu:1 cpu:6`、定常 `1.32 p/s`、RAM 最大 `85.7%`）** を採用。対象 `666` PDF（`5,515` 頁）を処理し、`pending=0`（`48分31秒`・平均 `1.74 p/s`・エラー/警告 `0` 件）、L1 `498/498` 件完了・収支0円新規判定 `168` 件。
  3. **`base.db` 差分同期基盤（`only_file_ids`）**: `sync_batch_db_to_base_db()` に `only_file_ids` を追加して全件再同期（約 `15.7` 時間）を回避し、新規レポート該当 **`420` PDF（`254` 報告書・`1,476` 固定様式・`14,282` 明細行）のみを `42.13` 秒** で非破壊同期。
  4. **カバレッジ & Stage 4 SSoT 監査**: `public.db` `quality_org_coverage` にて **`政党の支部` 未データ化 `146 → 0`**（計 `8,124` / 一致 `4,092` / 調整中 `3,787` / 0円 `245`）、**`未判定` 未データ化 `465 → 0`**（計 `158` / 0円 `158`、`non_report` `80` 件分母除外）、`その他の政治団体` 一致 `+123` / 調整中 `+106`、`SUM(prefecture) == SUM(category) == (53,704 / 7,953 / 5,718 / 1,032 / 39,001)`。`base_reports` **`13,849 → 14,103`（`+254`）**、`0円完全一致` **`8,125 → 8,314`（`+189`）**。
  5. **FundMesh ローカル反映 & 検証ゲート**: ローカル D1 `orgs=12,382 / nodes=205,503 / edges=278,353`（`590/590` バッチ、`748.16 MiB`）、`ocr_feedback=36` 件保持、`verify_public_assets.py` PASS（`files=167`, `individuals_verified=118,381`）。Giin DP `26/26 OK`・`scope=giin` Gate 1〜4 全 PASS、FundMesh `test_export_from_giin.py` `44/44 OK`・Vitest `38/38 passed`・`npm run build` OK。

### 【Drop 104】`[DP]`/`[FM]` 既存 13,849 団体 経常経費・政治活動費明細 補完（L2 費目 NULL 解消・マルチデバイス L0 再 OCR・異常行サニタイズ・15/16 号様式格納）（2026-12-21）
- **主な変更対象**: [`pipeline/forms/legacy.py`](file:///d:/dev/Giin/pipeline/forms/legacy.py), [`scripts/recover_expense_details_l2.py`](file:///d:/dev/Giin/scripts/recover_expense_details_l2.py), [`scripts/reocr_expense_details_l0.py`](file:///d:/dev/Giin/scripts/reocr_expense_details_l0.py), [`scripts/sanitize_drop104_l0_rows.py`](file:///d:/dev/Giin/scripts/sanitize_drop104_l0_rows.py), [`testing/dp/test_expense_details_recovery.py`](file:///d:/dev/Giin/testing/dp/test_expense_details_recovery.py), `Drops.md`
- **到達成果・定量数値**:
  1. **L2 費目 `item_category` NULL 解消（OCR ゼロ）**: 決定的 4 ルール（同一頁一意・行テキスト見出し・連続前頁継承・`form_13` 単一正値）により、`form_14` NULL **`2,413 → 1,373` 行（`-43.1%`）**、`form_15` NULL **`21,840 → 11,251` 行（`-48.5%`）** へ削減（L0 新規行追加後の純減）。
  2. **L0 マルチデバイス再 OCR（ローカル `ndlocr-lite` のみ・API コストゼロ）**: Bucket A〜D（`15/16` 号様式 `720` 頁・添付誤判定スキップ `85` 頁・抽出 0 行頁 `2,436` 頁・欠落報告書未分類頁 `1,950` 頁）を並列処理（`npu:1 gpu:1 cpu:4` → `cpu:10`、`init_errors=0`）。`parse_style15_no_receipt` の「円」付き金額認識バグも修正。
  3. **L2 異常行サニタイズ & L1 差分 ENRICH**: 日付セル連結（例: `5,000,000,715`）・`form_13` 総括行混入・PARSeq 英単語反復ノイズ・15/16 号様式ノイズを決定的ルールで除去し、L1 差分 ENRICH で `12,010` 行更新 / `11,584` Entity ID 付与（ABR Port `8013`）。
  4. **Stage 4 再構築結果**: `base.db` `form_14` **`99,506 → 105,573` 行（`+6,067`）/ `2,321 → 2,519` 報告書**、`form_15` **`243,734 → 244,967` 行（`+1,233`）/ `10,702 → 10,823` 報告書**、`form_16` **`28,368 → 28,416` 行（`+48`）/ `1,641 → 1,651` 報告書**、`form_1015` **`0 → 35` 行（`15` 報告書）**、`form_1016` **`0 → 1,950` 行（`491` 報告書）**（二重計上防止のため `core_expense_lines`/`public.db` 混入 **`0` 件**）。`core_expense_lines` は `form_13` `683.7億 → 677.3億 (-6.34億)`、`form_14` `78.4億 → 83.3億 (+4.92億)`、`form_15` `1,018.8億 → 1,026.9億 (+8.14億)`、`form_16` `227.9億 → 228.5億 (+5,259万)`、`0円完全一致` **`8,125`**（回帰 `0` 件）。
  5. **FundMesh ローカル反映 & 検証**: `orgs=12,277 / nodes=204,844 / edges=277,677`（`589/589` バッチ、`748.16 MiB`）、`ocr_feedback=35` 保持、`verify_public_assets.py` PASS（`files=166`, `individuals_verified=117,710`）。Giin `test_expense_details_recovery.py` + `test_core_ssot.py` `19/19 OK`・`scope=giin` Gate 1〜4 全 PASS、FundMesh `test_export_from_giin.py` `43/43 OK`・Vitest `36/36 passed`・`npm run build` OK。

### 【Drop 103】`[DP]`/`[FM]` 政治資金 寄附者分析 職業 16 区分再編・同一ページ職業同上継承・全件表示・バー枠幅統一（2026-12-20）
- **主な変更対象**: [`pipeline/domain.py`](file:///d:/dev/Giin/pipeline/domain.py), [`pipeline/core_etl.py`](file:///d:/dev/Giin/pipeline/core_etl.py), [`testing/dp/test_core_ssot.py`](file:///d:/dev/Giin/testing/dp/test_core_ssot.py), [`FundMesh/scripts/export_from_giin.py`](file:///D:/dev/FundMesh/scripts/export_from_giin.py), [`FundMesh/src/lib/donorAnalytics.ts`](file:///D:/dev/FundMesh/src/lib/donorAnalytics.ts), [`FundMesh/src/components/DonorAnalyticsView.tsx`](file:///D:/dev/FundMesh/src/components/DonorAnalyticsView.tsx), [`FundMesh/src/lib/__tests__/donorAnalytics.test.ts`](file:///D:/dev/FundMesh/src/lib/__tests__/donorAnalytics.test.ts), `Drops.md`
- **変更内容**:
  - **職業 16 区分再編 (`pipeline/domain.py`)**: 旧「その他・不明」を「その他」（具体的記載あり・非該当）と「不明」（空欄・`-`・`不明`・継承不能な同上記号・1 文字ノイズ・相手先不明集約行）に分割し、500 名以上基準で「議員・首長」「パート・アルバイト」「政党役員・職員」「公務員・教員」を分離・新設。`政党役員` の会社役員混入、`医会議員` の医師混入、`業農`/`営者`/`自由業` 等の分類漏れを修正。
  - **同一ページ職業同上継承 (`pipeline/core_etl.py`)**: 収入明細処理で `prev_occ_by_form_page` を導入し、氏名同上時および職業欄のみが `"` / `〃` / `!!` / `同上` 等の行について同一ページ直前行の有効な個人職業を継承（直前行なしは `"不明"`）。
  - **FundMesh UI/集計更新**: `export_from_giin.py`・`donorAnalytics.ts` の空値フォールバックを `"不明"` に統一。`DonorAnalyticsView.tsx` の `renderRatioBars()` で職業（16 区分）・都道府県（49 区分）の上限を撤廃し、3 列共通グリッド＋`<React.Fragment>`＋数値右寄せで全行のバー背景枠幅を統一（セクションに `items-start` 付与）。
- **定量結果・検証**:
  - `data/political_funds_public.db`: 旧「その他・不明」**`0` 件**、残存同上記号（`"`, `〃`, `!!`, `同上`, `上同`）**`0` 件**。個人 14 区分件数（ユニーク寄附者数）: `不明` `33,737` / `無職` `28,021` / `会社員` `11,485` / `会社役員` `8,191` / `自営業・個人事業` `5,459` / `団体役員・職員` `4,449` / `議員・首長` `4,274` / `医師・医療` `2,601` / `その他` `2,591` / `パート・アルバイト` `2,010` / `政党役員・職員` `1,456` / `公務員・教員` `948` / `弁護士・士業` `911` / `農林水産業` `761`。
  - 単体テスト・ビルド: Giin `test_core_ssot.py` + `test_cleansing.py` **`24 tests OK`**、FundMesh `test_export_from_giin.py` **`43 tests OK`**・Vitest **`33 passed`**・`npm run build` **OK**。
  - ブラウザ実機確認（`http://127.0.0.1:5188/donors`, 1280×800）: 職業全 **`16`** 行・都道府県全 **`49`** 行表示、バー背景枠幅 **`min = max = 322.828125px`（差 `0px`）**、左カード上揃え（高さ `487.66px` vs 右 `1279.66px`）を確認。
  - 注: 作業中ブランチ `feature/drop102-politician-expansion-phase-b` との番号衝突回避のため Drop 103 として記録。

### 【Drop 102】`[DP]`/`[FM]` 公職者ノード拡張（非現職候補者・地方議員・首長）・`core_politicians` 部分ユニーク索引化・27列静的スキーマ (`CR-NCA-02` / Phase B・Track完了)（2026-12-20）
- **主な変更対象**: [`pipeline/core_schema.py`](file:///d:/dev/Giin/pipeline/core_schema.py), [`pipeline/mic_registry.py`](file:///d:/dev/Giin/pipeline/mic_registry.py), `pipeline/cleansing/dictionaries/mic_org_registry_20251231.json`, [`pipeline/org_matching.py`](file:///d:/dev/Giin/pipeline/org_matching.py), [`pipeline/core_etl.py`](file:///d:/dev/Giin/pipeline/core_etl.py), [`testing/dp/test_core_ssot.py`](file:///d:/dev/Giin/testing/dp/test_core_ssot.py), [`testing/dp/test_mece_org_category.py`](file:///d:/dev/Giin/testing/dp/test_mece_org_category.py), `data/giin/member_name_db.json`, `seijishikin_summary.js`, `FundMesh/migrations/0001_init.sql`, `FundMesh/scripts/d1_ledger.py`, `FundMesh/scripts/export_from_giin.py`, `FundMesh/scripts/verify_public_assets.py`, `FundMesh/worker/index.ts`, `FundMesh/src/lib/__tests__/workerCompat.test.ts`, `Drops.md`
- **到達成果・定量数値**:
  1. `core_politicians` / `politicians` の `diet_member_id` 列ユニーク制約を部分ユニーク索引（`WHERE diet_member_id != ''`）へ移行（`ensure_core_politicians_schema()` で `DROP VIEW IF EXISTS v_public_politicians` 先行実行）し、`politician_category`（MECE 4区分: `国会議員` / `地方議会議員` / `首長` / `公職（種別未記載）`）および `incumbency_status`（`incumbent` / `candidate` / `unknown`）を追加。
  2. 総務省公式ボーンデジタル PDF 4種（`Reports/List/20251231/`）から `org_person_map`（`2,058` 件、Adobe-Japan1 CID `(cid:22184)=辻`・`(cid:22191)=逢` 変換および `通称 (戸籍名)` 括弧対応）を抽出し、Tier-1 公式名簿突合＋Tier-2 表紙 `その1` 厳格検証（画像 OCR ゼロ）で非現職・地方公職者ノードを生成。
  3. Stage 4 再構築結果: `core_politicians` / `public.db` `politicians` **`712 → 1,018`（`+306`）**（国会議員/incumbent `712`, 国会議員/candidate `189`, 地方議会議員/unknown `64`, 地方議会議員/incumbent `4`, 首長/unknown `19`, 公職（種別未記載）/unknown `30`、ノイズ `0`）、`core_org_politician_links` **`1,653 → 2,345`（`+692`）**（`public.db` `org_politician_links`: `2,297`）、`self_politician_lines_linked` **`1,768`**、`0円完全一致` **`8,125`**（回帰なし）。`[GI]` `seijishikin_summary.js` は現職（`diet_member_id != ''`）限定を維持しつつ **`607 → 649` 議員 / `1,641 → 1,948` 団体**へ紐付拡充。
  4. FundMesh 側 `STATIC_NODE_COLS`（26列 → **27列**）・`entity_search` に `incumbency_status` を追加し、`worker/index.ts` で 27/26/24/22/21 列後方互換を実装。ローカル D1 `entity_search` `politician`: **`603 → 937`（`+334`）**（現職 `647` / 候補者 `180` / 地方議会議員 `61` / 首長 `19` / 種別未記載 `30`）、`ocr_feedback` `34` 件維持、`verify_public_assets.py` PASS（`files=163`, `individuals_verified=117,413`, `politician` ノイズ `0`）、Port `8012` ブラウザ実機検証完了。

### 【Drop 101】`[FM]` `node_type` / `org_category` / `attribute` 3軸再編 & ポップアップ4択UIバッジ統一 (`CR-NCA-01` / Phase A)（2026-12-20）
- **主な変更対象**: `FundMesh/migrations/0001_init.sql`, `FundMesh/scripts/d1_ledger.py`, `FundMesh/scripts/export_from_giin.py`, `FundMesh/scripts/test_export_from_giin.py`, `FundMesh/worker/index.ts`, `FundMesh/src/types/graph.ts`, `FundMesh/src/lib/format.ts`, `FundMesh/src/lib/api.ts`, `FundMesh/src/App.tsx`, `FundMesh/src/components/GraphStage.tsx`, `FundMesh/src/components/DetailPopup.tsx`, `FundMesh/src/components/HeaderBar.tsx`, `FundMesh/src/lib/__tests__/*`, `Drops.md`
- **到達成果・定量数値**:
  1. `entity_search` / `STATIC_NODE_COLS`（24列 → **26列**）へ `has_report`, `is_party_hq` 属性を追加し、`worker/index.ts` で 26 / 24 / 22 / 21 列の後方互換（旧 `('corp','政治団体')` の `('organization','政治団体',has_report=0)` 正規化含む）および `/api/meta`・`/api/search` レガシーフォールバックを実装。
  2. ローカル D1 `entity_search` 再シード結果: `('individual','個人',0,0)=115,363`, `('corp','法人その他の団体',0,0)=46,548`（旧 `('corp','政治団体')`: **`9,548 → 0` 件**）, `('organization','政治団体',0,0)=9,548`, `('party','政党の支部',1,0)=7,639`, `('organization','その他の政治団体',1,0)=4,613`, `('politician','国会議員',0,0)=603`, `('party','政党',1,1)=11`, `('party','政党',0,1)=1`（`中道改革連合`）, `('party','政党',1,0)=1`（`みんなでつくる党`）, `('organization','政治資金団体',1,0)=3`。
  3. レイアウト（`apply_radial_layout`）・`#party-jump-rail`（12政党本部のみ）・`minAmount` 免除・政党代表色優先・`DetailPopup` 収支内訳/データ調整中判定を `isPartyHqNode()` / `hasSubmittedReport()` へ分離。
  4. ポップアップ 1行目ピルを `個人 / 法人・団体 / 政治団体 / 公職者（候補者）` の 4択へ統一し、3行目を `formatNodeSubline()` へ集約（未提出政治団体は `報告書未提出 / <都道府県>`、`政党` 未提出ハブは `政党 / 報告書未提出`）。
  5. 検証結果: `scripts/test_export_from_giin.py` **`43/43` OK**、Vitest **`31/31` OK**、`npm run build` Exit `0`、`verify_public_assets.py` PASS（`files=164`, `individuals_verified=117,613`）、ローカル D1 `ocr_feedback` `34`件（`min_id=88..max_id=122`）維持、Port `8012` 実機検証（コンソール/HTTPエラー `0`件）。

### 【Drop 100】`[DP]`/`[FM]` 政治団体／法人・団体ノード分裂の横断統合 & 訂正日サフィックス除去（2026-12-20）
- **主な変更対象**: [`pipeline/core_etl.py`](file:///d:/dev/Giin/pipeline/core_etl.py), [`pipeline/org_matching.py`](file:///d:/dev/Giin/pipeline/org_matching.py), [`testing/dp/test_core_ssot.py`](file:///d:/dev/Giin/testing/dp/test_core_ssot.py), [`testing/dp/test_org_matching.py`](file:///d:/dev/Giin/testing/dp/test_org_matching.py), `data/giin/member_name_db.json`, `seijishikin_donors.js`, `seijishikin_summary.js`, `Drops.md`
- **到達成果・定量数値**:
  1. `reconcile_political_org_clusters()` に Step `(f)`（`corp_to_core_pol_org_reconcile`、`498`件統合）および Step `(g)`（`_is_clear_political_org_name` ガード付き `corp_to_counterparty_pol_org_reconcile`、`98`件統合）を追加。
  2. `clean_listed_org_name()` および `build_political_org_reconcile_key()` に `_CORRECTION_SUFFIX_RE`（`(令和X年X月X日訂正)` 等）を追加し、訂正日サフィックス付き団体名 `20`件を除去・重複相手先 `19`組を統合。
  3. `total_merged`: `5,422 → 6,051`、`inter_org_reconciliation matched`: `2,179 → 2,243`。FundMesh ローカルノード数: `204,546 → 204,369 (-177)`、`公明党熊本県本部`（`D000000029559`）・`公明党東京都本部`（`D000000022071`）の単一ノード化を確認。

### 【Drop 99】`[DP]` 巨大モジュール分割（`pipeline/forms/`, `pipeline/base_db/`, `core_etl.build_core()`）(`CR-RF-04`・Track完了)（2026-12-20）
- **主な変更対象**: `pipeline/forms/`（7サブモジュール＋`__init__.py`、`pipeline/forms.py` 廃止）, `pipeline/base_db/`（8サブモジュール＋`__init__.py`、`pipeline/base_db.py` 廃止）, `pipeline/core_etl.py`, `Drops.md`
- **到達成果・定量数値**:
  1. `pipeline/forms.py`（4,827L）を非循環 DAG 7 サブモジュール（`classifier`, `amount_cells`, `legacy`, `details`, `cover`, `summary`, `assets`）へ分割し、`__init__.py` にて全 76 定義シンボルを再エクスポート（`classifier.py` の `form_specs.json` パス深度補正済み）。
  2. `pipeline/base_db.py`（6,774L）を非循環 DAG 8 サブモジュール（`schema`, `metadata`, `reconcile_donations`, `inserters`, `reconcile_summary`, `reconcile_cross_form`, `sync`, `exports`）へ分割し、`__init__.py` にて全 80 定義シンボルを再エクスポート（`metadata.py` の `parents[2]` 補正済み、`sync.py` は `pipeline.base_db._reconcile_report_cross_forms` 経由でモック互換維持）。
  3. `pipeline/core_etl.py:build_core()` の前処理（インデックス削除＋テーブル初期化）・組織/リンク投入・後処理（名称更新・名寄せ・突合・インデックス再構築）を 3 つのプライベートヘルパー関数へ抽出。
  4. 本 Drop をもって `Track [Codebase-Refactoring-And-Modularization]`（`CR-RF-01`〜`04` → Drop 96〜99）を完了・アーカイブ化。

### 【Drop 98】`[GI]` 非表示タブ `donor-lookup`・`donor-detail-modal` 撤去と `app.js` 整理 (`CR-RF-03`)（2026-12-20）
- **主な変更対象**: `index.html`, `style.css`, `app.js`, `testing/giin/test_render_runtime.js`, `testing/run_test_suite.py`, `Drops.md`
- **到達成果・定量数値**:
  1. `index.html` から非表示の `#tab-btn-donor-lookup`・`#donor-lookup-section`・`#donor-detail-modal`（計 `-72` 行）を撤去。
  2. `app.js` から `filterDonorLookup`・`getDonorTypeBadgeClass`・`renderDonorLookup`・`openDonorModal`・`closeDonorModal`・イベントハンドラ・URL同期分岐を撤去（`2,975 → 2,544` 行、`-431` 行、残存参照 `0` 件）。`member-detail-modal` と `政治資金 寄附者分析` タブは完全維持。
  3. `style.css` から孤立ルール `#donor-lookup-table*` / `.donor-load-more-*`（`-35` 行）を撤去（`member-detail-modal` 共用の `.modal-donor-kpi-*` / `.modal-donor-ratios*` は維持）。
  4. `testing/run_test_suite.py`（Gate 1）を撤去確認アサーションへ更新し、`testing/giin/test_render_runtime.js` を 3 タブ構成＋寄附者分析検証へ整理。

### 【Drop 97】`[DP]`/`[GI]` 共通基盤統一（SQL・都道府県・`paths`/`io_utils`・SQLite timeout・UTF-8 stdio・`load_party_colors_js`）(`CR-RF-02`)（2026-12-20）
- **主な変更対象**: `pipeline/core_schema.py`, `pipeline/paths.py`, `pipeline/domain.py`, `pipeline/io_utils.py`, `pipeline/db.py`, `pipeline/mic_registry.py`, `pipeline/org_matching.py`, `pipeline/exporters.py`, `pipeline/cleansing/address.py`, `pipeline/cleansing/abr_geocoder.py`, `pipeline/cleansing/runner.py`, `pipeline/entity_id/nta_web_api.py`, `pipeline/entity_id/nta_index.py`, `pipeline/entity_id/resolver.py`, `pipeline/entity_resolution/guards.py`, `pipeline/entity_resolution/candidate_finder.py`, `giin/storage.py`, `giin/member_name_db.py`, `giin/wiki_client.py`, `scraper.py`, `run_batch.py`, `scripts/*`, `testing/dp/test_shared_helpers.py` (新規), `Drops.md`
- **到達成果・定量数値**:
  1. `pipeline/core_schema.py` に `INCOME_BREAKDOWN_COLS` / `EXPENSE_BREAKDOWN_COLS` / `income_breakdown_sum_sql()` / `expense_breakdown_sum_sql()` を定義し、`ci_muse_sync.py` / `reocr_100m_targets.py` の重複 SQL を統一。
  2. `pipeline/domain.py` に `PREFECTURE_NAMES` / `PREFECTURE_NAMES_BY_LEN` / `PREF_CODE_TO_NAME` / `PREF_NAME_TO_JIS_CODE` を追加し、`[DP]` 側 5 ファイルの 47 都道府県重複ハードコードを一本化（`giin/parsers.py` は独立境界維持）。
  3. `pipeline/paths.py` に `get_default_public_db()`、`pipeline/io_utils.py` に `configure_utf8_stdio()` / `open_sqlite()` / `sha256_file()` / `table_exists()` を集約し、全 `sqlite3.connect` の `timeout=30.0` 漏れを **0 件** 化（AST 検査済み）。
  4. `giin/storage.py` に `[GI]` 独立の `configure_utf8_stdio()` を追加し、`load_party_colors` を `load_party_colors_js` へ改名して `[DP]` 側 `load_party_colors` との同名衝突を解消。

### 【Drop 96】`[DP]` デッドコード削除・旧互換エイリアス撤去・重複OCRヘルパー共通化・単発スクリプト隔離 (`CR-RF-01`)（2026-12-20）
- **主な変更対象**: `pipeline/column_constraints.py`, `pipeline/build_form_specs.py`, `pipeline/domain.py`, `pipeline/org_matching.py`, `pipeline/core_etl.py`, `pipeline/extractor.py`, `scripts/recover_missing_form13.py`, `scripts/reocr_100m_targets.py`, `scripts/oneoff/*`, `testing/dp/test_inter_org_and_roundtrip_fixes.py`, `testing/dp/test_wave1_name_cleanup.py`, `Drops.md`
- **到達成果・定量数値**:
  1. 参照ゼロ関数 2 件（`decode_parseq_with_profile` + 未使用 `import time`, `_norm_clean`）を削除。
  2. 旧互換エイリアス 16 件（`domain.py` 5 件・`org_matching.py` 11 件）を撤去し、`core_etl.py` / `reparse_summary_from_raw.py` の参照を正規名へ統一。
  3. 完全一致重複だった `render_page_bgr` / `build_deim_row_grid` を `pipeline/extractor.py` へ集約し、`recover_missing_form13.py`・`reocr_100m_targets.py` から import（既存テスト互換維持）。
  4. 完了済みの単発修復スクリプト 7 件を `scripts/oneoff/` へ `git mv` 隔離し、リポジトリルート算出階層および関連テスト import を更新。

### 【Drop 95】`[DP]`/`[FM]` 3種別（`政党`・`政治資金団体`・`第18条の2第1項`）の「データ調整中」完全ゼロ化（2026-12-19）
- **主な変更対象**: [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py), [`seijishikin_overrides/R7_verified.json`](file:///d:/dev/Giin/seijishikin_overrides/R7_verified.json), [`testing/dp/test_summary_top10_fixes.py`](file:///d:/dev/Giin/testing/dp/test_summary_top10_fixes.py), `Drops.md`
- **到達成果・定量数値**:
  1. **汎用 L2 ルール横展開 (`pipeline/base_db.py`)**:
     - **Pattern J**（`AUTO_REPAIRED_F13_EMPTY_BOX_NOISE`）: `form_02_summary.total_expense == form_13_expense_summary.political_expense_total` かつ `ordinary_expense_total` が空枠ノイズ値（`{1,10,11,100,111,196..202}`）で `form_14` 明細 0 件の行を `0` 化（全区分で **11 件**修復、対象 `1226`, `12032`）。
     - **Pattern K**（`AUTO_REPAIRED_DONATION_IND_X1000_FROM_TOTAL`）: 単独 `donation_individual * 1000 == donation_total` が `income_current_year` と 1 円一致する桁脱落を復元（全区分で **3 件**修復、対象 `11845`）。
     - `base.db` 全 `13,328` 件適用結果: 計 **108 アクション**（Pattern H `86+3` 件含む）。対象 29 件のうち `11845`・`12032` が即座に 1 円完全一致。
  2. **原本 PDF 目視確定 (`R7_verified.json`)**:
     - 残存 27 件すべての原本 PDF（`その2`・`その3〜7`・`その13`）を目視確認し、1 円完全一致の確定値を [`R7_verified.json`](file:///d:/dev/Giin/seijishikin_overrides/R7_verified.json)（計 `561` 件）へアトミック反映（原本自体の計算誤記は `0` 件）。`org_category` は今回変更せず、将来の **`Track [DP-FM-MECE-Org-Category]`** として起票。
  3. **Stage 4 再構築 & 監査結果 (`political_funds_public.db`)**:
     - `政党`: `4/17 (23.5%)` → **`0/17 (0.0%)`**（団体単位 `0/16`）
     - `政治資金団体`: `10/29 (34.5%)` → **`0/29 (0.0%)`**（団体単位 `0/27`）
     - `政治資金規正法第18条の2第1項の規定による政治団体`: `15/26 (57.7%)` → **`0/26 (0.0%)`**（団体単位 `0/26`）
     - 全体合計: 報告書単位 `6,186 → 6,147 / 13,849 (44.4%, -39件)`、**`0円完全一致: 7,663 → 7,702件 (+39件)`**、`overrides_applied=722`。
  4. **検証・反映範囲**: `test_summary_top10_fixes.py` + `test_core_ssot.py` **`31/31 OK`**。ユーザー指定に従い **ローカル反映までで停止**（Git Push・本番リモートデプロイ未実施）。

### 【Drop 94】`[DP]`/`[FM]` 目視レビュー（83件）横断品質改善 Wave 1〜3 完了（2026-12-19）
- **主な変更対象**: [`pipeline/cleansing/name.py`](file:///d:/dev/Giin/pipeline/cleansing/name.py), [`pipeline/core_schema.py`](file:///d:/dev/Giin/pipeline/core_schema.py), [`pipeline/core_etl.py`](file:///d:/dev/Giin/pipeline/core_etl.py), [`scripts/clean_entities_wave1_l2.py`](file:///d:/dev/Giin/scripts/clean_entities_wave1_l2.py), [`pipeline/cleansing/dictionaries/donor_name_aliases.json`](file:///d:/dev/Giin/pipeline/cleansing/dictionaries/donor_name_aliases.json), [`seijishikin_overrides/R7_verified.json`](file:///d:/dev/Giin/seijishikin_overrides/R7_verified.json), [`testing/dp/test_wave1_name_cleanup.py`](file:///d:/dev/Giin/testing/dp/test_wave1_name_cleanup.py), [`testing/dp/test_wave2_party_and_politician_links.py`](file:///d:/dev/Giin/testing/dp/test_wave2_party_and_politician_links.py), [`D:\dev\FundMesh\scripts\export_from_giin.py`](file:///D:/dev/FundMesh/scripts/export_from_giin.py), `Drops.md`
- **到達成果・定量数値**:
  1. **Wave 1（`CR-VR-01`・名寄せ・ノイズ横展開）**: 和文間空白除去（個人姓・名間含む）・二重反復/吃音縮約・接頭/接尾ノイズ除去・拡張同上継承＆ゴミノード遮断・政党本部重複統合を実装・実行（`detail_names_normalized=207,716`, `entities_normalized=79,555`, `entities_merged=22,565`, `ditto_inherited=236`, `garbage_detail_nulled=5,807`, `garbage_entities_deactivated=3,927`）。`一般財団法人国民政治協会` 重複ルート 8 件も統合済み。
  2. **Wave 2（`CR-VR-02`・政党色・議員紐付）**: `v_public_entities` へ `WHERE e.status = 'active'` を追加、政党名付き相手先団体への `org_party_links` 自動付与（`+4,448` 件・今回再構築 `+4,446` 件）、個人寄附者↔国会議員の安全条件付き統合（`421` 件：職業一致 `225`・都道府県一致 `196`）、および FundMesh `export_from_giin.py` 連携を実装。
  3. **Wave 3（`CR-VR-03`・重度誤読・個別確定値・ローカル再同期）**:
     - `donor_name_aliases.json` へ重度 OCR 誤読 8 件を追記し、`base.db` にて 8 エンティティ（`D000000010201`, `D000000010202`, `D000000028519`, `D000000014285`, `U000000006469`, `U000000006470`, `D000000014465`, `D000000014466`）を正準ルートへ統合、`D000000007373` を `広島県柔道整復師連盟` へリネーム。
     - 明細 3 行（`#25` `form_05` `id=45012`: `2 → 200,000`, `#34` `form_05` `id=39423`: `590,000 → 1,025,000`, `#36` `form_15` `id=415673`: `NULL → 277,750`）を修正し、`R7_verified.json`（計 `534` 件）へ 1 円完全一致オーバーライド 3 件（`uid=6209`, `3200`, `8063`）を追加（`#28` `uid=12128` 及び `#64` `P000000118040` は解消済）。
     - Stage 4 再構築完了（`151.03s`, `overrides_applied=695`, **`0円完全一致: 7,660 → 7,663件`**, `1億円以上: 0件`, `public.db entities=209,880`）。
     - FundMesh ローカル再エクスポート（`orgs=12,276`, `nodes=204,515`, `edges=275,574`, 静的 JSON `184` ファイル / `131.61 MB`, SQL バッチ `567`）・ローカル D1 リシード（`27s`, `entity_search=184,504`, `node_bundles=34,205`, `ocr_feedback=0` アーカイブ済維持）・`dist/` 再ビルド＆再起動（Port `8012`・`meta.json` / `overview_R7.json` HTTP `200` 疎通確認済）。
  4. **検証**: `test_wave1_name_cleanup.py` / `test_wave2_party_and_politician_links.py` `8/8 OK`、`public.db` 統合済み 8 ID 不在・確定値反映確認済み。

### 【Drop 93】`[DP]` Stage 4 再構築高速化 & `repair_split_address_occupation` 実行条件適正化（2026-12-19）
- **主な変更対象**: [`pipeline/core_schema.py`](file:///d:/dev/Giin/pipeline/core_schema.py), [`pipeline/core_etl.py`](file:///d:/dev/Giin/pipeline/core_etl.py), [`pipeline/exporters.py`](file:///d:/dev/Giin/pipeline/exporters.py), [`scripts/run_phase1_refresh.py`](file:///d:/dev/Giin/scripts/run_phase1_refresh.py), [`testing/dp/test_core_ssot.py`](file:///d:/dev/Giin/testing/dp/test_core_ssot.py), `Drops.md`
- **変更内容**:
  1. **`repair_split_address_occupation()` 実行条件の適正化**: `--repair-occupation` オプションを追加し、フル更新（Stage 1〜3 経由）時は自動実行、`--stage4-only` 時は既定スキップ（明示指定時のみ実行）へ変更（実測で `--stage4-only` 時の `281,055` 行スキャン・更新 `0` 件を回避）。
  2. **バルク投入時の副次インデックス後構築 & SQLite PRAGMA 最適化**: `pipeline/core_schema.py` に `CORE_INDEX_NAMES` / `CORE_INDEX_STATEMENTS`（10 本）および `PUBLIC_DB_TABLES_DDL` / `PUBLIC_DB_INDEXES_DDL` / `PUBLIC_INDEX_NAMES`（6 本）を分離定義。`build_core()` ではトランザクション内で `conn.execute()` により 10 本を `DROP INDEX IF EXISTS` → 全件投入後に一括再作成し（`executescript` 不使用）、`export_public_db()` では 12 テーブル全件投入後に 6 本を一括作成。あわせて `PRAGMA cache_size = -131072` / `PRAGMA temp_store = MEMORY` を適用。
  3. **`build_core()` ホットパスのキャッシュ化・事前計算**: `clean_name` / `build_political_org_reconcile_key` に `lru_cache(maxsize=65536)` を適用。`reconcile_political_org_clusters()` で `c_pref_nm` / `c_places` を事前計算して候補ループ内の再計算を排除。`_AbrCacheOnlyResolver` に `PRAGMA cache_size = -65536` を設定。
  4. **エクスポート 6 種の並列実行**: `build_core()` 完了後の `?mode=ro` 読取特性を活かし、`ThreadPoolExecutor(max_workers=6)` で `public_db` / `data_js` / `member_name_db` / `party_colors_js` / `summary_js` / `donors_js` を並列実行。各タスクおよびフェーズ別所要時間（`stage_timings_sec`）を `refresh_summary.json` へ記録。
  5. **監査クエリの `SELECT DISTINCT` 化**: `audit_ssot_and_public_db()` の非集約 `entity_id` 検証を `SELECT DISTINCT` へ変更（空文字・NULL・不正 ID の検出条件は同一）。
  6. **Stage 0 補助 DB チェック最適化**: `--stage4-only` 時は正本 `base.db` の `PRAGMA quick_check` を必須維持しつつ、`batch.db` / `abr_geocode_cache.db` の `quick_check` を既定スキップ（`--full-health-check` で強制実行可能）。
- **検証結果**:
  - `testing/dp/test_core_ssot.py` + `testing/dp/test_base_db.py`: **`32 tests OK`**（`skipped=1`: worktree に Git 管理外 CSV 不在のため）。
  - `testing/run_test_suite.py --scope giin`: Gate 1〜4 全合格。
  - 本番規模 `base.db`（`13,849` 報告書 / 約 `76.7` 万明細行）での `[CORE_ETL]` ループ単体実測: **`56.7s`**（既存 WIP 側の `wave1` 変更マージ後に同一条件での全体 Before/After 再計測を実施予定）。

### 【Drop 92】Priority 3A (Pattern I L2)＋Priority 1 (`支出 =100%` `その13` 1頁復旧)＋Priority 2 (`1,000万〜1億円未満` NPU再OCR・分母0退行防止)（2026-12-14）
- **主な変更対象**: [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py), [`scripts/recover_missing_form13.py`](file:///d:/dev/Giin/scripts/recover_missing_form13.py), [`scripts/reocr_100m_targets.py`](file:///d:/dev/Giin/scripts/reocr_100m_targets.py), [`seijishikin_overrides/R7_verified.json`](file:///d:/dev/Giin/seijishikin_overrides/R7_verified.json), [`testing/dp/test_summary_top10_fixes.py`](file:///d:/dev/Giin/testing/dp/test_summary_top10_fixes.py), [`testing/dp/test_recover_missing_form13.py`](file:///d:/dev/Giin/testing/dp/test_recover_missing_form13.py), `Drops.md`
- **到達成果・定量数値**: ・**Priority 3A（OCRゼロ L2 Pattern I）**: `repair_form02_summary_identities()` に **Pattern I**（5列繰越恒等式成立下の単一収入内訳桁膨張是正：`I1` 二重計上 / `I2` 明細・`form_07` 区分一致 / `I3` 先頭/末尾トリム）および 11 内訳列 `UPDATE form_02_summary` を追加し `40/813` 件修復<br>・**Priority 1（`支出 =100%` 1頁限定 NPU 復旧）**: `recover_missing_form13.py` を拡張（`ord=0/NULL AND pol=0/NULL` 空 `form_13` 対象化、Pass A/B 2段階プローブ、東京都 `layout_variant='prefecture'` 非退行 `SAVEPOINT` フォールバック）し `253/1,085` 件を復旧（`exp =100%`: `1,115 → 864 → 最終 826`）<br>・**Priority 2（`1,000万〜1億円未満` NPU再OCR＋分母0退行ガード）**: `reocr_100m_targets.py --min-diff 10000000 --max-diff 100000000 --device npu` で `357/711` 件改善（乖離低減計 `8,756,428,773` 円）。新規分母0退行 `8` 件の発覚を受け `_try_apply_form02_candidate()` の `no_new_zero` ガードを通常採用パスへ常時適用（回帰テスト追加）、`UID 9013` を再OCRで解消し残 `7` 件（`4202, 4248, 6062, 6637, 7774, 9618, 10404`）を原本PDF目視確定のうえ `R7_verified.json`（全 `142` 件）へ反映<br>・**結果（`13,899`件・Stage 4 後）**: **`0%` 完全一致 `7,095 (51.0%) → 7,294 (52.5%, +199)`**、`either_mismatch` **`6,804 → 6,605 (-199)`**（収入 `5,916 → 5,830`, 支出 `2,480 → 2,190`）、**`支出 =100%` `1,115 → 826 (-289, -25.9%)`**、**`1,000万〜1億円未満` `774 → 518 (-256, -33.1%)`**、`1億円以上` `0` 件維持、単側 `>=1,000万円` 分母0 `0` 件、最大残差 `99,998,900 → 97,288,280` 円（`>=5,000万円: 73件`, `>=3,000万円: 168件`）。`testing/run_test_suite.py` (`scope=all` Gate 1〜4) & `build_pages_dist.py` (`9` ファイル `10.34 MiB < 25 MiB`) 全合格

### 【Drop 91】分母0（`∞`）全件 L2 恒等式救済＋`その2` 1頁限定NPU再OCR＋高額分母0（1,000万円以上 `37`件）原本PDF目視確定（2026-12-14）
- **主な変更対象**: [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py), [`scripts/reocr_100m_targets.py`](file:///d:/dev/Giin/scripts/reocr_100m_targets.py), [`seijishikin_overrides/R7_verified.json`](file:///d:/dev/Giin/seijishikin_overrides/R7_verified.json), [`testing/dp/test_summary_top10_fixes.py`](file:///d:/dev/Giin/testing/dp/test_summary_top10_fixes.py), `Drops.md`
- **到達成果・定量数値**: ・**OCRゼロ L2 是正 (`base.db`)**: `repair_form02_summary_identities()` に **Pattern G**（`total_income - carry_over_prev == inc_bd` 等から `income_current_year=0/NULL` 復元）および **Pattern H**（`total_income - carry_over_next == exp_bd` / 確定 `form_13` から `total_expense=0/NULL` 復元）を追加し `16` 件を即時修復（`915 → 899` 件）<br>・**`その2` 1頁限定 NPU 再OCR (`reocr_100m_targets.py`)**: `--zero-denom-only --form02-only` により残存 `899` 件の `その2` 1頁のみ再OCR（`567` 件改善・乖離低減計 `757,820,686` 円・分母0 `915 → 553` 件）<br>・**高額分母0（`>=1,000万円` `37`件）目視確定**: 同一PDF重複 `1858/1859` 含む全 `37` 件を原本PDF目視確定し `R7_verified.json` へ反映（`36` 件が収支とも1円完全一致、`UID 4478` は原本手書き `504,170` vs `8,996,413` の不整合 `200,000` 円を注記付で原本通り記録）<br>・**結果（`13,899`件・Stage 4 後）**: **分母0（`max`）`915 → 516 件`（-43.6%）**（収入 `830 → 438`, 支出 `112 → 98`）、**高額分母0（`>=1,000万円`）`37 → 0 件`**、**`0%` 完全一致 `6,845 (49.2%) → 7,095 (51.0%, +250)`**、`1億円以上` 乖離 **`0` 件維持**、`testing/run_test_suite.py` (`scope=all` Gate 1〜4) & `build_pages_dist.py` (`9` ファイル `10.36 MiB < 25 MiB`) 全合格

### 【Drop 90】1億〜10億円未満 136件の階層別L2是正＋対象限定NPU再OCR＋原本PDF目視確定（2026-12-14）
- **主な変更対象**: [`pipeline/forms.py`](file:///d:/dev/Giin/pipeline/forms.py), [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py), [`pipeline/extractor.py`](file:///d:/dev/Giin/pipeline/extractor.py), [`scripts/reocr_100m_targets.py`](file:///d:/dev/Giin/scripts/reocr_100m_targets.py), [`seijishikin_overrides/R7_verified.json`](file:///d:/dev/Giin/seijishikin_overrides/R7_verified.json), [`seijishikin_overrides/SS20261127.json`](file:///d:/dev/Giin/seijishikin_overrides/SS20261127.json), [`testing/dp/test_summary_top10_fixes.py`](file:///d:/dev/Giin/testing/dp/test_summary_top10_fixes.py)
- **到達成果・定量数値**: ・**Tier-1/Phase 2A L2**: 空枠連結除去 / `/`抹消・英語誤認識抑止 / `Pattern E/F`・`form_13`半列重複除去 / `<100M`逆流ガード追加<br>・**対象限定再OCR**: OpenVINO NPU Dual-Pass 再OCR（`108`件中`85`件改善）＋広域 `form_13` スキャン（`4`件復旧）＋`extract_structured_form_page` 4px内部インク判定導入<br>・**原本PDF目視確定**: 残存`39`件＋8桁切詰`2`件を目視確定（`37`件1円完全一致、原本自体に計算差がある`4`件も確定値反映）<br>・**結果（`13,899`件）**: **`1億〜10億円未満` `136 → 0 件`（-100%）**・**`1億円以上` 完全ゼロ化**・完全一致 `6,804 → 6,845 件`・最大残差 `5.33億 → 99,998,900円`

### 【Drop 89】`[DP]` 大阪府空枠OCRノイズ・`その13` `小計` 欠落・党費先頭枠誤読の L2 横展開修正 (`feature/drop89-osaka-and-exp-bd-l2`)（2026-12-14）
- **主な変更対象**: [`pipeline/forms.py`](file:///d:/dev/Giin/pipeline/forms.py), [`testing/dp/test_summary_top10_fixes.py`](file:///d:/dev/Giin/testing/dp/test_summary_top10_fixes.py), `Drops.md`
- **到達成果・定量数値**: **再 OCR ゼロ（L2 `raw_text` 非退行再パース＋Stage 4 再構築）で大阪府空枠ノイズ・`その13` `exp_bd=0`・党費先頭誤読を横展開修復**:<br>1. **決定的パーサ横展開 (`pipeline/forms.py`)**: `join_split_amount_cells()` / `extract_row_amount_candidates()` で大阪府様式等の空枠 OCR ノイズ（`"100"`, `"111"`, `"196".."202"`）および末尾 `111` 除去を拡張し、全空枠ノイズ先頭接頭辞に限り `<3桁` サブ列停止例外を許可（`["100","100","16","5 5 8","20"] → 16,558` 等、`["100","0 0 0"] → 100,000` は保全）。`parse_son13_expense_summary_structured()` に `_is_son13_subtotal_row()`（`ノ\|計`・`ノ言`・`小 1`・`小(1)~(4)`・単独 `小`・`小小計` および 2 セル分割両候補）を、`reconcile_son13_with_summary2()` に `calc_ord/calc_pol` 部分回復（`UID 8859` 型）と `s2_total_expense` 欠損時の編集距離 1 復元（`UID 3279` 支出 `144,721,023` 円一致化）を追加。`parse_son2_summary_structured()` で `cands_by_col["dues_amount"]` 登録を補完し `dues_amount > income_current_year` 時の先頭誤読を接尾復元（`UID 7808`: `182,108,400 → 2,108,400`）。<br>2. **L2 再パース & Stage 4 再構築結果 (`political_funds_public.db` `13,899` 件)**: 非退行再パース（`612` 件＋対象 `635` UID 差分 `69` 件）と Stage 4 再構築（`138.45s`, `public_db=291.08 MB`, `income_lines=430,356`, `expense_lines=342,980`）により、**完全一致 `6,729 → 6,804` 件（`49.0%`, `+75`）**、`either_mismatch` **`7,170 → 7,095`（`-75`）**、`inc_mismatch` `6,263 → 6,226`（`-37`）、`exp_mismatch` **`2,728 → 2,600`（`-128`）**、`1億〜10億円未満` **`160 → 136`（`-24`, 大阪府 `51 → 45`）**、`1,000万〜1億円未満` `821 → 786`（`-35`）、`100万〜1,000万円未満` `1,440 → 1,403`（`-37`）、`10万〜100万円未満` `1,918 → 1,887`（`-31`）、`exp_bd==0 (te>0)` `1,206 → 1,171`（`-35`, 大阪府 `299 → 294`）へ改善。<br>3. **検証**: `testing/run_test_suite.py`（`scope=all`・Gate 1〜4・Python `5,988` ファイル・`26` モジュール `224` テスト、うち `test_summary_top10_fixes.py` `16/16`）および `build_pages_dist.py`（`9` ファイル `10.36 MiB`, 最大 `seijishikin_donors.js` `8.05 MiB < 25 MiB`）全合格。

### 【Drop 88】`[DP]` Step 4① `core_inter_org_reconciliation` 決定的 L2 修復・`CR-IR-04` 解消・Embedding 名寄せ Rank A 第1弾適用 (`121`件)・`共產党→共産党`＆前後記号ノイズ正規化（2026-12-14）
- **主な変更対象**: [`pipeline/forms.py`](file:///d:/dev/Giin/pipeline/forms.py), [`pipeline/cleansing/name.py`](file:///d:/dev/Giin/pipeline/cleansing/name.py), [`pipeline/org_matching.py`](file:///d:/dev/Giin/pipeline/org_matching.py), [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py), [`pipeline/core_etl.py`](file:///d:/dev/Giin/pipeline/core_etl.py), [`pipeline/entity_resolution/review_workflow.py`](file:///d:/dev/Giin/pipeline/entity_resolution/review_workflow.py), [`scripts/repair_inter_org_and_roundtrip_l2.py`](file:///d:/dev/Giin/scripts/repair_inter_org_and_roundtrip_l2.py) (新規), [`scripts/strip_entity_edge_symbols_l2.py`](file:///d:/dev/Giin/scripts/strip_entity_edge_symbols_l2.py) (新規), [`testing/dp/test_inter_org_and_roundtrip_fixes.py`](file:///d:/dev/Giin/testing/dp/test_inter_org_and_roundtrip_fixes.py) (新規), [`testing/dp/test_cleansing.py`](file:///d:/dev/Giin/testing/dp/test_cleansing.py), `Drops.md`
- **到達成果・定量数値**: **再 OCR ゼロで団体間突合の 5 大決定的バグ・`CR-IR-04` 単一 PDF 誤判定を一括修復し、Embedding ER Rank A 人手指定分の昇格と `共產党→共産党`・前後 OCR 記号ノイズ除去を実施**:<br>1. **パーサ・名寄せ・クレンジング・ETL ガード (`forms.py`, `name.py`, `org_matching.py`, `base_db.py`, `core_etl.py`)**: `_same_entity_hint()` の異支部/異県統合遮断（文字重複 `>=0.60` / 構造ガード）、西暦 `202X/MM/DD` 先頭 `20` 金額誤読防止、`0{4,5}` 膨張修復、小計リーク（`小言十`/`この頁*`/`合合計`）除外、同上記号（`〃`/`同上`）前行継承、`別紙明細書` `is_other=1` 隔離、`連合金→連合会`・`總支部→総支部`・`共產党→共産党`（`_OLD_KANJI_TRANS` `產→産`/`藏→蔵` 含）および `<党名>本部↔<党名>`（`_HQ_ORG_TO_PARTY`）正規化、`strip_ocr_edge_symbols()`（前後孤立記号・罫線由来の末尾 `ノ`/`一` を除去しつつ対括弧・英字略称 `G.K.` 等・`!`・`タカノ` を保護）と `resolve_report_page_forms()` の合冊第2表紙＆黒塗り補足その7排除を実装。<br>2. **L2 修復 (`repair_inter_org_and_roundtrip_l2.py`, `724.04s` ＋ `strip_entity_edge_symbols_l2.py`)**: `phase_a`（黒塗り `13`・重複その7 `5`・合冊第2表紙 `19`・記載例注記 `7`・誤分類その13復旧 `4`・誤分類その7移行 `33`頁 `184`行）、`phase_b` 過結合復元 **`14,154` 件**、`phase_c` 西暦20誤読復元 **`20,306` 件**、`phase_d` 小計再分類 `55` / 外れ値 `149` 処置、`phase_e` 同上継承 **`10,580` 件**、`共產党→共産党` 一括置換（`entities: 35`, `form_05: 63`, `form_15: 4`, `form_16: 27`・残存 `0`）、さらに前後記号除去（`entities: 5,387`, 明細 `cleaned_name: 6,739`, `core_organizations` 非吸収ガード付完全一致統合 **`1,195` 件** / `1,196` エンティティ再割当）を実施。<br>3. **`CR-IR-04` 完了 (`roundtrip_audit_R7.csv`)**: 単一PDF内同額往復を **`119 → 90` 件**へ削減し、全 `90` 件を決定分類（`statutory_in_kind_donation=60`, `distinct_date_reciprocal_tx=19`, `loan_repayment_or_refund=6`, `statutory_in_kind_same_date=5`, **`needs_manual_check=0`**｜`Track [DP-InterOrg-Reconciliation]` 全 `CR-IR-01..04` 完了・アーカイブ済）。<br>4. **Embedding ER 抽出＆人手承認昇格 (`review_workflow.py`)**: `run_embedding_er.py extract`（`ov_GPU.0` + `"query: "` prefix + NTA索引、`81,033` 体、`712.83s`）で `96,666` 件抽出（**Rank A `7,573`**, Rank B `37,973`, Rank C `51,120`）。`apply_approved_merges()` を A 列の明示ターゲットID/名称指定＆複数社連結ノイズ安全ガード対応へ拡張し、[`er_rank_a_review.csv`](file:///d:/dev/Giin/data/private/er_rank_a_review.csv) の人手更新分から **安全統合 `121` 件**を適用（複数社連結・不一致 6 対象 / 10 件ガード除外、`unresolved_targets=0`）。Stage 4 再構築（`138.61s`, `public_db=291.02 MB`, `entities=232,827`, `redirects=6,586`, `pol_org_reconcile.total_merged=5,246`, `chained_clusters=0`）後、`core_inter_org_reconciliation` は `29,559` ペア（**`matched: 1,823 → 2,096 (+273)`**, `amount_mismatch=3,865`, `sender_only=12,969`, `receiver_only=10,629`, `counterparty_report_missing=7,476`｜旧 TOP13 `日本共產党中央委員会→北海道委員会` 2.02億円の未報告擬似ペアは解消）。<br>5. **検証**: `test_cleansing.py` **`10/10`**、`test_inter_org_and_roundtrip_fixes.py` **`7/7`**、`testing/run_test_suite.py`（Gate 1〜4・Python `5,988` ファイル・全 `26` モジュール `223` テスト）および `build_pages_dist.py`（9 ファイル `10.36 MiB < 25 MiB`）全合格。
- **補足**: 【一部適用済（Rank A 残余確認待ち）】

### 【Drop 87】`[DP]`/`[FM]` Step 1（10億円超 11 件＋偽巨大ノード・明細外れ値最終クリーンアップ）・Step 2（`Giin`/`FundMesh` `origin/main` 統合・Stage 4・全検証ゲート通過）・Step 3（本番一括反映）（2026-12-14）
- **主な変更対象**: [`pipeline/forms.py`](file:///d:/dev/Giin/pipeline/forms.py), [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py), [`pipeline/org_matching.py`](file:///d:/dev/Giin/pipeline/org_matching.py), [`pipeline/core_etl.py`](file:///d:/dev/Giin/pipeline/core_etl.py), [`scripts/reparse_summary_from_raw.py`](file:///d:/dev/Giin/scripts/reparse_summary_from_raw.py), [`seijishikin_overrides/R7_verified.json`](file:///d:/dev/Giin/seijishikin_overrides/R7_verified.json), [`testing/dp/test_summary_top10_fixes.py`](file:///d:/dev/Giin/testing/dp/test_summary_top10_fixes.py), `Drops.md`
- **到達成果・定量数値**: **Step 1（L2 決定的パーサ・明細異常値サニタイズ＋原本 PDF 目視確定オーバーライド `61` 件）、Step 2（両リポジトリ `origin/main` 統合・全ゲート通過）、Step 3（`fundmesh.sibw.dev` & `giin.sibw.dev` 本番反映）を完了**:<br>1. **L2 決定的パーサ・サニタイズ拡張 (`forms.py`, `base_db.py`, `core_etl.py`)**: 党費 `金額` ルックバック補完、`(ア)` 欠落 `"附"` 認識、総括表 2 恒等式 `income_current_year` 回復、無区切 4〜7 桁カンマ（`42599,136` / `4954,379`）・4 桁中央重複（`37,6444,757`）対応、`reconcile_son13_with_summary2()` 偽巨大値合成防止、`202X/MM/DD` 先頭 `20` 分離、`sanitize_form02_impossible_amounts()` 全 14 支出細目列＋`donation_specified/mediated` 拡張、および `repair_and_sanitize_detail_outliers()`（日付枠連結分離・PARSEQ 3 桁重複縮小・2 重表記分離・空欄ノイズ除外）＋ `core_etl.py` ガードを実装。<br>2. **原本 PDF 目視確定オーバーライド (`R7_verified.json`, `61` 件)**: 自由民主党本部・公明党・立憲民主党・日本共産党中央委員会・日本維新の会・国民民主党・参政党（`3,085,436,733` 円訂正手書数値反映）・れいわ新選組・社会民主党・日本保守党・チームみらいの国政主要 11 党本部、残存 `>= 10億円` 11 件、および都道府県偽巨大ノードを 1 円一致検証済み確定値へ収束。<br>3. **定量成果 (`political_funds_public.db` 全 `13,899` 件)**: **10億円以上の乖離 `11 → 0` 件**（100億円以上 `1 → 0`, 10億〜100億円未満 `10 → 0`）、`exact_zero=6,729`（`48.4%`）・`either_mismatch=7,170`（`inc=6,263`, `exp=2,728`）・最大残差 **`139.1億円 → 5.33億円 (-96.2%)`**（`UID 3199`）、未検証 `>= 3億円` 偽巨大総括表 `0` 件、7 明細テーブル `>= 3億円` 破損行 `1,177 → 0` 件、`core_expense_sum` `1.04兆円 → 2,160億円` へ正常化（`core_income_sum=803億円`）。<br>4. **3-Way 統合＆全検証ゲート**: `Giin` (`feature/drop87-outlier-cleanup-and-sync`, Drop 80 統合済) で Stage 4（`reports=13,899`, `income_lines=430,175`, `expense_lines=343,516`）・`reconcile_inter_org_flows.py`（`29,415` ペア）・`testing/run_test_suite.py`（Gate 1〜4・Python `5,985` ファイル・25 テスト `215` 件）・`build_pages_dist.py`（9 ファイル `10.35 MiB < 25 MiB`）全合格。`FundMesh` (`feature/fm-drop81-87-breakdown-sync`, Drop 78 統合済・`party_colors.js` 参照 `0` 件) で `public`（`orgs=12,475`, `nodes=221,923`, `edges=285,092`, Compact D1 `78,213` writes）・`local` D1 シード（`605/605`）・Python `36/36`・Vitest `19/19`・`npm run build`・`verify_public_assets.py`（`140` ファイル・`131,824` 匿名確認）・Port `8012` 起動確認（HTTP `200`）を完了。<br>5. **Step 3 本番環境一括反映**: `Giin main`（`eba3cb6`）＆ `FundMesh main`（`690ba78`）Fast-Forward マージ・Push。`FundMesh` `npm run deploy`（Version ID `f7bd3519-5149-4749-8a02-8b5a75f6b981`, `147` 資産アップロード）後、`seed_d1.py --remote --reset` で **Compact D1 全 `216/216` バッチ（挿入 `78,213` 行・実測 D1 書込 `78,222 < 95,000` / 1 UTC日）** を完遂。本番 `https://fundmesh.sibw.dev/`（`/`, `/data/meta.json`, `/data/tiles_R7_index.json`, `/data/overview_R7.json`, `/api/meta`, `自由民主党本部`・`参政党`・`自由民主党兵庫県第三選挙区支部（関 芳弘）` の `breakdown` 11列・支出目的・個人匿名化、`/api/feedback` `403` 遮断）および `https://giin.sibw.dev/`（Pages `0d660a1b`, `seijishikin_summary.js` `1.66 MiB` SHA-256 一致・`seijishikin_donors.js` `8.04 MiB` LF正規化一致）の全本番疎通確認完了。

### 【Drop 86】`[DP]` 政治団体間 収支突合テーブル (`core_inter_org_reconciliation`)・自動トリアージ & 2行ヘッダ CSV 出力 (`CR-IR-01..03`)（2026-12-13）
- **主な変更対象**: [`pipeline/core_schema.py`](file:///d:/dev/Giin/pipeline/core_schema.py), [`pipeline/core_etl.py`](file:///d:/dev/Giin/pipeline/core_etl.py), [`scripts/reconcile_inter_org_flows.py`](file:///d:/dev/Giin/scripts/reconcile_inter_org_flows.py) (新規), [`testing/dp/test_inter_org_reconciliation.py`](file:///d:/dev/Giin/testing/dp/test_inter_org_reconciliation.py) (新規), `Drops.md`
- **到達成果・定量数値**: **送金側支出（`その15/16`）と受取側収入（`その5/7/11`）を `unique_entity_id` 単位で突合・多段階トリアージし、原本 PDF URL 付の 2 行ヘッダ検証用 CSV を構築**:<br>1. **`core_inter_org_reconciliation` & ETL 統合**: `core_schema.py` へテーブル・索引を新設し、`build_core()` 内の `build_inter_org_reconciliation()`（自己ループ除外・`entity_clusters` 経由名寄せ・`core_reports` `pdf_url`/`parse_status` 付与）で自動構築。`match_status`（`matched`, `amount_mismatch`, `sender_only`, `receiver_only`）および `triage_category`（`matched`, `below_50k_threshold` [5万円以下], `counterparty_report_missing`, `both_parsed_omission_or_ocr_suspect`, `both_parsed_amount_mismatch`）を決定的に付与。<br>2. **R7 全量実測結果 & 検証**: Stage 4 再構築にて **`29,430` 団体間ペア**を突合（`matched=1,800`、`amount_mismatch=2,587`、`sender_only=12,829`、`receiver_only=12,214`｜トリアージ：`below_50k_threshold=9,782`、`counterparty_report_missing=8,087`、`both_parsed_omission_or_ocr_suspect=7,174`、`both_parsed_amount_mismatch=2,587`）。`reconcile_inter_org_flows.py` で `AGENTS.md` §5 準拠 2 行ヘッダ UTF-8 BOM CSV（`inter_org_reconciliation_R7.csv`）を出力し、単体テスト `test_inter_org_reconciliation.py` + `test_core_ssot.py` **`6/6`** 合格（`1.341s`）。

### 【完了済 CR（Drop未採番）】CR-US-01: 自治体公開 PDF リンク切れ検知・差し替え URL 再同期基盤 & 埼玉県 9 件適用（2026-12-13）
- **主な変更対象**: [`scripts/sync_pdf_source_urls.py`](file:///d:/dev/Giin/scripts/sync_pdf_source_urls.py), [`testing/dp/test_sync_pdf_source_urls.py`](file:///d:/dev/Giin/testing/dp/test_sync_pdf_source_urls.py)
- **到達成果・定量数値**: `data/r7_pages.csv` の再クロール＋`HostRateLimiter` 準拠の `HEAD`/Range `GET` 検証により、旧 URL 破損（`404 Not Found`）かつ新 URL `200 OK (PDF)` の差し替えのみ単一トランザクションで `base.db` / `political_funds_public.db` / `2025_download_list.csv` / `seijishikin_summary.js` へ反映し、2行ヘッダ＋`NULL` 明示監査 CSV を出力する基盤を整備。`sync_pdf_source_urls.py --pref 埼玉県`（`343` 報告書照合）で **リンク切れ差し替え `9` 件**（例: `自由民主党埼玉県第七選挙区支部` `report_uid=1735` 旧 `07_003820.pdf` → 新 `jiyuuminsyutousaitamakendainanasenkyokushibu_r7.pdf` `200 OK`）を検知・更新し、同名別 URL が並存する `1` 件（`竜の会`, `report_uid=12146`, 旧 URL `200 OK`）を安全ガードで非破壊保護。
- **補足**: 旧 `2. 各Trackの詳細`（`Track: DP-Source-URL-And-Correction-Sync`）から完了済セクションとして移動。なお `report_uid=1735` の収入明細内 `自由民主党本部民主` 誤読の差分再 OCR / 補正は `CR-US-03` へ継続。

### 【Drop 85】`[DP]`/`[FM]` 改良版 Cycle 3（Step A `10億円超`・党本部修正＋Step B 比率膨張解消＋Step C `form_13` 欠損 `149` 件ピンポイント復旧）（2026-12-13）
- **主な変更対象**: [`pipeline/forms.py`](file:///d:/dev/Giin/pipeline/forms.py), [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py), [`scripts/recover_missing_form13.py`](file:///d:/dev/Giin/scripts/recover_missing_form13.py) (新規), [`testing/dp/test_summary_top10_fixes.py`](file:///d:/dev/Giin/testing/dp/test_summary_top10_fixes.py), [`testing/dp/test_recover_missing_form13.py`](file:///d:/dev/Giin/testing/dp/test_recover_missing_form13.py) (新規), `Drops.md`
- **到達成果・定量数値**: **「10億円以上＋倍率膨張（`>=10x`）」の L2 決定的横展開（再 OCR ゼロ）と、欠損 `その13` 限定のピンポイント復旧（`149` 件）により、`exact_zero=6,677` (`48.0%`)・`either_mismatch=7,222` へ到達**:<br>1. **Step A+B 決定的横展開 (`pipeline/forms.py`, `base_db.py`)**: 分割 `1+2` 桁結合時の `seen_yen_box=True` 誤停止バグ修正＆6桁 `千 円 4 5 0 6 8 5` 分割（`UID 9691` 自由民主党本部 `total_income: 42,380 → 42,380,450,685`、`donation_total: 3,053,620 → 3,053,620,225`）、`政治寸体`/`法人その他の寸体`/`支総額`/`小記` 等ラベル揺れ吸収、員数併記（`円 N 人`）切断、`376,376,00` 等 3 連 PARSEQ 重複解消、`1,00`/`10.00`/`10\|10`/`11.5`/`111` 空枠ノイズ除去、`---`/`)))` 除外を実装。`base_db.py` ではセル単位マッチング型 `_extract_split_amount_date_from_raw()` 拡張・比率外れ値（`> income_current_year`）`form_03..06` 再パース＆置換を追加。L2 再パースで **`305` 件更新**（`bd >= 10x ic`: `1,107 → 1,030`→公開DB `1,011`、`UID 6261`: `110.2億円 → 5,921円`、`UID 921`: `10.1億円 → 840,900円`、`UID 1802`: `14.4億円 → 9.01億円`）。<br>2. **Step C `form_13` 欠損ピンポイント復旧 (`recover_missing_form13.py`)**: `〔収入(N)〕` 分割PDF除外・`form_no IN (14,15)` 境界直前優先・テキストPDF全頁検査＋OpenVINO NPU ヘッダ限定プローブ＋非退行 `SAVEPOINT` & 50 件分割コミットを実装。テキスト層 `44` 件（`UID 9410` 一般財団法人国民政治協会 `28.28億円 → 差額 0円` 含む）＋ 支出 100 万円以上スキャン PDF `105/333` 件の計 **`149` 件**を復旧（`form_13`: `10,774 → 10,923`）。<br>3. **最終品質・検証**: Stage 4（`162.75s`）後 [`political_funds_public.db`](file:///d:/dev/Giin/data/political_funds_public.db)（`13,899` 件）は **`exact_zero=6,677`, `inc_mismatch=6,314`, `exp_mismatch=2,728`, `either_mismatch=7,222`, `ge_1B=11`, `bd_ge_10x_ic=1,011`**（`UID 9410` `diff=0`）。`py_compile`・DP 単体 **`87/87`**（`13.030s`）・`FundMesh` ローカル同期（`nodes=221,656, edges=284,859`, D1 `605/605`）・Vitest **`19/19`**・`test_export_from_giin.py` **`35/35`**・`npm run build`・`start.bat --restart --no-browser` 全合格。

### 【Drop 84】`[DP]`/`[FM]` 総括表最大乖離 TOP 10 解消 Cycle 2（大阪4列コード・PARSEQ 4連重複・連結明細・熊本様式年月分離・`form_03..06` 復旧）（2026-12-13）
- **主な変更対象**: [`pipeline/forms.py`](file:///d:/dev/Giin/pipeline/forms.py), [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py), [`scripts/reparse_summary_from_raw.py`](file:///d:/dev/Giin/scripts/reparse_summary_from_raw.py), [`testing/dp/test_summary_top10_fixes.py`](file:///d:/dev/Giin/testing/dp/test_summary_top10_fixes.py), `Drops.md`
- **到達成果・定量数値**: **再 OCR ゼロ（L2 `raw_text` 非退行再パース 2 パス＋Stage 4 再構築）で Cycle 2 最大乖離 `739.9 億円 → 139.1 億円 (-81.2%)` を達成し、Cycle 2 当初 TOP 10 全件を `98.6%〜100%` 縮小（3件が完全一致 `0` 円化）**:<br>1. **決定的パーサ横展開修正 (`pipeline/forms.py`)**: `osaka4` 4列コードレイアウト自動除去、PARSEQ 4群 3桁重複（`12,688,688,709 → 12,688,709` 等）の単一セル統合回復、`_split_jammed_or_noisy_two_numbers()`・数式/空枠ノイズ（`.00`, `,00`, `1+2-3`, `1,000`, `0000` 末尾枠）・二重取消線セパレータ除外、4ボックス末尾ノイズ候補 `trim_r4`（`4｜626｜269｜1191`）、`_SON13_KEY_MAP` `"合言"` 別名、`form_03/06` 日付列誤認スキップ＆`その13` `この頁` フッタ除外を追加。<br>2. **L2 明細復旧・様式年月分離・異常値遮断 (`pipeline/base_db.py`, `scripts/reparse_summary_from_raw.py`)**: `repair_income_detail_forms_from_raw()` を新設し `form_03..06` のヘッダ混入削除・`合計`/`小計` 再分類・NULL 金額復旧および `form_05` 分割枠金額+日付分離（熊本県等の `3｜0｜0｜0｜0｜0｜7｜6｜17 → 300,000` 等）を実装。`validate_income_breakdown_consistency()` による `>=10億円` 汚損カテゴリの明細計上書き、Pattern C 接頭桁除去、`sanitize_form02_impossible_amounts()` の `form_13.expense_grand_total` 拡張、`reparse_summary_from_raw.py` の `BEGIN IMMEDIATE` 化・`OperationalError` 再送出を実施。<br>3. **定量成果 & 検証**: Pass 1（`updated=1,219`, `either_mismatch: 7,470 → 7,203`）＋ Drop 83 後 Pass 2（`updated=261`, `either_mismatch: 7,394 → 7,312` in `base.db`）＋ Stage 4 再構築（`reports=13,899`, `entities=233,702`, `income_lines=429,661`, `expense_lines=344,423`）により、Cycle 2 当初 TOP 10（`2277`, `6706`, `7536`, `1606`, `3827`, `432`, `9532`, `8942`, `12434`, `5283`）は **`6706`/`7536`/`5283` が `0` 円、`2277`/`3827`/`432`/`12434` が数千〜216万円、`1606` `3,616万円`、`9532` `8,594万円`、`8942` `2.12億円`**へ縮小（Pass 2 対象 `1647`/`11812` も `0` 円、熊本 `8163`/`8184`/`8225` も 99.6%〜99.99% 縮小）。[`political_funds_public.db`](file:///d:/dev/Giin/data/political_funds_public.db) 全体は `inc_mismatch=6,340`、`exp_mismatch=2,869`、`either_mismatch=7,328`、次期最大残差 `13,912,975,280` 円。`py_compile`・DP 単体テスト **`83/83`**（`58.173s`）・FundMesh ローカル同期/D1 シード（`605/605`、`nodes=221,500`, `edges=284,688`）・Vitest **`19/19`**・`test_export_from_giin.py` **`35/35`**・`npm run build`・`start.bat --restart --no-browser` 全合格。

### 【Drop 83】`[DP]`/`[FM]` `base.db` 同一 `(report_uid, file_hash)` 重複 PDF 424 件クリーンアップ・再発防止ガード & 同額往復エッジ監査（2026-12-13）
- **主な変更対象**: [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py), [`scripts/deduplicate_base_pdf_files.py`](file:///d:/dev/Giin/scripts/deduplicate_base_pdf_files.py) (新規), [`testing/dp/test_pdf_dedup.py`](file:///d:/dev/Giin/testing/dp/test_pdf_dedup.py) (新規), `Drops.md`
- **到達成果・定量数値**: **同一 SHA-256 PDF の別パス二重登録による同額往復エッジ（`1,183` 件）を解消し、物理制約と同期再利用ガードを導入**:<br>1. **事象・原因調査**: `ヴォストーク合同会社`（法人番号 `8011003012486`）が `日本誠真会`（`report_uid=11741`）に対し同額（`51,041,843円` / 10件）の収入・支出往復になっていた事象を調査し、同一 `file_hash` の PDF が旧パス（`file_id=12041`, 旧 `form_07` 誤抽出）と新パス（`file_id=13947`, `form_15` 正抽出）で二重登録されていたことを特定。`base.db` 全体で **`424` 報告書**に同種重複（`form_07 × form_15`: `63` 報告書 / `840` 頁、`form_07 × form_14`: `38` 報告書 / `184` 頁）を検知。<br>2. **クリーンアップ & 再発防止ガード**: [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py) に `deduplicate_pdf_files()`（`(done_pages, file_id)` 最大を残し `ON DELETE CASCADE` で旧頁/旧22様式行を削除・URL 継承・50件分割コミット）、部分ユニーク索引 `idx_pdf_files_report_hash_unique`（`init_base_db_schema()` にも組込）、および `sync_batch_db_to_base_db()` の `(report_uid, file_hash)` 既存 `file_id` 再利用ガードを実装。<br>3. **適用・検証結果**: `test_pdf_dedup.py` + `test_base_db.py` **`24/24` 合格**（`0.666s`）。本番 `base.db` へ適用し `424` 件を削除（重複 `0` 件化・`11741` は `form_07=0` / `form_15=10`）、`run_phase1_refresh.py --production --stage4-only`（`210.98s`）で [`political_funds_public.db`](file:///d:/dev/Giin/data/political_funds_public.db)（`290.48 MB`, `income_lines=429,314`, `expense_lines=344,417`、`ヴォストーク合同会社` `income=0 / expense=10`）を再構築。`FundMesh` ローカル反映（`nodes=221,386 / edges=284,564`＝`-3,997` ノード / `-9,200` エッジ、D1 `603/603` バッチ）とブラウザ検証（`本年の収入: 51,041,843円`・`本年の支出: 0円`・エラー `0` 件）を完了。残余非重複往復 `112` 件（公開 DB `119` 件）は現物寄附 `53`・借入返済 `6`・様式誤判定疑い/実取引 `53` に分類（`CR-IR-04` へ記録）。

### 【Drop 82】`[DP]`/`[FM]` 総括表（本年収入/支出 vs 内訳計）最大乖離 TOP10 原因調査 & 決定的パーサ/検算横展開修正（2026-12-13）
- **主な変更対象**: [`pipeline/forms.py`](file:///d:/dev/Giin/pipeline/forms.py), [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py), [`scripts/reparse_summary_from_raw.py`](file:///d:/dev/Giin/scripts/reparse_summary_from_raw.py) (新規), [`testing/dp/test_summary_top10_fixes.py`](file:///d:/dev/Giin/testing/dp/test_summary_top10_fixes.py) (新規), `Drops.md`
- **到達成果・定量数値**: **再 OCR ゼロ（L2 `raw_text` 非退行再パース 2 周＋Stage 4 再構築）で R7 全 13,899 団体の 1,000億円超外れ値を 0 件化し、`either_mismatch` を `9,268 → 7,474 (-1,794)` へ削減**:<br>1. **決定的パーサ・検算横展開修正 (`pipeline/forms.py`)**: 同一セル内複数数値連結（ピリオド/スペース/ハイフン区切り・重複数値・`5 1 2 8 11210055` 等）防止と `_split_multi_number_cell_candidates()` 拡充、東京 `その2都` 2 列右分割マーカー（`支出額`, `(1)費`, `(2)水費`, `(4)所費`）追加、神奈川（`01..25`）＆千葉（`0\|[1-9]\|0`）ページ単位行コード列自動除去、党費 `員数` の `dues_amount` 誤割当防止＆単立 `金額` 補完、`その13` 合体 `小計` 行および `reconcile_son13_with_summary2()` による `> 支出総額` 不可能小計の自動回復、`5箱枠線1`/`100`/`196..199` 空枠ノイズ・`1,00` 末尾枠ノイズ除去を実装。<br>2. **L2 異常値流入防止 & サニタイズ強化 (`pipeline/base_db.py`)**: `validate_income_breakdown_consistency()` に `>=100B` や `income_current_year < 1B` 時の `>=1B` 汚損明細計コピー禁止ガードを追加し、`sanitize_form02_impossible_amounts()` を全内訳列・`core5`・`form_13_expense_summary`（`form_02_summary` 欠損報告含む）へ拡張。<br>3. **L2 非退行 `raw_text` 再パース (`scripts/reparse_summary_from_raw.py`)**: `SAVEPOINT` による厳格改善判定（`new_score < old_score` 等）＆ 50 件分割コミットで Pass 1（`3,838` 件更新）・Pass 2（`150` 件更新）・`f2` 欠損補完（`26` 件更新）を実施。当初 TOP 10（5,133億〜9,682億円乖離）を `0` 円 3 件（`6526`, `13597`, `8636`）・99.9%+ 縮小（最大 `3.22億円` へ低減）させ、公開 DB（`13,899` 件）全体で `inc_mismatch`: `8,525 → 6,706 (-1,819)`、`exp_mismatch`: `3,272 → 2,692 (-580)`、`either_mismatch`: `9,268 → 7,474 (-1,794)`、最大残差 `73,990,008,594` 円（`-92.4%`）・1,000億円超 `0` 件を達成。DP 単体テスト `72/72` 合格（`1.590s`）、FundMesh ローカル同期・D1 シード・ビルド・再起動・全テスト検証完了。

### 【Drop 81】政治団体ポップアップの収支カテゴリ内訳・主体別合算・支出目的表示（2026-12-13）
- **主な変更対象**: `pipeline/core_schema.py`, `pipeline/core_etl.py`, `testing/dp/test_core_ssot.py`, `FundMesh/scripts/export_from_giin.py`, `FundMesh/scripts/test_export_from_giin.py`, `FundMesh/worker/index.ts`, `FundMesh/src/types/graph.ts`, `FundMesh/src/lib/api.ts`, `FundMesh/src/App.tsx`, `FundMesh/src/components/DetailPopup.tsx`, `FundMesh/src/lib/__tests__/staticSnapshot.test.ts`, `Drops.md`
- **到達成果・定量数値（要約）**: **収支内訳 11 列の SSoT 連携・`（支出の目的）` 匿名化保護付与・ポップアップ表示順刷新を実装（Drop 87 Step 3 で本番反映完了）**:<br>1. **`[DP]` `core_reports` / 公開 DB スキーマ拡張（OCR/L1/L2 再実行ゼロ）**: [`pipeline/core_schema.py`](file:///d:/dev/Giin/pipeline/core_schema.py)・[`pipeline/core_etl.py`](file:///d:/dev/Giin/pipeline/core_etl.py) で `core_reports`・`v_public_reports`・`reports` へ収入 9 列（`dues_amount`, `donation_*`, `business_income_total`, `loan_income_total`, `grant_income_total`, `other_income_total`）＋支出 2 列（`ordinary_expense_total`, `political_expense_total`）と非破壊 `ALTER TABLE` マイグレーション `ensure_core_reports_columns()` を実装。Stage 4 再構築にて `reports=13,899`（`report_uid=586` 自由民主党兵庫県第三選挙区支部: 収入内訳計 `84,983,338` 円・支出内訳計 `52,046,371` 円）を [`political_funds_public.db`](file:///d:/dev/Giin/data/political_funds_public.db)（`314.09 MiB`）へ反映。<br>2. **`[FM]` バンドル第 6 要素化 & 支出目的の個人情報サニタイズ**: [`FundMesh/scripts/export_from_giin.py`](file:///d:/dev/FundMesh/scripts/export_from_giin.py) で `organization` ノードの `node_bundles.bundle_json` 第 6 要素へ 11 内訳数値を格納し、`expense_lines.purpose` をノイズ除外・個人宛て公開時個人名除去（`_clean_expense_purpose`）付きで `経常経費/事務所費（代表目的 ほかN件）` 形式へ付与（`local`: `nodes=225,393`, `edges=293,775`, `node_bundles=33,131`）。<br>3. **`[FM]` Worker・主体別合算・ポップアップ刷新**: [`FundMesh/worker/index.ts`](file:///d:/dev/FundMesh/worker/index.ts) で `breakdown` を展開し、[`FundMesh/src/lib/api.ts`](file:///d:/dev/FundMesh/src/lib/api.ts) に `aggregateCounterpartyFlows()`（主体別 1 行合算＋収入種別統合・支出 `ほかN件` 再計算）と 11 列対応 `checkOrganizationBalance()` を実装。[`FundMesh/src/components/DetailPopup.tsx`](file:///d:/dev/FundMesh/src/components/DetailPopup.tsx) で見出し（`収入（IN）: 本年の収入`／`支出（OUT）: 本年の支出`）、表示順（`収入内訳 → 主な収入元 → 支出内訳 → 主な支出先`）を更新し、旧 `その他収支（総括表との差額）` 枠を廃止。
- **背景・課題**: 詳細ポップアップで収入・支出の大項目内訳（党費・会費、寄附3区分、事業収入、借入金、交付金、その他の収入、経常経費、政治活動費）が確認できず、また同一の相手先に対する明細が費目・取引種別ごとに複数行に分かれ、支出先に対する「（支出の目的）」も表示されていなかった。
- **変更内容**:
  - **SSoT `core_reports` / `reports` 11 列追加 (`core_schema.py` / `core_etl.py`)**: 既存の `base.db`（`form_02_summary` / `v_base_report_summary` / `seijishikin_overrides`）から 11 列を取り込み、`ensure_core_reports_columns()` による非破壊 `ALTER TABLE` マイグレーションと `v_public_reports` / `PUBLIC_DB_DDL` 出力を実装（L0〜L2 再実行ゼロ）。
  - **Compact D1 バンドル拡張 & 支出目的サニタイズ (`export_from_giin.py`)**: `organization` ノードのみ `node_bundles.bundle_json` の第 6 要素へ 11 要素配列を追加し、空間タイルや `entity_search` の容量を増加させずに内訳を配信。`expense_lines.purpose` は金額最大行からノイズ記号（`!!` / `〃` 等）を除外して抽出し、公開モード（`anonymize_individuals=True`）の個人宛て支出では目的文字列内の個人名表記を自動除去するガードを実装。
  - **主体別 1 行合算 & UI 刷新 (`worker/index.ts` / `api.ts` / `DetailPopup.tsx`)**: 政治団体ノードのみ見出しを `収入（IN）: 本年の収入`／`支出（OUT）: 本年の支出` とし、`収入内訳`（8 項目＋`>0` 時のみ `政党匿名寄附`）→`主な収入元`（主体別合算・`寄附・政治資金パーティー対価` 等連結）→`支出内訳`（`経常経費`・`政治活動費`）→`主な支出先`（主体別合算・`経常経費/事務所費（支出の目的）` 等表示）の順へ刷新し、旧 `その他収支（総括表との差額）` 枠を廃止。
- **検証実績**:
  - `[DP]` `test_core_ssot.py` ＋ `test_abr_and_nta_api.py` **`10/10 OK`**（`16.319s`）、Stage 4 再構築完了（`report_uid=586`: 収入内訳計 `84,983,338` 円＝本年の収入、支出内訳計 `52,046,371` 円＝本年の支出）。
  - `[FM]` `test_export_from_giin.py` **`34/34 OK`**、Vitest **`19/19 OK`**、`tsc -b && vite build` **`OK`**。ローカル D1（`619` バッチ、`31.2s`）およびローカルサーバー（`http://localhost:8012/`）へ反映済み（Drop 87 Step 3 にて本番リモート D1 反映完了）。

### 【Drop 80】`[DP]`/`[GI]` 国会議員マスタ（`data.js` / `member_name_db.json`）の基本DB (`base.db`) SSoT 移管 & 片方向エクスポート化 (`Track [Repo-Three-Way-Split]`)（2026-12-13）
- **主な変更対象**: `pipeline/diet_members_db.py` (新規), `giin/member_name_db.py`, `pipeline/domain.py`, `pipeline/base_db.py`, `pipeline/core_schema.py`, `pipeline/core_etl.py`, `pipeline/exporters.py`, `scripts/run_phase1_refresh.py`, `scraper.py`, `testing/dp/test_core_ssot.py`, `testing/dp/test_abr_and_nta_api.py`, `docs/ssot_architecture_and_er.md`, `docs/base_db_table_definitions.md`, `AGENTS.md`・`Drops.md`
- **到達成果・定量数値**: **衆議院・参議院・Wikipedia/Wikidata 由来の国会議員属性と通称エイリアスを `base.db` に格納し、`data.js` / `member_name_db.json` を `base.db` からの片方向エクスポートへ統一**:<br>1. **`base.db` 国会議員原票層新設 (`pipeline/diet_members_db.py`)**: `base_diet_members`・`base_diet_member_aliases`・`base_diet_meta` を追加（`init_base_db_schema` / `init_core_schema` 自動初期化）。既存 `data.js`（`712` 名）および `member_name_db.json`（`24` 名分 `50` 件の通称エイリアス）を移行し、[`pipeline/exporters.py`](file:///d:/dev/Giin/pipeline/exporters.py) に `export_data_js()`・`export_member_name_db_json()`（`--data-js` / `--member-name-db`）を新設。往復エクスポート比較にて `712` 名全属性・`3,895` `lookup_index` キーの一致を確認。<br>2. **スクレイパー・ETL・Stage 4 の `base.db` 直接連携**: [`scraper.py`](file:///d:/dev/Giin/scraper.py) が全件・`-i`・`--wiki-enrich`・`--enrich-gender` の結果を `base.db` へ格納後に自動エクスポートするよう改修。[`pipeline/core_etl.py`](file:///d:/dev/Giin/pipeline/core_etl.py)（`build_core` 既定）および [`scripts/run_phase1_refresh.py`](file:///d:/dev/Giin/scripts/run_phase1_refresh.py) Stage 0/4 は `base.db` 内部テーブルを直接参照し、`[DP]` から `[GI]` ファイルへの逆依存を解消。

### 【Drop 79】大量 PDF OCR・DB 登録の 50 件分割コミット化（2026-12-13）
- **主な変更対象**: `pipeline/base_db.py`, `pipeline/db.py`, `run_batch.py`, `testing/dp/test_base_db.py`, `testing/dp/test_pipeline_batch.py`, `Drops.md`
- **到達成果・定量数値（要約）**: **`sync_batch_db_to_base_db()` の末尾一括コミットを廃止し、既定 `50` 件単位の分割コミット・途中クラッシュ時ロールバック保全へ改修**:<br>1. **`base.db` 同期分割コミット (`pipeline/base_db.py`)**: `sync_batch_db_to_base_db()` に `commit_batch_size: int = 50`（`>= 1` 検証付）を追加し、エンティティ複製直後・`base_reports`/`pdf_files` 登録ループ（50件ごと＋端数）・`grouped_files` 報告書同期ループ（50件ごと＋端数）で `t_conn.commit()` を実行して `stats["commits"]` を集計。例外時は `t_conn.rollback()` により未確定バッチのみ破棄し、既コミット済みバッチを保持。<br>2. **PDF スキャン登録 50 件統一 (`pipeline/db.py`)**: `register_pdf_files()` の固定 `chunk_size = 200` を引数 `chunk_size: int = 50`（`>= 1` 検証付）へ変更。<br>3. **CLI/バッチ連携 & 回帰テスト**: `run_batch()` に `commit_batch_size: int = 50` および `--commit-batch-size` CLI 引数を追加。分割コミット回数・途中クラッシュ時部分ロールバック・境界値検証テストを追加。
- **背景・課題**: [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py) の `sync_batch_db_to_base_db()` は全報告書の同期完了後に末尾で 1 回のみ `t_conn.commit()` を実行していたため、大量 PDF の処理中に中断・異常終了した場合に全件がロールバックされ長時間処理の進捗が失われる課題があった。また [`pipeline/db.py`](file:///d:/dev/Giin/pipeline/db.py) の `register_pdf_files()` は `chunk_size = 200` 固定であった。
- **変更内容**:
  - [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py): `sync_batch_db_to_base_db(..., commit_batch_size: int = 50)` を導入し、`commit_batch_size < 1` に対する `ValueError` ガード、`stats["commits"]` カウント、`_copy_entities_to_base()` 後・`pdf_rows` 登録ループ（`commit_batch_size` 件ごと）・`grouped_files` 報告書同期ループ（`commit_batch_size` 件ごと）の分割コミット、および例外時 `t_conn.rollback()` を実装。
  - [`pipeline/db.py`](file:///d:/dev/Giin/pipeline/db.py): `register_pdf_files(..., chunk_size: int = 50)` へ変更し、`200` 件固定を `50` 件単位の分割コミットへ統一。
  - [`run_batch.py`](file:///d:/dev/Giin/run_batch.py): `run_batch(..., commit_batch_size: int = 50)` および `--commit-batch-size` CLI オプションを追加し、`register_pdf_files()`・`sync_batch_db_to_base_db()` へ伝播。
  - [`testing/dp/test_base_db.py`](file:///d:/dev/Giin/testing/dp/test_base_db.py)・[`testing/dp/test_pipeline_batch.py`](file:///d:/dev/Giin/testing/dp/test_pipeline_batch.py): 分割コミット回数検証、4件目クラッシュ時の既コミット済み2件保持・未コミットバッチロールバック検証、`<= 0` バリデーション検証を追加。

### 【Drop 78】`[DP]`/`[FM]` 政党カラー (`party_colors`) の Data Platform SSoT 移管 & FundMesh 側の `Giin/party_colors.js` 依存廃止 (`Track [Repo-Three-Way-Split]`)（2026-12-13）
- **主な変更対象**: `pipeline/cleansing/dictionaries/party_colors.json` (新規), `pipeline/domain.py`, `pipeline/exporters.py`, `scripts/run_phase1_refresh.py`, `testing/dp/test_abr_and_nta_api.py`, `testing/dp/test_core_ssot.py`, `FundMesh/scripts/export_from_giin.py`, `FundMesh/scripts/bench_static_no_db.py`, `FundMesh/scripts/test_export_from_giin.py`, `FundMesh/AGENTS.md`, `docs/ssot_architecture_and_er.md`, `docs/base_db_table_definitions.md`, `Drops.md`
- **到達成果・定量数値**: **政党カラーパレットの管理責務を Data Platform (`[DP]`) に集約し、`FundMesh` から `Giin/party_colors.js` への参照を撤去**:<br>1. **`[DP]` 側 SSoT 化と `[GI]` 配信出力 (`refactor/dp-party-colors-ssot`)**: [`pipeline/cleansing/dictionaries/party_colors.json`](file:///d:/dev/Giin/pipeline/cleansing/dictionaries/party_colors.json)（`29` キー）を新設し、[`pipeline/domain.py`](file:///d:/dev/Giin/pipeline/domain.py) `load_party_colors()` の既定参照先を同 JSON へ変更。[`pipeline/exporters.py`](file:///d:/dev/Giin/pipeline/exporters.py) に `export_party_colors_js()`（および `--party-colors-js` CLI）を追加し、[`scripts/run_phase1_refresh.py`](file:///d:/dev/Giin/scripts/run_phase1_refresh.py) Stage 4 へ統合して `[GI]` 向け [`party_colors.js`](file:///d:/dev/Giin/party_colors.js) を自動生成する経路を構築。<br>2. **`[FM]` 側 1 ファイル参照化 (`refactor/fm-party-colors-from-public-db`, `d09411c`)**: [`FundMesh/scripts/export_from_giin.py`](file:///d:/dev/FundMesh/scripts/export_from_giin.py) から `DEFAULT_GIIN_PALETTE_JS`・`load_giin_party_colors()`・モジュール定数 `PARTY_COLORS`・`--palette` 引数・`resolve_giin_paths()` の `palette` 返却を撤去し、`resolve_public_db_path()`＋`load_party_colors_from_db(conn)` により公開 SQLite DB `parties` テーブル（`party_name` / `official_name` / `color_hex`、空/欠落時は Fail-Fast）から取得するよう統一。[`FundMesh/AGENTS.md`](file:///d:/dev/FundMesh/AGENTS.md) §2 の連携契約を `data/political_funds_public.db` **1 ファイル限定参照**へ改定。<br>3. **両リポジトリ品質検証**: `FundMesh` Python 単体 `31/31`（skipped `0`）・Vitest `15/15`・`npm run build` 合格および `scripts/*.py` 内 `party_colors.js` 参照 `0` 件を確認後、`origin/refactor/fm-party-colors-from-public-db` (`d09411c`) へプッシュ。
- **補足**: 完了済 CR 記録: `CR-RS-01` 更新（政党カラー SSoT 移管により `[DP]`→`[FM]` の参照契約を `data/political_funds_public.db` 1ファイル限定へ統合）。

### 【Drop 77】`[DP]`/`[GI]` Giin 直接 PDF 参照フロー廃止 & 基本DB (`base.db`) からの `seijishikin_summary.js` 生成一本化 (`Track [Repo-Three-Way-Split]`)（2026-12-13）
- **主な変更対象**: `pipeline/exporters.py`, `pipeline/domain.py`, `scripts/run_phase1_refresh.py`, `seijishikin_overrides/SS20261127.json`, `seijishikin_summary.js`, `index.html`・`app.js`, `testing/giin/test_member_name_db.py` (改編), `testing/giin/test_render_runtime.js`, `testing/dp/test_core_ssot.py`, `testing/run_test_suite.py`, `docs/ssot_architecture_and_er.md`, `docs/base_db_table_definitions.md`, `AGENTS.md`・`README.md`・`Drops.md`
- **到達成果・定量数値**: **Giin が収支報告書 PDF を直接取得・OCR する旧第1世代フローを廃止し、`base.db`（`v_public_*`）を単一正本とするエクスポートへ統一（`refactor/giin-summary-from-base-db`）**:<br>1. **`[DP]` `export_summary_js()` 実装と精度保全**: [`pipeline/exporters.py`](file:///d:/dev/Giin/pipeline/exporters.py) に `export_summary_js()` および単体 CLI を新設し、[`scripts/run_phase1_refresh.py`](file:///d:/dev/Giin/scripts/run_phase1_refresh.py) Stage 4 へ統合。対象範囲を総務省＋47都道府県（政党本部 `org_category='政党'` / `is_headquarters=1` は除外）、収載年度を `base.db` 正本（現在 `R7`＝`令和7年`）へ統一し、廃止前の `seijishikin_member_map.json` の検算確定値 **`72` 件**を `SS20261127.json`（計 `208` 件）・`core_reports` へ引き継ぎ後、[`seijishikin_summary.js`](file:///d:/dev/Giin/seijishikin_summary.js)（`1.669 MiB`・**`608` 議員 / `1,652` 団体**・非 HTTP `source_url` 混入 `0` 件・政党本部 `0` 件）を出力。<br>2. **`[GI]` 直接 PDF/OCR モジュール・中間データの削除**: `update_seijishikin_year.py`、`giin/soumu_crawler.py`、`giin/member_mapper.py`、`giin/finance_summary.py`、`data/giin/seijishikin_member_map.{json,csv}`、`docs/seijishikin-annual-update.md` の計 **`7` ファイル**を削除。[`giin/`](file:///d:/dev/Giin/giin) 配下の PDF/OCR 依存を `0` 化。<br>3. **UI 注記・テスト・設計図更新**: [`index.html`](file:///d:/dev/Giin/index.html)・[`app.js`](file:///d:/dev/Giin/app.js) の出典注記を総務省＋都道府県選管公表準拠へ更新。[`testing/giin/test_member_name_db.py`](file:///d:/dev/Giin/testing/giin/test_member_name_db.py)・[`test_render_runtime.js`](file:///d:/dev/Giin/testing/giin/test_render_runtime.js)・[`test_core_ssot.py`](file:///d:/dev/Giin/testing/dp/test_core_ssot.py) および [`docs/ssot_architecture_and_er.md`](file:///d:/dev/Giin/docs/ssot_architecture_and_er.md)（§1 構成図・§2 データフロー図）を更新し、Gate 1〜4 全合格を確認。

### 【Drop 76】`[DP]`/`[GI]` 3リポジトリ責務分離に向けたフォルダ整理・共通基盤リファクタリング・テスト再編・SSoT ER/データフロー設計更新 (`Track [Repo-Three-Way-Split]`)（2026-12-13）
- **主な変更対象**: `giin/` (新設), `pipeline/io_utils.py` (新設), `pipeline/domain.py` (新設), `pipeline/org_matching.py` (新設), `pipeline/ingest/` (新設), `pipeline/cleansing/dictionaries/`, `data/giin/`・`data/r7_pages.csv`, `testing/giin/`・`testing/dp/`, `testing/run_test_suite.py`, `docs/ssot_architecture_and_er.md` (新設), `docs/base_db_table_definitions.md`, `docs/seijishikin-annual-update.md`, `README.md`・`AGENTS.md`・`Drops.md`
- **到達成果・定量数値**: **将来の 3 リポジトリ分離（`PoliticalFundsData` / `Giin` / `FundMesh`）を見据え、インリポジトリの物理分離・重複排除・不要資材整理・設計図刷新を実施（`refactor/repo-three-way-split-prep`）**:<br>1. **パッケージ・データ物理分離 (`[GI]` vs `[DP]`)**: `[GI]` モジュール（`parsers`, `storage`, `wiki_client`, `soumu_crawler`, `member_mapper`, `finance_summary`, `member_name_db`）を [`giin/`](file:///d:/dev/Giin/giin) へ、辞書/マッピング出力を `data/giin/` へ移設。`build_r7_download_list.py` / `download_r7_reports.py` を `pipeline/ingest/`、`R7_Pages.csv` を `data/r7_pages.csv`、`donor_*.json` を `pipeline/cleansing/dictionaries/` へ整理（`scraper.py` / `update_seijishikin_year.py` / `run_batch.py` のルート CLI 契約・`FundMesh GIIN_DIR` 契約・Cloudflare Pages 公開構造は維持）。<br>2. **不要資材・旧世代ロジックの削除**: 第1世代 WinRT/`political_funds_private.db` 参照スクリプト 8 本、完了済一回限り移行・NPU PoC 4 本、旧 1 行ヘッダ `data/csv/*.csv` 18 本、旧設計書 1 本の計 **`31` 追跡ファイル**＋重複/旧世代テスト **`9` ファイル**の計 **`40` 追跡ファイル**を削除。加えて `data/private/` 内の不要となった `political_funds_private.db`（`485.56 MiB`）・`.corrupt.bak`（`101.45 MiB`）・旧 CSV/検証 DB 計 **`655.61 MiB`** を削除。`run_batch.py` / `scripts/run_phase1_refresh.py` / `pipeline/donor_normalizer.py` から旧 `private.db` 引数・未使用関数を削除。<br>3. **共通基盤モジュールの統合**: [`pipeline/io_utils.py`](file:///d:/dev/Giin/pipeline/io_utils.py)（UTC ISO 時刻・Windows リトライ付原子的置換・2行ヘッダ＋`NULL`明示 CSV 出力）、[`pipeline/domain.py`](file:///d:/dev/Giin/pipeline/domain.py)（ドメイン定数・PDF/日付/職業正規化）、[`pipeline/org_matching.py`](file:///d:/dev/Giin/pipeline/org_matching.py)（区分優先判定・総務省 `index_meta` 照合・裏付け付きファジー議員照合・キャッシュ補助解決）へ重複ロジックを統合。<br>4. **テスト再編・品質ゲート分離・設計ドキュメント更新**: テストを [`testing/giin/`](file:///d:/dev/Giin/testing/giin)（`7` ファイル）と [`testing/dp/`](file:///d:/dev/Giin/testing/dp)（`15` ファイル、`test_org_matching.py` 新設）へ再編し、[`testing/run_test_suite.py`](file:///d:/dev/Giin/testing/run_test_suite.py) へ `--scope {all,giin,dp}` を導入。[`docs/ssot_architecture_and_er.md`](file:///d:/dev/Giin/docs/ssot_architecture_and_er.md)（3リポジトリ連携データフロー・パイプラインフロー・Single-SSoT ER図 3面）を新設し、[`docs/base_db_table_definitions.md`](file:///d:/dev/Giin/docs/base_db_table_definitions.md) 等の設計書を更新。

### 【Drop 75】空間タイル静的配信＋1日完遂 Compact D1（Hybrid H1）& Local限定 H3 目視レビュー基盤（2026-12-13）
- **主な変更対象**: `FundMesh/migrations/0001_init.sql`, `FundMesh/migrations/0002_local_feedback.sql`, `FundMesh/worker/index.ts`, `FundMesh/scripts/export_from_giin.py`, `FundMesh/scripts/d1_ledger.py`, `FundMesh/scripts/seed_d1.py`, `FundMesh/scripts/verify_public_assets.py`, `FundMesh/scripts/export_ocr_feedback.py`, `FundMesh/scripts/bench_static_no_db.py`, `FundMesh/src/lib/tileManager.ts`, `FundMesh/src/App.tsx`, `FundMesh/src/components/DetailPopup.tsx`, `FundMesh/wrangler.jsonc`, `Drops.md`
- **到達成果・定量数値（要約）**: **Hybrid H1＋Local限定 H3 を実装し、Drop 87 Step 3 にて本番環境一括反映完了**:<br>1. **4方式ベンチマーク (`CR-FS-01`)**: R7 `209,421` 可視ノード/`282,189` 可視エッジに対し、Hybrid H1 は静的 `208` ファイル（`overview_R7.json` `10.36 MiB` raw / `1.96 MiB` gz、空間タイル `z=1` [`4×8`] + `z=2` [`8×24`] 計 `205` 枚・平均 `552.0 KiB` raw / `64.4 KiB` gz・最大 `11,385.6 KiB` raw `< 25 MiB`）、Compact D1 (`public`) は `entity_search=50,871`＋`node_bundles=35,386`＝計 **`86,258` writes（`< 95,000` = 1 UTC 日完遂）**・SQL 最大文 `75,085 bytes`・SQLite in-mem 検索 `2.88ms` / PK近傍 `0.081ms`。<br>2. **公開保護 & 誤デプロイ防止**: `verify_public_assets.py` が `public/data`（`208` ファイル・個人匿名化 `135,705` 件確認）を合格させ、`local` ビルド（`dist/data`）は exit `1` で物理遮断。<br>3. **Local限定 H3 & E2E/本番検証**: `ocr_feedback` API（`cf-ray`/非localhost `Host`/`Origin` は `403`）、`d1:seed:local`（`632` バッチ `35.7s`）再投入時の `ocr_feedback` 非破壊保持、2行ヘッダ UTF-8 BOM CSV 出力を確認。Python `30/30`・Vitest `11/11`・`vite build`・ブラウザ E2E 全合格、Drop 87 Step 3 で本番リモート D1 (`216/216` バッチ・`78,222` writes) へ切替完了。
- **背景・目的**: 1年度あたり約 20 万件規模の資金フロー（R7: `228,829` 全ノード / `209,421` 可視ノード / `301,597` 全エッジ / `282,189` 可視エッジ）に対し、従来の Progressive LOD 全量読込（初期約 `37.02 MiB`）と旧 D1 全件シード（約 `1,744,000` writes / 約 19 UTC 日消費）の両制約を解消しつつ、ローカル確認中の OCR・名寄せ異常を DB に蓄積して `[DP]` 修正へ還元できる運用基盤を構築する。
- **変更内容**:
  - **空間タイル静的エクスポート (`export_from_giin.py` / `verify_public_assets.py`)**: `overview_{fy}.json`（Tier 1: `19,313` ノード / `26,265` エッジ）、`tiles_{fy}_index.json`、自己完結型空間タイル `tiles/{fy}/{z}/{tx}_{ty}.json`（`z=1`: `4×8 / max_ratio=0.28`, `z=2`: `8×24 / max_ratio=0.075`、20 MiB 分割上限付）を出力する構成へ刷新し、`verify_public_assets.py`（`target != 'public'`・`anonymize_individuals != True`・`>= 25 MiB`・非匿名 `individual` 検出時 exit `1`）を `npm run deploy` へ組み込んだ。
  - **1日完遂 Compact D1 (`0001_init.sql` / `d1_ledger.py` / `seed_d1.py` / `worker/index.ts`)**: `WITHOUT ROWID`・副次インデックス 0 本テーブル `entity_search`（PK `(fiscal_year, neg_volume, node_id)`）・`node_bundles`（PK `(fiscal_year, node_id)`、`75 KB` 上限バンドル）へ刷新して書き込み倍率を `1.0 write/row` 化。`d1_ledger.py` も `(fiscal_year, neg_volume, node_id)` 変化時の旧行 `DELETE`＋`INSERT OR REPLACE` 最小差分に対応。
  - **ビューポート連動タイル管理 (`tileManager.ts` / `GraphStage.tsx` / `App.tsx` / `HeaderBar.tsx`)**: Sigma `setCustomBBox` で全体ワールド座標を固定し、参照カウント付き `GraphSourceManager`、`selectIntersectingTiles`（中心距離優先・`35,000` ノード予算上限・`marginRatio=0.05`）、並列上限 3 プール＋マイクロタスク解放でズームに応じた動的タイルロード／範囲外破棄を実装。旧 Tier 3 全読込ボタンを `#viewport-lod-badge` へ置換。
  - **Localhost 限定 H3 目視レビュー蓄積 (`0002_local_feedback.sql` / `DetailPopup.tsx` / `export_ocr_feedback.py` / `wrangler.jsonc`)**: `0001_init.sql` が削除しない独立テーブル `ocr_feedback` と `/api/feedback`（`cf-ray` 存在・非 localhost `Host`/`X-Forwarded-Host`/`Origin` は `403`、`wrangler.jsonc` にローカル開発用 `"dev": { "host": "localhost", "port": 8788 }` 設定）を実装。`export_ocr_feedback.py` にて JSON および `AGENTS.md` §6 準拠の 2 行ヘッダ UTF-8 BOM CSV（`NULL` 明示）を出力。
- **検証実績**:
  - **4 方式ベンチマーク (`npm run bench:arch`)**:
    - `[1] Single All-in-One JSON`: `118.49 MiB` raw / `10.08 MiB` gz（`25 MiB` 上限超過）
    - `[2] Legacy Full D1`: `~1,744,000` D1 writes（約 `19` UTC 日）、初期読込 `37.02 MiB` raw / `5.99 MiB` gz
    - `[3] Pure Static (256 adj)`: `adj_files=256`, `110.73 MiB` raw / `12.50 MiB` gz, `max_shard_raw=623.2 KiB`
    - `[4] Adopted Hybrid H1`: 静的 `208` ファイル、`overview_R7.json` `10.36 MiB` raw / `1.96 MiB` gz、タイル `205` 枚（平均 `552.0 KiB` raw / `64.4 KiB` gz、最大 `11,385.6 KiB` raw）、Compact D1 (`public`) `entity_search=50,871` ＋ `node_bundles=35,386` ＝ **`86,258` writes（`< 95,000` = 1 UTC 日以内）**、最大 SQL 文 `75,085 bytes`（`< 100,000`）、in-mem SQLite `seed=4.77s` / `search_20=2.88ms` / `pk_bundle=0.081ms`。
  - **単体・ビルド・公開ガード**: `test_export_from_giin.py` **`30/30 OK` (`1.513s`)**、Vitest **`11/11 OK`**、`tsc -b && vite build` **`OK` (`15.98s`)**。`verify_public_assets.py` は `public/data`（`208` ファイル、個人匿名化 `135,705` 件）を合格させ、`local` ビルド `dist/data` は exit `1` でブロック。
  - **ローカル API・非破壊再シード・Browser E2E**: `/api/feedback` は `127.0.0.1` / `localhost` で `200`、`cf-ray` / `Origin: https://fundmesh.sibw.dev` / `X-Forwarded-Host: fundmesh.sibw.dev` で `403`。`npm run d1:seed:local`（`632` バッチ / `35.7s`）再実行後も `ocr_feedback` テスト行が非破壊保持されることを確認し、CSV 出力（UTF-8 BOM ＋ 2 行ヘッダ）後に一時テストデータをクリーンアップ完了。`http://127.0.0.1:5178/` のブラウザ E2E にて、①初期俯瞰（`19,313ノード / 26,265エッジ`・`データ調整中`・コンソールエラー 0 件）、②Zoom Tier 2（`z=1` 4タイル取得・`19,984ノード / 30,669エッジ`）→ Tier 3（`z=2` 4タイル取得・`20,289ノード / 31,363エッジ`）→ リセット解放（`19,313ノード` 復帰）、③`とかしきなおみ後援会` 検索（`/api/search` 200）・近傍取得（`/api/node/D000000004552/neighbors` 200）、④`ocr_feedback` 投稿（`POST` 201）・リロード後永続表示（`GET` 200）を確認。

### 【Drop 74】`[FM]` FundMesh v1.0 公開基盤完了（`Track [FM-Public-Launch]` クローズ）& UI・レイアウト改善（2026-12-13）
- **主な変更対象**: `FundMesh/src/components/GraphStage.tsx`, `FundMesh/src/components/DetailPopup.tsx`, `FundMesh/scripts/export_from_giin.py`, `FundMesh/start.bat`, `Drops.md`
- **到達成果・定量数値**: [`https://fundmesh.sibw.dev/`](https://fundmesh.sibw.dev/) 本番公開（`CR-FM-06`）完了および `FundMesh main`（`031ffb7`）までの改善を統合し、`Track [FM-Public-Launch]`（`CR-FM-01..09, 11`）をクローズ。<br>- **非重なりレイアウト強化（`aa4bf06` / `031ffb7`）**: カラム帯域幅拡張＋グラフ座標系でのノード半径スケーリングにより重なり 0 件化。<br>- **詳細ポップアップ整合・操作性改善（`7397199` / `bdad525`）**: グラフ読込済エッジの DetailPopup マージ表示および同一送受ペア重複排除を実装。<br>- **起動スクリプト堅牢化（`faa2408`）**: `start.bat` の `is_http_alive` にて古いビルド・404 応答を検知し自動再起動する処理を追加。

### 【Drop 73】`[GI]` / `[FM]` 関連ツールリンクの `sibw.dev` ドメイン統一（2026-12-13）
- **主な変更対象**: `index.html`, `README.md`, `testing/run_test_suite.py`, `FundMesh/src/components/HeaderBar.tsx`, `Drops.md`
- **到達成果・定量数値**: 1. **Giin フッター姉妹ツール・README 更新**: [`index.html`](file:///D:/dev/Giin/index.html) の `#site-footer` 姉妹ツールリンクで `World Blocs` を `https://blocs.sibw.dev/` へ更新し、`FundMesh`（`https://fundmesh.sibw.dev/`）を追加（`PMHub` `https://pmhub.sibw.dev/` は維持）。[`README.md`](file:///D:/dev/Giin/README.md) 冒頭の公開URLを `https://giin.sibw.dev/` へ更新。<br>2. **FundMesh ヘッダ・テスト更新**: [`FundMesh/src/components/HeaderBar.tsx`](file:///D:/dev/FundMesh/src/components/HeaderBar.tsx) の `Giin` リンクを `https://giin.sibw.dev/` へ更新し、[`testing/run_test_suite.py`](file:///D:/dev/Giin/testing/run_test_suite.py) の Gate 1 検査を更新。`Giin` Gate 1〜4・`FundMesh` `npm test` / `npm run build` 全合格。

### 【Drop 72】`[DP]` NPU/iGPU Embedding 活用 名寄せ補助＆多段偽陽性フィルタ基盤 (`CR-ER-01..03`)（2026-12-13）
- **主な変更対象**: `pipeline/entity_resolution/`, `scripts/run_embedding_er.py`, `testing/test_embedding_er.py`, `Drops.md`
- **到達成果・定量数値**: **自動統合ゼロの候補提示＋多段構造ガード＆人手レビュー昇格基盤を実装（`Giin main` `f18f5e9` マージ済）**:<br>1. [`guards.py`](file:///D:/dev/Giin/pipeline/entity_resolution/guards.py) (`CR-ER-01`): 都道府県・自治体階級（`県` vs `市` 等）・職種（`医師` vs `歯科医師`）・議院（`参議院`/`衆議院`）・選挙区番号・法人格位置・後援会中核人物・異なる検証済法人番号（`corp_no_conflict`）の多段ガードとオフライン住所正規化/NTAローカル索引照合/A・B・Cランク付けを実装。<br>2. [`embedder.py`](file:///D:/dev/Giin/pipeline/entity_resolution/embedder.py) + [`candidate_finder.py`](file:///D:/dev/Giin/pipeline/entity_resolution/candidate_finder.py) (`CR-ER-02`): `multilingual-e5-small` ONNX（`OpenVINO GPU/NPU/CPU` → `ORT CPU`）による都道府県ブロッキング Top-K 候補抽出を実装（読取専用・自動マージ禁止）。<br>3. [`review_workflow.py`](file:///D:/dev/Giin/pipeline/entity_resolution/review_workflow.py) + [`run_embedding_er.py`](file:///D:/dev/Giin/scripts/run_embedding_er.py) (`CR-ER-03`): 2行ヘッダ UTF-8 BOM + `NULL` 明示レビュー CSV 出力と `decision=='approve'` 限定 `merge_entities_cluster()` 適用 CLI（`dry-run` 既定）を実装。<br>4. **検証**: [`testing/test_embedding_er.py`](file:///D:/dev/Giin/testing/test_embedding_er.py) **6/6 OK**、`base.db` 実データ 3,000 件スモーク（`ov_GPU.0`, `11.07s`）で閾値超過 1,554 件のうち 1,547 件を多段構造/`corp_no_conflict` ガードで除外し Rank A 候補 4 件（自動マージ 0 件）を抽出。

### 【Drop 71】単一 SSoT 化 Stage 4: D1 差分ハッシュ台帳（`--diff`）・新キー本番切替（`--reset`）＆ Workers デプロイ・09:30 JST 日次再開（2026-12-12）
- **主な変更対象**: `FundMesh/scripts/d1_ledger.py` (新規), `FundMesh/scripts/export_from_giin.py`, `FundMesh/scripts/seed_d1.py`, `FundMesh/scripts/test_export_from_giin.py`, `FundMesh/.gitignore`, `FundMesh/package.json`, `Drops.md`
- **到達成果・定量数値（要約）**: 1. **D1 差分投入基盤（`d1_ledger.py`, `--diff`）**: [`d1_ledger.py`](file:///d:/dev/FundMesh/scripts/d1_ledger.py) に `ledger_meta` / `ledger_years` / `ledger_nodes` / `ledger_edges` を新設。`export_from_giin.py --diff` で `unique_entity_redirects` を参照し消滅旧ノード・旧エッジの `DELETE` と変更分 `INSERT OR REPLACE` のみを生成（通常時は `ledger_target.sqlite` を同時保存）。`seed_d1.py --diff` は成功バッチごとに `batch_deltas.json` 単位で台帳更新し、全件完了時に `d1_ledger.sqlite` を自動確定。<br>2. **1 件修正ベンチマーク & テスト**: Python `28/28`（`D1DiffLedgerTest` 3件追加）・Vitest `7/7`・`npm run build` 全合格。本番グラフ（`228,829` ノード / `301,597` エッジ）実測にて、ゼロ差分 **`3.99s`（変更 `0` 件）**、1 件金額修正差分 **`3.45s`（`upsert_nodes=2`, `upsert_edges=1`, `upsert_metas=1`, `sql_batches=1`）** を達成。<br>3. **本番デプロイ & D1 新キー切替・日次 cron 再開**: [`https://fundmesh.sibw.dev/`](https://fundmesh.sibw.dev/) デプロイ完了（Version ID `d1e3b9e6-2913-4cd4-8f77-b58578511fa7`）。`2026-12-12 UTC` 残枠内（`--max-writes 4500`）でリモート `0001_init.sql` 再作成＋`3/1,116` バッチ（`3,015 rows_written`）投入し、`/data/meta.json`・`/api/meta`・`/api/node/D000000028460/neighbors?year=R7`・`/api/node/D000000023696/neighbors?year=R7` 全 HTTP 200（`report_uid` 有効）を確認。`09:30 JST` 日次 cron 再登録済（`FundMesh main` `9af1018`）。
- **背景・目的**: Stage 1〜3 で統一した `base.db` SSoT / `unique_entity_id` / `report_uid` を本番 Cloudflare D1 へ切り替えつつ、以後の更新時に 100 万件超の D1 全件再投入を回避し変更分・統合消滅分のみを最小書込で反映する差分投入基盤（`d1_ledger.sqlite` + `--diff`）を構築する。
- **変更内容**:
  - [`FundMesh/scripts/d1_ledger.py`](file:///d:/dev/FundMesh/scripts/d1_ledger.py) (新規): `ledger_meta`, `ledger_years`, `ledger_nodes`, `ledger_edges` テーブルの SHA-256[:16] 行ハッシュ台帳管理、`write_full_ledger_snapshot()`, `install_ledger_snapshot()`, `compute_diff(..., redirects=...)`, `apply_batch_delta()` を実装。
  - [`FundMesh/scripts/export_from_giin.py`](file:///d:/dev/FundMesh/scripts/export_from_giin.py): 通常出力時の `ledger_target.sqlite` 生成、`write_diff_sql_batches()`（`DELETE FROM graph_edges` → `DELETE FROM graph_nodes` → `INSERT OR REPLACE INTO graph_nodes` → `graph_edges` → `meta_years` 安全順および `batch_deltas.json` 出力）、`--diff` / `--ledger` CLI を実装。
  - [`FundMesh/scripts/seed_d1.py`](file:///d:/dev/FundMesh/scripts/seed_d1.py): `DEFAULT_MULT_NODES = 3.0`（`idx_nodes_report_uid` 反映）、`count_sql_statements()` の `DELETE FROM ...` 対応、`--diff` / `--ledger`（成功バッチごとの `apply_batch_delta`・差分 0 件時正常終了）、全件完了時の `ledger_target.sqlite` 自動確定を実装。
  - [`FundMesh/.gitignore`](file:///d:/dev/FundMesh/.gitignore) / [`package.json`](file:///d:/dev/FundMesh/package.json) / [`test_export_from_giin.py`](file:///d:/dev/FundMesh/scripts/test_export_from_giin.py): 差分ディレクトリ・台帳 SQLite を Git 除外し、`sync:giin:public:diff` / `d1:seed:remote:diff` を追加、`D1DiffLedgerTest` 3 件を追加。
- **検証 & 本番切替実績**:
  - **単体・ビルド・ベンチマーク**: Python `28/28`・Vitest `7/7`・`npm run build`（`2.08s`）全合格。本番規模（`228,829` ノード / `301,597` エッジ）ベンチマークでゼロ差分 **`3.99s`（変更 `0` 件）**、1 件金額変更（+1,000円）差分 **`3.45s`（`upsert_nodes=2`, `upsert_edges=1`, `upsert_metas=1`, `sql_batches=1`）** を実測。
  - **本番デプロイ & D1 新キー切替**: `npm run deploy` 完了（Version ID `d1e3b9e6-2913-4cd4-8f77-b58578511fa7`）。`2026-12-12 UTC` 既消費枠（`94,344`）を考慮し `--remote --reset --max-writes 4500` で `0001_init.sql` 適用＋`3/1,116` バッチ（`3,015 rows_written`, 残 `1,113` バッチ）を投入。[`https://fundmesh.sibw.dev/data/meta.json`](https://fundmesh.sibw.dev/data/meta.json)・`/api/meta`（`years=['R7']`）・`/api/node/D000000028460/neighbors?year=R7`・`/api/node/D000000023696/neighbors?year=R7`（`report_uid=9691`）全 HTTP 200 を確認。`09:30 JST` 日次 cron を再開済（`FundMesh main` `9af1018`）。

### 【Drop 70】単一 SSoT 化 Stage 3: FundMesh 新キー（`unique_entity_id`・`report_uid`・`#other_in`/`#other_out`）・R7-only エクスポート対応（2026-12-12）
- **主な変更対象**: `FundMesh/scripts/keys.py` (新規), `FundMesh/scripts/export_from_giin.py`, `FundMesh/scripts/test_export_from_giin.py`, `FundMesh/migrations/0001_init.sql`, `FundMesh/worker/index.ts`, `FundMesh/src/types/graph.ts`, `FundMesh/src/App.tsx`, `FundMesh/src/lib/__tests__/staticSnapshot.test.ts`, `FundMesh/src/data/meta_summary.json`, `Drops.md`
- **到達成果・定量数値（要約）**: 1. **自己完結型統一キーモジュール & D1 スキーマ追従**: [`scripts/keys.py`](file:///d:/dev/FundMesh/scripts/keys.py) を新設（`make_node_id` / `make_edge_id` / `is_valid_node_id`、`Giin/pipeline/keys.py` 契約一致検証済）。[`0001_init.sql`](file:///d:/dev/FundMesh/migrations/0001_init.sql) の `graph_nodes` / `graph_edges` へ `report_uid` 列および `idx_nodes_report_uid` を追加し、[`worker/index.ts`](file:///d:/dev/FundMesh/worker/index.ts)・[`src/App.tsx`](file:///d:/dev/FundMesh/src/App.tsx) のその他収支フィルタを `other_inc:`/`other_exp:` から `#other_in`/`#other_out` へ完全移行。<br>2. **SSoT 公開 DB 直読エクスポータ (`export_from_giin.py`)**: 入力を `income_lines` / `expense_lines` / `org_politician_links` / `org_party_links` / `unique_entity_redirects` へ全面移行し、全 `node_id` を `unique_entity_id` 化（`edge_id` は `R7:{src}>{tgt}:{edge_type}:{sha1(cat)[:8]}`、`--years` 既定値 `R7`）。<br>3. **本番 R7-only 静的 JSON & SQL バッチ生成・品質検証**: `orgs=12,744`、`nodes=228,829`、`edges=301,597`、`inc=57,050,513,767,946円`、`exp=8,415,302,974,345円`、SQL バッチ **`1,116`** ファイル（`years: ["R7"]`）、静的 JSON **`9`** ファイル（合計 **`61.51 MiB`**、最大 `search_R7_all_p1.json` **`20.00 MiB < 25 MiB`**）、不正ノード/エッジ `0` 件、個人（`133,759` 名）実名漏洩 `0` 件を確認。Python `25/25`・Vitest `7/7`・`npm run build` 全合格、`FundMesh main`（`d7ba345`）マージ完了。
- **背景・目的**: Stage 2（Drop 69）で刷新された単一 SSoT 公開 DB（[`political_funds_public.db`](file:///d:/dev/Giin/data/political_funds_public.db): R7-only、`report_uid`・`unique_entity_id` 系）へ `FundMesh` の D1 スキーマ・Worker API・フロントエンド型定義・[`export_from_giin.py`](file:///d:/dev/FundMesh/scripts/export_from_giin.py) を全面追従させる（リモート D1 投入・本番デプロイは Stage 4 で実施）。
- **変更内容**:
  - [`FundMesh/scripts/keys.py`](file:///d:/dev/FundMesh/scripts/keys.py) (新規): リポジトリ間独立性を保ちつつ [`pipeline/keys.py`](file:///d:/dev/Giin/pipeline/keys.py) / [`pipeline/entity_id/validator.py`](file:///d:/dev/Giin/pipeline/entity_id/validator.py) と同一仕様の `is_valid_entity_id`, `make_node_id`, `make_edge_id`, `fiscal_year_label` 等を定義（契約テストで完全一致を確認）。
  - [`FundMesh/migrations/0001_init.sql`](file:///d:/dev/FundMesh/migrations/0001_init.sql) / [`worker/index.ts`](file:///d:/dev/FundMesh/worker/index.ts) / [`src/types/graph.ts`](file:///d:/dev/FundMesh/src/types/graph.ts) / [`src/App.tsx`](file:///d:/dev/FundMesh/src/App.tsx): `graph_nodes` / `graph_edges` へ `report_uid` 列と `idx_nodes_report_uid` を追加し、旧接頭辞（`other_inc:` / `other_exp:`）依存をサフィックス判定（`#other_in` / `#other_out`）と `node_type` 判定へ全面置換。
  - [`FundMesh/scripts/export_from_giin.py`](file:///d:/dev/FundMesh/scripts/export_from_giin.py): `income_lines` / `expense_lines` / `org_politician_links` / `org_party_links` / `unique_entity_redirects` 直読へ刷新。政党専用 `D` ID・政治団体・議員・法人・個人（匿名化対象も含め `P` ID 維持・ラベルのみ匿名化）を統一 13 桁 `unique_entity_id` で出力し、合成ノードを `{org_uid}#other_in` / `{org_uid}#other_out`、エッジ ID を `make_edge_id()` へ統一。Wave 0 書き込み予算式を新インデックス数に合わせて `3*nodes + 4*edges` へ更新。
  - [`FundMesh/scripts/test_export_from_giin.py`](file:///d:/dev/FundMesh/scripts/test_export_from_giin.py) / [`src/lib/__tests__/staticSnapshot.test.ts`](file:///d:/dev/FundMesh/src/lib/__tests__/staticSnapshot.test.ts): SSoT 公開 DB 模擬データおよび新キー仕様テスト、`KeyContractTest`（`Giin/pipeline/keys.py` との契約一致検証）を追加・刷新。
- **検証 & 本番 R7 エクスポート実績**:
  - **単体・ビルド検証**: Python 単体テスト **`25/25`**、Vitest **`7/7`**、`npm run build`（`tsc -b && vite build` `1.97s`）全合格。
  - **本番公開 DB エクスポート実測**: `orgs=12,744`, `nodes=228,829`, `edges=301,597`, `inc=57,050,513,767,946円`, `exp=8,415,302,974,345円`、SQL バッチ **`1,116`** ファイル（`years: ["R7"]`）、静的 JSON **`9`** ファイル / **`61.51 MiB`**（最大 `search_R7_all_p1.json` **`20.00 MiB < 25 MiB`**）、全ノード・エッジ ID 形式検証エラー `0` 件、公開 JSON・SQL バッチ双方で個人（`133,759` 名）の実名漏洩 `0` 件を確認。`FundMesh main`（`d7ba345`）マージ＆リモート push 完了。

### 【Drop 69】単一 SSoT 化 Stage 2: `base.db` `core_*` 統合・1-hop `entity_clusters`・公開 DB/donors.js R7-only 刷新（2026-12-12）
- **主な変更対象**: `pipeline/entity_id/registry.py`, `pipeline/core_schema.py` (新規), `pipeline/core_etl.py` (新規), `pipeline/exporters.py` (新規), `scripts/run_phase1_refresh.py`, `testing/test_core_ssot.py` (新規), `testing/test_political_funds_db.py`, `testing/run_test_suite.py`, `seijishikin_donors.js`, `Drops.md`
- **到達成果・定量数値（要約）**: 1. **`base.db` 単一 SSoT (`core_*` 10 テーブル + `v_public_*` 12 ビュー) & 1-hop `entity_clusters`**: `pipeline/core_schema.py` / `pipeline/core_etl.py` により R7 専用 `core_*` を単一トランザクションで構築（`build_core` `424.61s` / Stage 4 全体 **`469.43s`**、旧 ETL 約 `4,356s` 比 **約 9.3 倍高速化**、`base.db` **`892.15 MiB`**）。`entity_clusters`（`236,541` `entity_id` → **`236,516`** ユニーク `unique_entity_id`, `unique_entity_redirects` `25` 件）および `registry.py` 同姓同名議員（例: 鬼木誠 `103`/`526`）非衝突ガードを実装。<br>2. **相手先 `entity_id` 空 0 件化 & R7-only エクスポート**: 非集約明細の空 ID を完全に解消（収入 `24,873 → 0`、支出非集約 `51,964 → 0`、相手先不明 `3,011` 件は収入 `is_other_aggregate=1` 化）。[`data/political_funds_public.db`](file:///d:/dev/Giin/data/political_funds_public.db) は **`421.86 MiB → 314.36 MiB`**（`reports`: `13,899`, `income_lines`: `456,330` [`53,040,296,541,926円`], `expense_lines`: `392,211` [`47,960,000,817,949円`], `entities`: `236,516`、`R6=0`、生詳細住所/旧キー列完全除外）、[`seijishikin_donors.js`](file:///d:/dev/Giin/seijishikin_donors.js) は **`8.81 MiB`**（`available_years: ["令和7年"]`, `42,084` 寄附者 / `45,040` 件）。<br>3. **政党本部リンク (`is_headquarters=1`) 診断 & レガシー棚卸し & 全テスト合格**: `日本共産党中央委員会` 含む `12` 件の `is_headquarters=1` リンク構築を確認（なお一部政党本部の `form_02` 総括表では 10 桁以上の金額 OCR 桁欠落を検知）。`political_funds_private.db` 参照レガシー 8 スクリプトを棚卸しし、`testing/run_test_suite.py`（Gate 1〜4・全 `5,980` `.py` 構文・25 単体テストスイート）全合格。
- **背景・目的**: Stage 1（Drop 68）で整備した統一キー基盤・`'party'` 型・`R7` コード統一を土台に、[`base.db`](file:///d:/dev/Giin/data/private/phase1_r7_refresh/base.db) 単体へ分析・公開用 SSoT 層（`core_*` 10 テーブル・`v_public_*` 12 ビュー）を内包し、名寄せ統合時に明細行の `entity_id` を書き換えずに済む 1-hop 参照（`entity_clusters`: 内部不変 `entity_id` → 公開/集計キー `unique_entity_id` ＋ `unique_entity_redirects`）および相手先 `entity_id` 空 0 件化（R7-only 刷新、`political_funds_private.db` 廃止準備）を実現する。
- **変更内容**:
  - [`pipeline/entity_id/registry.py`](file:///d:/dev/Giin/pipeline/entity_id/registry.py): `init_cluster_schema`, `resolve_unique_entity_id`, `sync_clusters_from_entities`, `merge_entities_cluster`（初出 `unique_entity_id` 維持・1-hop 付け替え・`unique_entity_redirects` 記録）を実装し、`register_or_get_entity` を連携。さらに `politician` 検索で `diet_member_id` 指定時は同姓同名別議員（例: 鬼木誠 `103` 衆・`526` 参）を混同しないよう修正。
  - [`pipeline/core_schema.py`](file:///d:/dev/Giin/pipeline/core_schema.py) (新規): `STD_7_ORG_CATEGORIES`、`core_*` DDL（10 テーブル・インデックス）、`v_public_*`（12 ビュー：全 ID を `entity_clusters` 経由で `unique_entity_id` 解決し、個人詳細住所・内部 `entity_id` を物理除外）、`PUBLIC_DB_DDL` を定義。
  - [`pipeline/core_etl.py`](file:///d:/dev/Giin/pipeline/core_etl.py) (新規): `_AbrCacheOnlyResolver`（`abr_geocode_cache.db` のみを用いるオフライン住所補完・ルールベース推測禁止）、`_EntityIndex`、`build_core()` を実装（単一トランザクション・一括 `executemany`・相手先 `entity_id` 空 0 件化・相手先不明行の `is_other_aggregate=1` 化・`is_headquarters=1` リンク構築）。
  - [`pipeline/exporters.py`](file:///d:/dev/Giin/pipeline/exporters.py) (新規): `export_public_db()`, `export_donors_js()`, `audit_ssot_and_public_db()` を実装（`.tmp`＋`os.replace` アトミック保存、個人詳細住所・生 `entity_id`・R6 残存 0 件・非集約空 ID 0 件・`entity_id` 再採番なし監査）。
  - [`scripts/run_phase1_refresh.py`](file:///d:/dev/Giin/scripts/run_phase1_refresh.py): `--stage4-only` を単一 SSoT パイプライン（`build_core` → `export_public_db` → `export_donors_js` → `audit_ssot_and_public_db`）へ切替え、事前バックアップ（`backup_pre_ssot/political_funds_private.db`, `political_funds_public.db`）退避と Stage 0 ABR/NTA スキップを実装。
  - [`testing/test_core_ssot.py`](file:///d:/dev/Giin/testing/test_core_ssot.py) (新規) / [`testing/test_political_funds_db.py`](file:///d:/dev/Giin/testing/test_political_funds_db.py) / [`testing/run_test_suite.py`](file:///d:/dev/Giin/testing/run_test_suite.py): クラスタ統合不変性・E2E `build_core` / エクスポート / 監査テスト・同姓同名議員テストを追加し、ライブ公開 DB 整合検証を新 SSoT スキーマ（旧スキーマ互換維持）へ対応。
- **実行実績 & 旧 vs 新 R7 比較**:
  - **処理時間**: `build_core` **`424.61s`** / Stage 4 全体 **`469.43s`**（旧 `master_etl.py` Stage 4 実測約 `4,356s` 比 **約 9.3 倍高速化**）。
  - **サイズ**: `base.db` **`892.15 MiB`**（1.5 GB 閾値以内）、[`data/political_funds_public.db`](file:///d:/dev/Giin/data/political_funds_public.db) **`421.86 MiB → 314.36 MiB`**（R6 破棄＋新キー化）、[`seijishikin_donors.js`](file:///d:/dev/Giin/seijishikin_donors.js) **`8.81 MiB`**（`< 25 MiB`, `available_years: ["令和7年"]`, `42,084` 寄附者 / `45,040` 件）。
  - **R7 件数・総額・空 ID 解消**: `reports` `13,899` 件（不変）、`income_lines` **`456,330` 件 / `53,040,296,541,926円`**（うち非集約 `453,319` 件の空 ID `24,873 → 0` 件、相手先不明 `3,011` 件は `is_other_aggregate=1` として保持）、`expense_lines` **`392,211` 件 / `47,960,000,817,949円`**（非集約空 ID `51,964 → 0` 件、`is_other_aggregate=1` `55,456 → 105,716` 件）。`entities` `236,541` 件 → `entity_clusters` **`236,516`** ユニーク `unique_entity_id`（`redirects=25`）。
  - **政党本部リンク (`is_headquarters=1`) 診断**: `日本共産党中央委員会` → `共産`（`D000000028467`）を含む `12` 件を接続確認。一部本部（`立憲民主党`・`自由民主党本部` 等）の `form_02` 収入・`公明党` 支出等で 10 桁以上の総括表 OCR 桁欠落を確認（Stage 2 時点では根拠なき手動上書きを行わず事実診断に留める）。
  - **レガシー `political_funds_private.db` 参照スクリプト棚卸し**: [`political_funds_db.py`](file:///d:/dev/Giin/political_funds_db.py)、[`pipeline/master_etl.py`](file:///d:/dev/Giin/pipeline/master_etl.py)、[`classify_org_categories.py`](file:///d:/dev/Giin/classify_org_categories.py)、[`extract_expense_grants.py`](file:///d:/dev/Giin/extract_expense_grants.py)、[`extract_expenses.py`](file:///d:/dev/Giin/extract_expenses.py)、[`extract_prefecture_r7.py`](file:///d:/dev/Giin/extract_prefecture_r7.py)、[`extract_seijishikin_donors.py`](file:///d:/dev/Giin/extract_seijishikin_donors.py)、[`scripts/poc_npu_embedding_bench.py`](file:///d:/dev/Giin/scripts/poc_npu_embedding_bench.py)（Gate 2 既存テスト互換のため現状維持）。
- **テスト結果**: [`testing/test_core_ssot.py`](file:///d:/dev/Giin/testing/test_core_ssot.py)（`2/2`）、[`testing/test_political_funds_db.py`](file:///d:/dev/Giin/testing/test_political_funds_db.py)（`8/8`）、および [`testing/run_test_suite.py`](file:///d:/dev/Giin/testing/run_test_suite.py)（Gate 1〜4・全 `5,980` Python ファイル構文・25 単体テストスイート・Node.js 3 本）全合格。

### 【Drop 68】単一 SSoT 化 Stage 1: 統一キー基盤（`pipeline/keys.py`）・政党エンティティ型・base.db 年度コード移行（2026-12-12）
- **主な変更対象**: `pipeline/keys.py` (新規), `pipeline/entity_id/registry.py`, `pipeline/entity_id/validator.py`, `pipeline/base_db.py`, `scripts/migrate_base_ssot_stage1.py` (新規), `testing/test_keys.py` (新規), `testing/test_entity_registry_party.py` (新規), `testing/test_base_db.py`, `testing/run_test_suite.py`, `Drops.md`
- **到達成果・定量数値（要約）**: 1. **統一キー仕様モジュール (`pipeline/keys.py`)**: `fiscal_year_code()` / `fiscal_year_label()` / `make_line_uid()` / `make_node_id()` / `make_edge_id()` と検証ロジック（`R\d+`, 13 桁 `entity_id`, SHA-1 先頭 8 桁決定ハッシュ）を集約。<br>2. **政党エンティティ型 `'party'` 対応 (`registry.py`)**: `entities.entity_type` CHECK 制約へ `'party'` を追加（新規・既存テーブル移行関数 `ensure_entities_allow_party()` 実装）し、党本部 `political_org` と分離した政党専用 `D` ID 採番関数 `register_party_entity()` を追加。<br>3. **`base.db` 移行 & 検証**: `_parse_pdf_metadata()` を `R7` 形式へ更新し、`migrate_base_ssot_stage1.py` で事前バックアップ（[`base_stage1_20261212_072959Z.db`](file:///d:/dev/Giin/data/private/backup_pre_ssot/base_stage1_20261212_072959Z.db)）作成後に単一トランザクションで `base_reports` **`13,899`** 件の `fiscal_year` / `report_group_key` を `R7` 化・`entities` **`232,060`** 件の CHECK 制約を再構築（件数不変・`report_group_key` 全件一意・`令和%` 残存 `0` 件確認）。`test_keys.py` (`4/4`)・`test_entity_registry_party.py` (`2/2`)・`test_base_db.py` (`19/19`)・`run_test_suite.py`（Gate 1〜4・全 `5,976` Python ファイル構文・24 テスト）全合格。
- **背景・目的**: 3 層 DB（基本 DB / Giin DB / FundMesh D1）を基本 DB 単一 SSoT へ段階統合するための第 1 段階として、統一キー生成規則のコード化・政党専用エンティティ型 `'party'` のスキーマ対応・`base_reports.fiscal_year` の `R7` コード統一を実施。
- **変更内容・移行実績**:
  - [`pipeline/keys.py`](file:///d:/dev/Giin/pipeline/keys.py): `fiscal_year_code`, `fiscal_year_label`, `make_line_uid`, `make_node_id`, `make_edge_id` を新設。
  - [`pipeline/entity_id/registry.py`](file:///d:/dev/Giin/pipeline/entity_id/registry.py): `init_entity_schema` の CHECK 制約へ `'party'` を追加し、既存テーブル安全移行 `ensure_entities_allow_party()` および政党専用 `D` ID 採番 `register_party_entity()`（本部団体 `political_org` と別 ID）を実装。
  - [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py): `_parse_pdf_metadata()` が `fiscal_year` を `R7` コードで返すよう変更。
  - [`scripts/migrate_base_ssot_stage1.py`](file:///d:/dev/Giin/scripts/migrate_base_ssot_stage1.py): バックアップ `D:\dev\Giin\data\private\backup_pre_ssot\base_stage1_20261212_072959Z.db` 取得後、`base_reports` `13,899` 件を `R7` / `R7|...` へ更新し、`entities`（`232,060` 件）を再構築（事後検証全項目クリア）。
- **テスト結果**: [`testing/test_keys.py`](file:///d:/dev/Giin/testing/test_keys.py)（`4/4`）、[`testing/test_entity_registry_party.py`](file:///d:/dev/Giin/testing/test_entity_registry_party.py)（`2/2`）、[`testing/test_base_db.py`](file:///d:/dev/Giin/testing/test_base_db.py)（`19/19`）、および [`testing/run_test_suite.py`](file:///d:/dev/Giin/testing/run_test_suite.py)（Gate 1〜4・`5,976` Python ファイル・24 テスト）全合格。

### 【Drop 67】R7 報告書 出典 PDF URL のローカルパス混入修正 & 再発防止監査（2026-12-12）
- **主な変更対象**: `pipeline/base_db.py`, `pipeline/master_etl.py`, `scripts/run_phase1_refresh.py`, `scripts/backfill_pdf_source_urls.py` (新規), `testing/test_source_pdf_url.py` (新規), `seijishikin_donors.js`, `Drops.md`
- **到達成果・定量数値（要約）**: 1. **事象**: FundMesh の出典表示（例: 恵政会）が原本 URL ではなく `2025_東京都_恵政会.pdf` 等のローカルファイル名となっていた。公開 DB の R7 `reports` `13,899` 件中 `13,496` 件で `pdf_url` にローカルパスが格納されていた。<br>2. **原因**: `_parse_pdf_metadata()` が総務省 `index_meta.json` 由来ファイルにのみ `source_url` を付与しており、`Reports/2025_download_list.csv` 由来（総務省一般・47都道府県）の `pdf_files.source_pdf_url` が NULL のまま、`master_etl.py` が `local_pdf` へフォールバックしていた。<br>3. **修正**: `lookup_download_list_url()`（`保存ファイル名`／`保存先パス` basename・`__N` 接尾辞対応、http(s) のみ採用）を新設し `_parse_pdf_metadata()` へ統合。`master_etl.py` のローカルパスフォールバックを廃止し、未解決時は空文字＋`missing_source_url` 計上に変更。`backfill_pdf_source_urls.py` で `base.db` `pdf_files` `13,773` 件を更新（未解決 `0`）し、`run_phase1_refresh.py --production --stage4-only` でマスター DB を再同期。<br>4. **再発防止ガード & 横展開**: `_audit_master_dbs` へ `reports.pdf_url` の非 http 混入で `AUDIT-FAIL`・空値で `AUDIT-WARN` を出す監査を追加し、`master_etl.py` 内の他 `local_pdf` 経路にも波及がないことを確認。R7 `pdf_url` は private / public とも http **`13,899 / 13,899`**・空 `0`・ローカルパス `0`（全年度 private `14,571` / public `14,340`）、R6（public `441` / private `672`）不変、恵政会 → `https://www.senkyo.metro.tokyo.lg.jp/documents/d/senkyo/07teiki-shikin-ke_01`。`test_source_pdf_url.py` 2/2・`run_test_suite.py`（Gate 1〜4）全合格。
- **事象・原因**: FundMesh で「恵政会」等の出典が原本 URL ではなく `2025_東京都_恵政会.pdf` のみの表示になっていた。調査の結果、公開 DB `reports`（R7 全 `13,899` 件）のうち `13,496` 件で `pdf_url` にローカルパス（`D:\dev\Giin\Reports\2025\...`）が入っていた。原因は `_parse_pdf_metadata()` が総務省 `index_meta.json` のみに `source_url` を付与し、`Reports/*_download_list.csv` 由来の PDF に対して NULL のまま、`master_etl.py` が `local_pdf` へフォールバックしていたため。
- **修正・再発防止**: [`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py) に `lookup_download_list_url()` を実装して `_parse_pdf_metadata()` へ統合し、[`pipeline/master_etl.py`](file:///d:/dev/Giin/pipeline/master_etl.py) のローカルパスフォールバックを廃止した（横展開確認により `local_pdf` の他使用箇所に `pdf_url` 混入がないことも確認）。さらに [`scripts/run_phase1_refresh.py`](file:///d:/dev/Giin/scripts/run_phase1_refresh.py) の `_audit_master_dbs()` に非 http `pdf_url` 混入時の `AUDIT-FAIL` ガードを追加。[`scripts/backfill_pdf_source_urls.py`](file:///d:/dev/Giin/scripts/backfill_pdf_source_urls.py) で既存 `base.db` `13,773` 件を補完（未解決 `0` 件）後、`--stage4-only` でマスター DB を再同期した。
- **検証結果**: public / private 双方で R7 `pdf_url` http `13,899 / 13,899`・空 `0`・ローカルパス `0`（恵政会 → `https://www.senkyo.metro.tokyo.lg.jp/documents/d/senkyo/07teiki-shikin-ke_01`）、R6 件数不変（public `441`, private `672`）、`test_source_pdf_url.py` `2/2` および `run_test_suite.py`（Gate 1〜4）全合格。

### 【Drop 66】Phase 1 令和7年分 2-Pass 本番データ刷新・国会議員誤紐づけガード・都道府県7区分統一・Cloudflare 25 MiB 上限対応・FundMesh 同期（2026-12-11）
- **主な変更対象**: `.gitignore`, `data/political_funds_public.db` (`git rm --cached`), `app.js`, `political_funds_db.py`, `seijishikin_donors.js`, `pipeline/db.py`, `pipeline/ov_backend.py`, `pipeline/extractor.py`, `pipeline/base_db.py`, `pipeline/master_etl.py`, `pipeline/cleansing/abr_geocoder.py`, `run_batch.py`, `scripts/run_phase1_refresh.py` (新規), `testing/test_pipeline_batch.py`, `testing/test_master_etl.py`, `FundMesh/wrangler.jsonc`, `FundMesh/migrations/0001_init.sql`, `FundMesh/package.json`, `FundMesh/README.md`, `FundMesh/scripts/export_from_giin.py`, `FundMesh/scripts/seed_d1.py`, `FundMesh/scripts/test_export_from_giin.py`, `FundMesh/src/lib/api.ts`, `FundMesh/src/lib/__tests__/staticSnapshot.test.ts`, `FundMesh/src/data/meta_summary.json`, `Drops.md`
- **到達成果・定量数値（要約）**: 1. **Phase 1 R7 本番 2-Pass 抽出 & 統合マスター DB 刷新 (`Track [DP-Pref-Org-Category]` 完了)**: 全 `54,946` PDF インベントリから Pass 1 コア `13,008` PDF・Pass 2 寄附接続団体 `2,296` PDF の計 **`15,304` PDF / `220,713` 頁（`errors=0`, `skipped=48,164`, `zero_files=890`, 異常住所記録スキップ `12,373` 件）**を処理し、Stage 4 ETL を完了（`private.db` `531.93 MB` [`R6=672`, `R7=13,899`, `organizations=14,122`]・`public.db` **`467.16 MB`** [`R6=441`, `R7=13,899`, `organizations=14,003`, **`non_standard_org_category=0`**, `income_details=463,904`, `expense_details=392,212`, `entities=232,771`, `politician_links=1,688` (R7)/`2,129` (計)]）。<br>2. **国会議員名寄せ偽陽性ガード & 公開 R6 整合維持**: `master_etl.py` に総務省 `SS20261127/SS20251128` `index_meta.json` 最優先照合・非現職ブラックリスト・裏付け付き 1 文字編集距離／アナグラム照合・同姓ひらがな名不一致ガード・`_is_edit_dist_one` 高速化を実装し、`export_public_db()` の未解析 `pending` 行混入を修正。<br>3. **Cloudflare `< 25 MiB` 分割 & D1 10万件/日分割投入・`fundmesh.sibw.dev` 公開**: `seijishikin_donors.js` 重複除去（`10.08 MiB`, `42,070` 寄附者）・`Giin dist/`（9 ファイル `11.36 MiB`）を `main` マージし `https://giin.sibw.dev/` 反映確認（HTTP 200）。`FundMesh` を `sibw.dev` アカウント（`fundmesh.sibw.dev` カスタムドメイン・新 `fundmesh-db`）へ移行し、`20 MiB` 自動チャンク分割＋ローカル URL サニタイズにより **`12` 静的 JSON（`60.83 MB`、最大 `20.00 MiB`）**および `WITHOUT ROWID`＋4 インデックス＋MVP コア先行インターリーブ **1,170 SQL バッチ**（計 `1,744,046 writes`・全件完遂見込 **19 UTC 日**、R7: `orgs=12,905`, `nodes=230,223`, `edges=310,650`／R6: `orgs=426`, `nodes=6,775`, `edges=6,862`、実名漏洩 `0` 件）を出力してデプロイ。`seed_d1.py --remote` で Day 1 MVP コア（**`65/1170` バッチ・`94,345 rows_written < 100,000`・`meta_cnt=2`, `node_cnt=14,743`, `edge_cnt=16,211`**）を投入し、`https://fundmesh.sibw.dev/` および政党・団体・議員 `/neighbors` API の HTTP 200 応答を確認。`Giin` Gate 1〜4（182 テスト）および `FundMesh` Python `22/22`・Vitest `6/6`・`npm run build` 全合格。
- **背景・課題**: Drop 46〜64 で整備した OCR 精度向上基盤（ABR ジオコーダー・国税庁 586 万件索引・13 桁統合 `entity_id`・OpenVINO ハイブリッド推論・取り消し線検出）を用い、FundMesh v1.0 公開に向けて総務省および 47 都道府県の「国政政党・国会議員・国会議員関係政治団体」および寄附接続政治団体データを最新パイプラインで刷新する必要があった。全 `54,946` PDF を単一プロセス・全 22 様式で走査する従来の手順では計算コストが過大であり、13 桁 ID 列および全件データ格納により [`data/political_funds_public.db`](file:///d:/dev/Giin/data/political_funds_public.db)（`467.16 MB`）が GitHub 単一ファイル上限（`100 MB`）を超過するとともに、`seijishikin_donors.js` および `FundMesh` の静的 JSON スナップショット（`graph_R7_t2.json`, `search_R7_all.json`）が Cloudflare Pages / Workers Assets 単一ファイル上限（`25 MiB`）に達するため配信軽量化と自動分割が必須となった。また、本番初回 Stage 4 監査にて R6 公開件数の変動（期待 `441` → 実測 `448` 件）および 1 文字編集距離名寄せによる非現職／同姓別人誤紐づけが検出された。
- **技術的変更内容**:
  1. **公開 DB の Git 管理外化（`CR-RS-03` 一部完了）**: `.gitignore` に `data/political_funds_public.db` および `*.db-wal`/`*.db-shm` を追加し `git rm --cached data/political_funds_public.db` を実施（ローカル SSoT ファイルは保持）。
  2. **2 パス・9 様式・`その2` 0 円即スキップ・異常データ記録スキップ・マルチワーカー並列化（`pipeline/db.py`, `ov_backend.py`, `extractor.py`, `base_db.py`, `abr_geocoder.py`, `run_batch.py`）**: `pdf_files.is_zero_activity`・`page_jobs.structured_json` / `is_skipped` を追加し、`claim_next_pending_job(prefer_son2_first=True)` で物理 2 頁目 `その2` を先行 OCR して `income_current_year == 0` かつ `total_expense == 0` 時に同一ファイル残頁を一括 `is_skipped = 1` 化。`extract_page_raw(..., forms_mode='fundmesh')` で FundMesh 使用 9 様式（`その1/2/5/7/11/13/14/15/16`）以外の明細 OCR をスキップし、`structured_json` 保存によって二重 OCR を排除。`run_batch.py` で OpenVINO `NPU`＋`GPU.0`＋CPU 8 ワーカー並列処理に対応し、ABR タイムアウト／異常文字列を `data/private/irregular_records.jsonl` へ記録スキップする耐障害ガードを追加。
  3. **国会議員誤紐づけガード・7 区分統一・公開 R6 整合維持（`pipeline/master_etl.py`, `political_funds_db.py`, `scripts/run_phase1_refresh.py`）**: `master_etl.py` へ総務省 `SS20261127`/`SS20251128` `index_meta.json` 最優先照合、非現職ブラックリスト、政党・同姓ひらがな名矛盾ガード、地方公職除外、独立裏付け付き 1 文字編集距離／アナグラム照合、`_is_edit_dist_one` 高速化、`aliases_norm`・`donor_cache`・`alias_cache` 事前ロードを実装し、`form_01_cover` 由来の正規 7 区分（`Track [DP-Pref-Org-Category]` `CR-PC-01`/`02` 完了）へ全団体を統一。`export_public_db()` の `reports` 抽出を解析／検算済行のみへ限定し、未解析 R6 `pending` 行の混入を防止。`run_phase1_refresh.py` に `--stage4-only` 再同期モードを追加。
  4. **Cloudflare `25 MiB` 上限対応 & `FundMesh` 自動分割同期 & `fundmesh.sibw.dev` 移行・MVP 先行 D1 分割シード（`political_funds_db.py`, `app.js`, `FundMesh/index.html`, `FundMesh/wrangler.jsonc`, `FundMesh/migrations/0001_init.sql`, `FundMesh/scripts/export_from_giin.py`, `FundMesh/scripts/seed_d1.py`, `FundMesh/src/lib/api.ts`）**: `export_donors_js()` の重複配列を廃止して `seijishikin_donors.js` を `10.08 MiB` へ削減し、`app.js` を対応。`FundMesh` を `sibw.dev` アカウント（カスタムドメイン `https://fundmesh.sibw.dev/`・新規 `fundmesh-db`）へ移行し、`write_static_snapshots(..., max_chunk_bytes=20 MiB)`（25 MiB Fail-Fast 検査・UTF-8 バイト予算分割・`_safe_http_url`）と `api.ts` の並列チャンク結合を実装。さらに `0001_init.sql` を `WITHOUT ROWID`＋4 インデックスへ最適化、`write_sql_batches(batch_size=500, mvp_write_budget=88000)` を自己完結 MVP コア（政党・全国会議員・関連/主要政治団体＋所属＋主要資金フロー）先頭＆残余 `2,500` エッジ単位ノード/エッジ交互出力（`1,170` バッチ・計 `1,744,046 rows_written`）へ再編し、`seed_d1.py` へ `rows_written` 実績監視＋`95,000 writes/日` 自動停止＆`.remote_seed_state.json` レジューム機能を実装。
- **定量成果（本番 Phase 1 完了・`main` マージ・`giin.sibw.dev` / `fundmesh.sibw.dev` 本番公開・Day 1 MVP 投入完了）**:
  - **Stage 1〜3 本番 2-Pass バッチ**: `54,946` PDF インベントリから Pass 1 コア `13,008` PDF＋Pass 2 寄附接続団体 `2,296` PDF の計 **`15,304` PDF / `220,713` 頁を `error = 0` 件で完了**（`skipped=48,164`, `zero_files=890`, `irregular_records.jsonl=12,373` 件記録）。
  - **Stage 4 統合マスター DB 監査**: `private.db` `531.93 MB`（`R6=672`, `R7=13,899`, `organizations=14,122`・正規 7 区分外 `0` 件）、`public.db` **`467.16 MB`**（`R6=441`, `R7=13,899`, `organizations=14,003`・**正規 7 区分外 `0` 件**, `politician_links=1,688` [R7] / `2,129` [計], `income_details=463,904`, `expense_details=392,212`, `entities=232,771`）。
  - **`Giin` 配信・品質ゲート**: [`seijishikin_donors.js`](file:///d:/dev/Giin/seijishikin_donors.js) **`10.08 MiB`**（`42,070` 寄附者 / `45,036` 件）、`dist/` 全 9 ファイル合計 `11.36 MiB`（全件 `< 25 MiB`）。`testing/run_test_suite.py`（**Gate 1〜4**・全 `5,970` `.py` 構文・22 テスト 計 `182` 件、`test_political_funds_db` スキップなし `8/8`、Node.js UI テスト 3 本）全合格、`main` マージ後 [`https://giin.sibw.dev/`](https://giin.sibw.dev/) HTTP 200 確認。
  - **`FundMesh` 同期・`fundmesh.sibw.dev` 公開 & Day 1 MVP シード**: R7 `orgs=12,905, nodes=230,223, edges=310,650`, R6 `orgs=426, nodes=6,775, edges=6,862`。`public/data/`・`dist/data/` 全 12 ファイル（`60.83 MB`, 最大 `search_R7_all_p1.json` **`20.00 MiB < 25.00 MiB`**）、`individual` `149,640` 件実名漏洩 `0` 件、Python 単体 `22/22`・Vitest `6/6`・`npm run build`（`1.95s`）全合格。[`https://fundmesh.sibw.dev/`](https://fundmesh.sibw.dev/) デプロイ後、Day 1 MVP シード **`65/1170` バッチ（`94,345 rows_written` < `100,000`/日・`meta_cnt=2`, `node_cnt=14,743`, `edge_cnt=16,211`）**を完了し、`party:自民`（`400` 接続）・`自由民主党本部`（`55` フロー）・`pol:374`（`5` 接続）の実 API HTTP 200 応答を確認（全件完遂まで計約 19 UTC 日、残 `1,105` バッチは `npm run d1:seed:remote` で毎日自動再開）。

### 【Drop 65】Cloudflare Pages (`https://giin.sibw.dev/`) 独自サブドメイン公開対応 & 寄附先参照タブ非表示化（2026-12-10）
- **主な変更対象**: `_headers` (新規), `scripts/build_pages_dist.py` (新規), `.gitignore`, `index.html`, `style.css`, `app.js`, `functions/_middleware.js`, `scripts/generate_ogp_image.py`, `ogp.png`, `testing/test_render_runtime.js`, `testing/run_test_suite.py`, `Drops.md`
- **到達成果・定量数値（要約）**: 1. **Cloudflare Pages 25 MiB 上限対策 (`scripts/build_pages_dist.py`)**: 84.71 MiB の `data/political_funds_public.db` 等を公開対象から除外し、Web 公開必須 9 ファイル（合計 `5.26 MiB`・最大 `seijishikin_donors.js` `3.98 MiB < 25 MiB`）のみを `dist/` へコピー・サイズ検査するビルドスクリプトを新設（`.gitignore` へ `dist/` 追加）。<br>2. **`giin.sibw.dev` 統一・`*.pages.dev` 検索除外・ポータル導線**: `index.html`（`canonical`, `og:url`, `og:image`, `twitter:image`）、`app.js`、`ogp.png` を `https://giin.sibw.dev/` 基準へ統一し、`_headers`（`https://:project.pages.dev/*`）および `functions/_middleware.js` 双方で `*.pages.dev` に対して `X-Robots-Tag: noindex, nofollow` を付与。フッターにポータル `https://sibw.dev` 導線を追加し、PMHub リンクを `https://pmhub.sibw.dev/` へ更新。<br>3. **「寄附者（個人・団体）別 寄附先参照」タブ非表示化**: `#tab-btn-donor-lookup` を `hidden` 化（`.data-tab-btn[hidden]` CSS 非表示・`app.js` 3タブ限定・`?donor=` モーダル復元抑止・ミドルウェア `donor-lookup` 分岐削除）。`run_test_suite.py`（Gate 1〜4）全合格および本番 `https://giin.sibw.dev/` 疎通確認。
- **内容**: Cloudflare Pages 独自の `https://giin.sibw.dev/` 運用に向けて 25 MiB 上限対策ビルド [`scripts/build_pages_dist.py`](file:///d:/dev/Giin/scripts/build_pages_dist.py) を新設し、`_headers` および `functions/_middleware.js` による `*.pages.dev` 検索インデックス除外（`X-Robots-Tag: noindex, nofollow`）、OGP / canonical URL の `giin.sibw.dev` 統一、フッターのポータル `https://sibw.dev` 導線追加、および「寄附者別 寄附先参照」タブ（`#tab-btn-donor-lookup`）の非表示化を実施。`run_test_suite.py`（Gate 1〜4）全合格および本番疎通確認完了。

### 【Drop 64】ABR 投入前 OCR 誤読補正フック（`correct_address_ocr_errors`）7系統拡充 & 誤爆防止ガード（2026-12-07）
- **主な変更対象**: `pipeline/cleansing/address.py`, `testing/test_cleansing.py`, `docs/legacy_rule_based_address_logic.md`, `Drops.md`
- **到達成果・定量数値（要約）**: 1. **実データ実測に基づく 7 系統拡充（`address.py`）**: ルールベース推測を一切復活させず、①先頭ラベル・隣接列金額日付（`847,567R7/l1/10`）・先頭記号・付着1漢字除去、②`ビ)V`/`ビノレ`→`ビル` 補正＆非対称括弧・`~` 除去（`_strip_unbalanced_parens`: 正常対括弧 `(電気工事組合内)` は維持）、③衆参議員会館番地前置、④`東凩都`/`東尽都`/`北海道市` 補正、⑤47都道府県一意29接尾辞＋条件付`都`復元および曖昧8接尾辞（`川県`/`島県`等）の破損接頭辞除去→ABR委譲、⑥`十代出区`/`文頁区`/`新宿正`/`横浜行`/`戸塚又`/`徳島円`/`福井テ`/`山口戸`/`取行`/`頁かがわ`・一意1文字欠落自治体復元（`央区`/`田区`/`地行`/`妙円寺`/`大正区`/`二又町`/`京都市` 明示除外）、⑦`丁日`→`丁目`・`ト`→`1-` 補正（石川県イロハ地番除外）＆未解決文字列での `_normalize_banchi`（`千→1000`）抑止を実装。<br>2. **定量成果**: ライブ ABR（Port `8013`）実測にて `standard60`（ユニーク `1,094` 件 / `2,624` 行）の都道府県解決 **`1,036 → 1,065 / 1,094 (94.7% → 97.3%)`**・市区町村解決 **`1,028 → 1,065 / 1,094 (94.0% → 97.3%)`**（全行 `2,556 / 2,624 [97.4%]`, 発火 `49` 件, **退行 `0` 件**）を達成。`political_funds_private.db` `income_details` の従来 `'不明'`（`977` 種 / `1,569` 行）では **`524 / 977` 種 (`53.6%`) / `1,077 / 1,569` 行 (`68.6%`)** を都道府県解決。`quick20`（20件/228頁/`490.99s`）は Drop 63 比 **`improved=0, regressed=0`**（`all5=95.0%`, `form_15` では `台場2-3-3サントリーリー)Vド` を `None→東京都` 救済し `'1'..'4'` 誤一致4件を抑止）。`test_cleansing.py` 8/8 および `testing/run_test_suite.py`（Gate 1〜4・`5,968` `.py` 構文・`21` テスト計 `179` 件）全合格。
- **背景・課題**: Drop 63 で導入した最小 `correct_address_ocr_errors()`（3規則）の状態で実 PDF 住所（`standard60` ユニーク `1,094` 件および `political_funds_private.db` `93,433` 件）をライブ ABR へ投入した結果、表左罫線による都道府県・市区町村の先頭 1〜2 文字欠落、非対称括弧 `)` / `~` による ABR パーサーの `unknown` 化、市区町村漢字の OCR 誤読、議員会館の所在地略記、および未解決文字列での `_normalize_banchi()` による `千→1000` 誤変換が残存していた。
- **技術的変更内容**:
  1. **[`pipeline/cleansing/address.py`](file:///d:/dev/Giin/pipeline/cleansing/address.py)**: `correct_address_ocr_errors()` を 7 系統へ拡充し（①先頭ラベル・隣接列金額日付・記号・付着1漢字除去、②ビル名誤読 `ビ)V`/`ビノレ` 修正と対括弧維持型の非対称 `(`/`)`/`~` 除去、③衆参議員会館番地前置、④`東凩都`/`東尽都`/`北海道市` 補正、⑤47都道府県一意29接尾辞＋条件付`都`復元と曖昧8接尾辞除去→ABR委譲、⑥`十代出区`/`文頁区`/`新宿正`/`横浜行`/`戸塚又`/`徳島円`/`福井テ`/`山口戸`/`取行`/`頁かがわ` 等と ABR 全 1,892 市区町村で一意な先頭1文字欠落復元、⑦`丁日`→`丁目`・石川県イロハ除外付き `ト`→`1-` 補正）、さらに `clean_address()` で未解決文字列に対する `_normalize_banchi()` 非適用ガードを追加。
  2. **[`testing/test_cleansing.py`](file:///d:/dev/Giin/testing/test_cleansing.py) / [`docs/legacy_rule_based_address_logic.md`](file:///d:/dev/Giin/docs/legacy_rule_based_address_logic.md)**: 7 系統正例および実在地名（`地行`/`高円寺`/`妙円寺`/`大正区`/`二又町`/石川県 `湯谷町ト185`/`京都市`/`央区`/`田区`）・正常対括弧・`千→1000` 非変換の回帰テスト（`test_drop64_pre_abr_ocr_error_corrections_and_false_positive_guards`）を追加し、アーカイブ文書第5章に設計比較を追記。
- **定量成果**: ライブ ABR 評価にて `standard60`（`1,094` 種 / `2,624` 行）の都道府県解決率が `1,036→1,065/1,094 (94.7%→97.3%)`、市区町村解決率が `1,028→1,065/1,094 (94.0%→97.3%)`（全行 `97.4%`、発火 `49` 件、**退行 `0` 件**）へ上昇。`income_details` 従来 `'不明'` 住所 `977` 種（`1,569` 行）では **`524/977` 種（`53.6%`）・`1,077/1,569` 行（`68.6%`）** を解決。`quick20`（`490.99s`）は Drop 63 比 `improved=0, regressed=0`、`run_test_suite.py`（Gate 1〜4・`5,968` `.py`・`21` テスト計 `179` 件）全合格。

### 【Drop 63】Track [Political-Funds-OCR-Quality] 完了: デジタル庁 ABR ジオコーダー (`mt_town_all.csv.zip`) 本番一本化・FundMesh 連動自動起動・OCR誤読補正フック・全フォールバック廃止 Fail-Fast 化 (`CR-OQ-08`)（2026-12-07）
- **主な変更対象**: `docs/legacy_rule_based_address_logic.md` (新規), `scripts/build_abr_db_from_mt_town.mjs` (新規), `scripts/start_abr_server.py` (新規), `start_abr.bat` (新規), `pipeline/cleansing/abr_geocoder.py`, `pipeline/cleansing/address.py`, `pipeline/cleansing/loader.py`, `pipeline/cleansing/dictionaries/admin_areas.json` (削除), `pipeline/base_db.py`, `pipeline/master_etl.py`, `pipeline/extractor.py`, `pipeline/entity_id/resolver.py`, `political_funds_db.py`, `run_batch.py`, `scripts/eval_base_db_benchmark.py`, `testing/`, `FundMesh/scripts/ensure_abr_server.py` (新規), `FundMesh/start.bat`, `FundMesh/package.json`, `FundMesh/scripts/export_from_giin.py`, `FundMesh/scripts/seed_d1.py`, `Orchestration/ports.json`, `Orchestration/port_manager.py`, `Drops.md`
- **到達成果・定量数値（要約）**: 1. **ローカル閉域 ABR (`mt_town_all.csv.zip`) 構築 & 連動起動**: `D:\dev\Giin\data\private\mt_town_all.csv.zip` (`11,548,614 bytes`) から公式 `@digital-go-jp/abr-geocoder` (`v2.3.1` + Node `v22.23.5`) DB・54 Trie キャッシュを完全オフライン構築（**47都道府県 / 1,892市区町村 / 727,405町字 / `194.24s`**）。Port **`8013`** (`AbrGeocoder`) へ登録し、`FundMesh` (`start.bat`, `npm run dev/preview`) 起動時に事前自動起動＋未起動時即時停止を統合。<br>2. **OCR誤読補正フック・既存ロジックアーカイブ・ルールベース廃止**: 削除前のルールベースロジック・`admin_areas.json` 規模（1,955市区町村・897一意町名）を [`docs/legacy_rule_based_address_logic.md`](file:///d:/dev/Giin/docs/legacy_rule_based_address_logic.md) に記録。ABR 前段に専用フック [`correct_address_ocr_errors()`](file:///d:/dev/Giin/pipeline/cleansing/address.py)（最小実装：`東京部`→`東京都`・`大阪行`→`大阪府`・`京都行`→`京都府`）を新設し、都道府県/市区町村アンカー欠落の町名単独誤爆（`花園町1-1` / `中央通り`）を防ぐ `_has_admin_anchor_in_input` ガードを `AbrGeocoderResolver.resolve()` に配備した上で `DefaultAdminAddressResolver` と `admin_areas.json` を完全削除。<br>3. **全ローカルサービス/マスタ横断 Fail-Fast 化 & 定量検証**: ABR ほか必須8対象（辞書 loader / DEIM・PARSEQ ONNX / NTA索引・政党シード / `data.js` / `pages.csv` / Base DB・`political_funds_public.db` / `entity_id` 列 / FundMesh SSoT・`manifest.json`）で暗黙フォールバックを撤廃し `RequiredResourceUnavailableError` 等で即時停止。ライブ ABR 経由 `quick20`（20件/228頁/`544.41s`）で **`all5=95.0%`・`org_name=100.0%`・`その2↔その7=100.0%`（Drop 62 比 `improved=0, regressed=0`）**、`abr_cache_v2` `375/389 (96.4%)` 解決、`form_07` 住所記載行 **`22/22` (100%)**・`form_05` `10/10`・`form_14` `58/60`・`form_15` `199/216`・`form_01` `13/20` を確認（`quick20` 後追加の `_has_admin_anchor_in_input` により曖昧9件を `'不明'` へ安全戻し）。`run_test_suite.py`（**Gate 1〜4**・全 **5,968** Python ファイル・21テスト計 **178** 件）および `FundMesh` Python **18/18**・Vitest **5/5**・`vite build` 0エラーに完全合格（本Dropをもって `Track [Political-Funds-OCR-Quality]` 全 `CR-OQ-01`〜`12` 完了）。
- **背景・課題**: Drop 62 まで住所正規化は国税庁索引由来の暫定ルールベース辞書（`DefaultAdminAddressResolver` / `admin_areas.json`）へフォールバックする構成であり、デジタル庁アドレス・ベース・レジストリ（`@digital-go-jp/abr-geocoder` ＋ `mt_town_all.csv.zip`）の厳密な町字階層照合との乖離や、ABR/NTA/ONNX/DB 等ローカル必須サービス・マスタ欠損時に暗黙フォールバックして気づかず不完全データで継続するリスクが課題であった。
- **技術的変更内容**:
  1. **ローカル閉域 ABR 環境構築 & `FundMesh` 連動自動起動**: `D:\dev\Giin\data\private\abr_geocoder\runtime\` へポータブル Node.js `v22.23.5` + `@digital-go-jp/abr-geocoder@2.3.1` を閉域配備し、[`scripts/build_abr_db_from_mt_town.mjs`](file:///d:/dev/Giin/scripts/build_abr_db_from_mt_town.mjs) によりローカル [`data/private/mt_town_all.csv.zip`](file:///d:/dev/Giin/data/private/mt_town_all.csv.zip)（`11,548,614 bytes`）のみから `common.sqlite`（**47都道府県・1,892市区町村・727,405町字**）＋54 Trie キャッシュを完全オフライン生成。`Orchestration/ports.json` に `AbrGeocoder`（Port `8013`）を登録し、[`scripts/start_abr_server.py`](file:///d:/dev/Giin/scripts/start_abr_server.py)・[`start_abr.bat`](file:///d:/dev/Giin/start_abr.bat)・[`FundMesh/scripts/ensure_abr_server.py`](file:///d:/dev/FundMesh/scripts/ensure_abr_server.py) 経由で `FundMesh` 起動時（`start.bat`, `npm run dev/preview`）に自動共起動（未準備時は即時エラー停止）。
  2. **OCR誤読補正フック新設・既存ロジックアーカイブ・ルールベース全面廃止**: 削除前の `DefaultAdminAddressResolver` / `admin_areas.json` 仕様・比較用 `git show dcc4e5f` コマンドを [`docs/legacy_rule_based_address_logic.md`](file:///d:/dev/Giin/docs/legacy_rule_based_address_logic.md) に保存。[`pipeline/cleansing/address.py`](file:///d:/dev/Giin/pipeline/cleansing/address.py) へ ABR 前段フック [`correct_address_ocr_errors()`](file:///d:/dev/Giin/pipeline/cleansing/address.py)（初期最小実装：`東京部`→`東京都`・`大阪行`→`大阪府`・`京都行`→`京都府`）を新設。[`pipeline/cleansing/abr_geocoder.py`](file:///d:/dev/Giin/pipeline/cleansing/abr_geocoder.py) を v2.3.1 JSON・`abr_cache_v2`・`preflight_check()`・町名単独誤爆防止 `_has_admin_anchor_in_input`（入力に都道府県名・市区町村/郡名のいずれも存在しない場合 `不明` とするガード）へ全面刷新し、`DefaultAdminAddressResolver` と `admin_areas.json` を完全削除。
  3. **横断 Fail-Fast 徹底**: ABR・辞書ローダ・DEIM/PARSEQ ONNX・NTA 586万件索引・政党シード・`data.js`/`pages.csv`・Base DB/`political_funds_public.db`・`entity_id` 列チェック・`FundMesh` SSoT/`manifest.json` の全暗黙フォールバックを廃止し、欠損・異常時は即時例外送出・終了コード 1 で停止する構成へ統一。
- **定量成果**: ライブ ABR（Port `8013`）接続状態での `quick20` ベンチマーク（20件/228頁/`544.41s`）にて **`その2` 5項目全一致 `95.0%`・`その1` 団体名 `100.0%`・`その2↔その7=100.0%`・Drop 62 比 `improved=0, regressed=0`** を達成（`_has_admin_anchor_in_input` により380件中9件の町名単独誤認のみ抑止）。`testing/run_test_suite.py`（Gate 1〜4・全 5,968 Python ファイル・21テスト 178件）および `FundMesh` Python `18/18`・Vitest `5/5`・`npm run build` すべて合格（本 Drop 完了により `Track [Political-Funds-OCR-Quality]` は全 CR 完了につき構想・詳細からアーカイブへ移行）。

### 【Drop 62】Track [Political-Funds-OCR-Quality]: FundMesh 表示項目特化 OCR・構造抽出・名寄せ精度向上 (`CR-OQ-12`)（2026-12-07）
- **主な変更対象**: `pipeline/cleansing/dictionaries/admin_areas.json`, `pipeline/cleansing/dictionaries/ocr_misreads.json`, `pipeline/cleansing/address.py`, `pipeline/cleansing/name.py`, `pipeline/extractor.py`, `pipeline/forms.py`, `pipeline/postprocess.py`, `pipeline/base_db.py`, `pipeline/master_etl.py`, `political_funds_db.py`, `testing/test_cleansing.py`, `testing/test_base_db.py`, `testing/test_master_etl.py`, `Drops.md`
- **到達成果・定量数値**: 1. **対象切り分け (`docs/fundmesh_data_lineage_matrix.xlsx`)**: 4シート（画面表示45項目・D1カラム39列・22様式採用状況・個人情報フィルタ）に基づき FundMesh 画面表示項目（`その1/2/5/7/11/13/14/15/16` の主要項目）に特化して6項目の改善を実施（`その3/4/6/8/9/10/12/17〜20/1015/1016`・非公開詳細は変更対象外・非退行維持）。<br>2. **6項目の改善実装**: ①国税庁索引由来の全国 **1,955** 市区町村郡・**897** 一意町村・同名異県2市（`伊達市`, `府中市`）辞書構築＋`大阪行`/`東京部` 補正＋Base DB / Master DB 共通解決（`hint_prefecture` 付）、②`その1` 表紙の隣接セル・余白チェック枠検出・チェック記号（`回図◇四☒`）追加・セル内改行保持・2行分割 `diet_candidate_name`/`fund_mgmt_notifier_name` 抽出・構造的 `is_fund_mgmt_org` 推論・`member_name_db` 異体字/通称含む1文字編集距離唯一一致＆4文字唯一アナグラム照合＆`政党の支部` 優先判定、③明細 `extract_detail_header_text`・3択併記ヘッダ一意丸印ガード・ページ連続伝播＋総括表残額セクション部分和ソルバ、④明細 `date_suffix`/先頭罫線ノイズ `'1'` による右列ズレ抑止・`_clean_field_tail` 末尾記号除去・2行店舗名時の住所欄自動復帰、⑤`(樹`/`(梱`/`昧JR...` 補正・法人/労組/ホテル/研究機関キーワード拡充・法人/政治団体ページの `is_org` 強制と個人職業欄クリア、⑥総括表末尾4〜5桁セル内罫線 `'1'` 除去3桁候補（`'317 3 1'→'373'`）追加。<br>3. **定量検証**: `quick20`（20件/228頁）で **`その2` 5項目全一致 `90.0%→95.0%`**・`その13` 支出総額 `85.0%→90.0%`（`improved=7, regressed=0`）。`standard60`（60件/872頁）で **`その2` 5項目全一致 `93.3%→96.7% (58/60)`**・`income_current_year 95.0%→98.3%`・`total_expense 96.7%→98.3%`・`その2↔その7 96.7%→98.3%`・`その13 78.3%→80.0%`（**`improved=11, regressed=0`**）。`drop60_master_etl` 比 `drop62_master_etl`（隔離同期）では、**関連議員 GT 一致 `10/23 (43.5%) → 21/23 (91.3%)`**、**収入都道府県判明 `192/298 (64.4%) → 298/300 (99.3%)`**、**法人/政治団体の個人(`P`/個人)誤分類 `73 → 0` 件**、**非個人職業欄混入 `31 → 0` 件**、支出明細 `その14` 3費目（639/329/60）・`その15` 6費目（841/161/94/86/24/4）分化、日付ノイズ `payee_name` `9 → 3` 件、`FundMesh` `build_graph_for_year("R7")` 正常生成（`1,194` ノード / `1,381` エッジ / 公開DB詳細住所列 `0` 件）を確認。`run_test_suite.py`（**Gate 1〜4**・全 **5,967** Python ファイル・21テスト計 **177** 件）および `FundMesh/scripts/test_export_from_giin.py`（**15/15**）全合格。

### 【Drop 61】Track [FM-Public-Launch]: FundMesh 13桁統合 `entity_id` 収支横断ノード統合 & `is_other_aggregate` 集計順修正 (`CR-FM-11`)（2026-12-07）
- **主な変更対象**: `d:\dev\FundMesh\scripts\export_from_giin.py`, `d:\dev\FundMesh\scripts\test_export_from_giin.py`, `Drops.md`
- **到達成果・定量数値**: 1. **13桁統合 `entity_id` による収支横断名寄せ統合 (`export_from_giin.py`)**: `_table_columns` 動的検査による旧スキーマ後方互換を維持しつつ、`entity_id_aliases` / `entities.merged_into_id` の循環安全推移解決（`_resolve_eid`）と `active_org_by_eid`（`organizations.entity_id -> canon_oid`）を実装。報告政治団体の `entity_id` 一致時は収支とも既存 `org:{oid}` へ直接エッジ接続（`total_in`/`total_out` 非重複加算）し、外部法人・団体・個人は収入・支出共通プレフィックス（`corp:{eid}` / `extorg:{eid}` / `indiv:{eid}`）へ統一して両面法人の中央列自動配置と `--target public` 時全個人匿名ラベル維持（`ensure_node` 安全補完付）を実装。<br>2. **`is_other_aggregate = 1` 集計順修正 (`export_from_giin.py`)**: `if er['is_other_aggregate']: continue` を `itemized_exp += amt` の直前へ移動し、`rem_exp = max(0, om['eff_exp'] - itemized_exp)` から D1 用 `other_exp:{oid}` ノード・エッジを生成（静的 JSON からの除外仕様は維持）。<br>3. **定量検証**: `test_export_from_giin.py` **15/15 合格**（既存 11 件＋新規 `EntityIdUnificationTest` 4 件）、`npm test`（Vitest **5/5**）、`npm run build`（`tsc -b && vite build` 0 エラー）をすべて通過。Drop 60 隔離ドライラン DB（`standard60` 60 団体）実測で `corp: 570 → 496 (-74ノード統合)`・`dual_corp: 1`・`other_expense: 0 → 48`・個人非匿名 `0` 件を確認し、現行本番 `data/political_funds_public.db`（R7: `org_count=6,155`, `node_count=104,959`, `edge_count=121,633`）でも後方互換・エラー 0 件を確認。

### 【Drop 60】Track [DP-Base-DB-Architecture] 完了: 基本DB→統合マスターDB ETL・13桁ID連動・2層匿名化・2行ヘッダCSV (`CR-BD-03`)（2026-12-07）
- **主な変更対象**: `pipeline/master_etl.py` (新規), `pipeline/base_db.py`, `pipeline/forms.py`, `pipeline/validator.py`, `pipeline/db.py`, `political_funds_db.py`, `run_batch.py`, `testing/test_master_etl.py` (新規), `testing/test_political_funds_db.py`, `Drops.md`
- **到達成果・定量数値**: 1. **上流カテゴリ補完 & `org_entity_id` 連携 (`db.py`, `validator.py`, `forms.py`, `base_db.py`)**: `extracted_rows.page_category` の追加保存、`classify_detail_page_category` による頁ヘッダ区分判定、`_reconcile_report_cross_forms` による単一残差費目自動付与、および `form_01_cover.org_entity_id` / `base_reports.org_entity_id` の 13 桁統合 ID 登録・確定を実装。<br>2. **基本DB → 統合マスターDB 2層ETL (`master_etl.py`, `political_funds_db.py`, `run_batch.py`)**: `sync_base_db_to_master_db` を新設し、`is_active=1` かつ分冊完遂・未完了 0 頁ゲート、既存他年度（R6 等）非破壊共存、7 区分正規化（入口ラベル禁止）、`entities` / `entity_id_aliases` 同期・`resolve_entity_id()` 13 桁推移解決＋議員 `M` ID 付与、`form_05`+`07`+`11` 収入詳細、`form_14`+`15`+`16` 支出詳細＋グループ/総計予算上限付き `is_other_aggregate=1` 差額補完（`item_category IS NULL` 明細との二重計上抑止）、`recipient_org_id` 連結、`seijishikin_donors.js` 出力、および `export_public_db`（秘密 4 列物理除外・個人 `office_address` 空文字）を統合。あわせて `political_funds_db.py` の `export_db_to_csv` を 2 行ヘッダ＋`NULL`/`0` 明示仕様へ統一し、`--sync-from-base-db`・`run_batch.py --master-private-db / --master-public-db` CLI を実装（これをもって `Track [DP-Base-DB-Architecture]` 全 7 CR が完了）。<br>3. **定量検証**: 単体・結合テスト `test_master_etl.py`（**3/3**）・`test_political_funds_db.py`（**8/8**）・`test_base_db.py`（**18/18**）・`test_pipeline_batch.py`（**18/18**）および `testing/run_test_suite.py`（**Gate 1〜4 全合格**、Gate 2 全 `5,967` Python ファイル構文検査・21 テストファイル・**174 件**合格）を通過。`standard60`（60 件・隔離ディレクトリ）ドライランで **`reports_synced = 60/60`・`v_base_report_summary` 5 項目全一致 `60/60`（不一致 0 件）**、個人情報除外 4 列残存 `0` 件・個人/集約 `office_address` `0` 件、厳格日付違反 `0` 件、非正金額 `0` 件、不正団体区分 `0` 件、`verified_status`（`exact: 55, partial: 5`）、支出総額一致 `51/60`、`public.db` 7 分析ビュー全件応答・2 行ヘッダ CSV 21 ファイル（`NULL` 7,345 セル / `0` 5,416 セル）を確認（既存 `data/political_funds_public.db` 非改変）。

### 【Drop 59】Track [Political-Funds-OCR-Quality]: 取り消し訂正線認識 & 非抹消段抽出機構 (`CR-OQ-11`)（2026-12-07）
- **主な変更対象**: `pipeline/extractor.py`, `pipeline/forms.py`, `pipeline/validator.py`, `scripts/eval_base_db_benchmark.py`, `data/strikethrough_gt_overrides.json`, `testing/test_pipeline_batch.py`, `testing/test_base_db.py`, `testing/test_eval_benchmark.py`, `Drops.md`
- **到達成果・定量数値**: 1. **単段セル非干渉・2段以上訂正セル限定抽出 (`extractor.py`)**: `_split_horizontal_text_bands` に癒着バンド分割を追加し、`NdlOcrEngine.recognize_cell` で `width>=48` かつ非単位テキスト2段以上（`_UNIT_ONLY_BAND_RE` 除外）・`compute_band_strikethrough_score`（`max_sc>=0.72` かつ `max_sc-min_sc>=0.22`）を満たす場合のみ抹消段へ `⟦STRIKE:...⟧` を付与（広幅テキスト折り返し末尾の狭小最終行誤検知ガード付）。`src=text` ページでも水平ベクトル罫線の文字貫通を検出し、`extract_page_raw` の `has_red_stamp` へ反映。<br>2. **非抹消段優先パース＆清潔セル保護 (`validator.py`, `forms.py`)**: `strip_strikethrough_tags` / `split_unstruck_and_struck` を導入し、非抹消段を主候補・抹消段を総括表フォールバック候補として分離。`_extract_digits_from_cell` 単一単位誤字 (`日`/`白`) 除去＋3桁分割ガード（`==3` 厳格化による `RID=30121` 保護）、`join_split_amount_cells` の先行3桁枠限定2セル円枠結合（`RID=3007` の `'9 5'\|'8'` 結合と `RID=43810`/`52347` 非退行の両立）、および明細訂正行の2行誤展開抑止を実装。<br>3. **定量結果**: 単体テスト **48/48 合格**・`testing/run_test_suite.py`（Gate 1〜4）全合格。Drop 58 比の標準DB GT 回帰評価で **`quick20`（20件/228頁・`533.38秒`）`improved=0, regressed=0`**、`standard60`（60件/872頁・`1938.25秒`）**`improved=1, regressed=0`**（`その2`5項目全一致 `93.3% [56/60]`、`その2↔その7` `96.7%`、`政治活動費↔その15` `91.7%`）を達成し、正常帳票の認識率非低下を確認。さらに `--gt-overrides`（[`strikethrough_gt_overrides.json`](file:///d:/dev/Giin/data/strikethrough_gt_overrides.json)）によるPDF原本訂正後GT評価では `quick20` **`その2` 5項目全一致 `95.0% (19/20)`**（`+5.0pt`）・`その13` 支出総額 `90.0%`（`improved=7, regressed=0`）、`standard60` **`その2` 5項目全一致 `96.7% (58/60)`**（`+3.34pt`）・`その13` 支出総額 `80.0%`（`+1.67pt`, `improved=12, regressed=0`）を記録（`RID=2922`, `RID=3007` の様式2・13訂正値一致を確認）。

### 【Drop 58】Track [DP-Base-DB-Architecture]: `その7`・`その15` 残差ギャップ解消 (`CR-BD-07`)（2026-12-07）
- **主な変更対象**: `pipeline/extractor.py`, `pipeline/forms.py`, `pipeline/base_db.py`, `testing/test_base_db.py`, `Drops.md`
- **到達成果・定量数値**: 1. **様式検出・2Dグリッド改善 (`extractor.py`, `forms.py`)**: `(そのI5)` OCR表記・`その13`見出し/分割`小計`セル結合を拡張し、`extractor.py`のOCR全グリッドタイトル判定・`base_db.py`全行ヒント再判定を追加。`src=text` 2Dグリッドの`anchor_cy`非ドリフト＋`y_tol`（`max(6.2, max*0.60)`）、`その15`単独日付優先・`/11/26`補完・`の頁の小叶`小計化・金額トークン`left_val`誤消費防止・0明細頁`そ今ロの他支計出`の`other_aggregate`確定を実装。<br>2. **金額正規化・ソルバー・様式間修復 (`forms.py`, `base_db.py`)**: `1円`ヘッダノイズ/`1 1`末尾`IndexError`/3桁枠誤分割2候補抑制（3箱百万枠/`百\d`のみ別候補）/`2. 5 7|5 4 0`/`3,0000, 000`単一候補化/`19,4 1 2|円370`・`1|12 0 0`抽出を整備。`その2`単一破損項目＆`m_clip`末尾ゼロ補完、`その13`アンカー内`political_expense_total`回復、`base_db.py`の差替重複頁抑止・`*1000`桁補正・`その7`頁なしゼロ補完・`form_13`部分配列回復を実装。<br>3. **定量結果**: `quick20`（20件/228頁・`493.03秒`）で **`その2↔その7` `100.0% (20/20)`**、**`政治活動費↔その15` `90.0% → 95.0% (19/20)`**、**`両方一致` `90.0% → 95.0% (19/20)`**、`その13`支出総額 `80.0% → 85.0%`（`improved=1, regressed=0`）。`standard60`（60件/872頁・`1777.47秒`）で **`その2↔その7` `81.67% → 96.67% (58/60)`**、**`政治活動費↔その15` `66.67% → 91.67% (55/60)`**、**`両方一致` `65.00% → 90.00% (54/60)`**、`その2`5項目全一致 `91.67% → 93.33% (56/60)`、`その13`支出総額 `73.33% → 78.33% (47/60)`、`v_base_report_summary` 支出総額 `95.00% → 96.67% (58/60)`（`improved=5, regressed=0`；総務省`exact` `その2↔その7` `100.0%` / `政治活動費↔その15` `93.33%`、都道府県 双方 `96.67%`）。`unittest`（46/46）および `run_test_suite.py`（Gate 1〜4）全合格。

### 【Drop 57】Track [DP-Base-DB-Architecture]: `その7`（寄附の内訳）・`その15`（政治活動費の内訳）明細抽出＆様式間突合是正 (`CR-BD-06`)（2026-12-06）
- **主な変更対象**: `pipeline/extractor.py`, `pipeline/validator.py`, `pipeline/forms.py`, `pipeline/base_db.py`, `scripts/eval_base_db_benchmark.py`, `testing/test_base_db.py`, `testing/test_eval_benchmark.py`, `Drops.md`
- **到達成果・定量数値**: 1. **表・OCR・グリッド前処理 (`extractor.py`)**: 薄罫線・破線行の復元（オリジナル右余白 `x_inset_right` は `23826 p2 r0` 検証に基づき維持）、取り消し線誤ドロップ解除、非チェックボックス様式含む `(cid:)`/`■` 破損テキストページの OCR 自動フォールバック、`src=text` 2Dグリッドの日付境界分割＆単語結合許容縮小（`14.0→7.5`）を実装。<br>2. **詳細明細・総括表パーサー (`forms.py`, `validator.py`)**: `゜`/`○` ゼロ記号・`35)608→35,608` 括弧補正・`3桁/日/。` サブカラム終端停止・1セル切れ端数 `m_clip` 復元、`other_aggregate` 分離計算と `この頁の小計` 部分和解決、結合セル多行展開（`_expand_merged_detail_rows`）、`(注)` 脚注スキャン遮断、`[金額][日付][支出先]` 分離、同一頁 `category_total` 突合、および `その13`/`その2都` 右列小計・見出し同居行誤ロック防止を実装。<br>3. **基本DB 様式間突合 & ベンチマーク拡張 (`base_db.py`, `eval_base_db_benchmark.py`)**: `_reconcile_report_cross_forms`（候補部分和での明細金額確定、`その2`/`その13` 未設定合計の小計/0補完、`CROSS_FORM_*_MISMATCH` 検証フラグ）と `son2_vs_son7_donation_match` / `son2_13_vs_son15_political_match` / `both_son7_son15_match` 指標を統合。<br>4. **定量結果**: `quick20`（20件/228頁・`474.64秒`）で Drop 56 比 `その2↔その7` **`40.0% (8/20) → 100.0% (20/20)`**、`政治活動費↔その15` **`30.0% (6/20) → 90.0% (18/20)`**、`両方一致` **`25.0% (5/20) → 90.0% (18/20)`**、`その13` 支出総額 `65.0% → 80.0%`、`v_base_report_summary` 支出総額 `90.0% → 95.0%`（**`improved=3`, `regressed=0`**）。`standard60`（60件/872頁・`1780.66秒`）で `その2` 5項目全一致 `91.7% (55/60)`、`その1` 団体名 `100.0% (60/60)`、`その2↔その7` **`81.7% (49/60)`**（都道府県 `90.0%`, 総務省exact `80.0%`）、`政治活動費↔その15` **`66.7% (40/60)`**（都道府県 `90.0%`, 総務省exact `60.0%`）を達成。`test_base_db.py`/`test_eval_benchmark.py`/`test_pipeline_batch.py`/`test_r7_pipeline.py` および `run_test_suite.py`（Gate 1〜4）全合格。

### 【Drop 56】Track [DP-Base-DB-Architecture]: 残課題一括対応 Step C（ダウンローダー正規化・ファイル名団体名正答化・`その17`/`その13`/`その20`/`その2`改修）（2026-12-06）
- **主な変更対象**: `download_seijishikin.py`, `build_r7_download_list.py`, `download_r7_reports.py`, `pipeline/base_db.py`, `pipeline/extractor.py`, `pipeline/forms.py`, `scripts/eval_base_db_benchmark.py`, `testing/test_r7_pipeline.py`, `testing/test_base_db.py`, `Drops.md`
- **到達成果・定量数値（要約）**: 1. **ダウンロード処理ファイル名正規化 & 団体名正答化**: `strip_pdf_noise` / `normalize_pdf_filename` を `download_seijishikin.py` / `build_r7_download_list.py` / `download_r7_reports.py`（`build_round_robin_queue`・`_download_one`・`sync_csv_download_flags`）へ統合し、保存・CSV同期時に末尾の `(PDF 83.6KB)` / `(PDF形式)` 等を自動除去。`base_db.py`・`eval_base_db_benchmark.py` で正規化ファイル名由来団体名を正答採用（兵庫 `(010735)` や分冊 `(その1)` は維持）。<br>2. **5領域の抽出・解決是正**: ①`その17` の `囚`/`図`/`IZ`/空欄判定＆双子列幅 `w*0.26`＋内枠ホール画素判定、②表紙 `16px` 空白分割・`会計責任者`ラベル拡張・ふりがな先頭補完、③`その13` `支上の総括表`/`潮収書等→1015`＆`src=text` 先行金額行ペアリング＆`v_base_report_summary` 統合支出参考指標追加、④`その20` `is_attachment` 保護＆末尾余白 `0` 確定・DP桁昇格条件厳格化、⑤`その2` `startswith` 接頭辞一致修復（`5225406→52254064`）を実装。<br>3. **ベンチマーク実測 (`quick20`: 20件 / 228頁・`484.61秒` / `2.125秒/頁`)**: **Drop 55 比 `improved = 13` / `regressed = 0`**、**Drop 54 比 `improved = 64` / `regressed = 0`**。`form_02_summary` 5項目全一致率 `85.0% → 90.0%`（総務省 exact `100.0%` [5/5], 都道府県 `100.0%` [10/10]）、`form_01_cover` 団体名一致 **`50.0% → 100.0%` (20/20)**（NULL率 `0.0%`、所在地 `100.0%`・代表者 `95.0%`・会計責任者 `90.0%`）、`form_13` 支出総額一致 `60.0% → 65.0%`（統合ビュー `v_base_report_summary` 支出総額一致 **`90.0%`** [18/20]）、`form_17` 有無確定 **`50.2% → 96.1%` (197/205)**、`form_20` 検出 **`85.0% → 100.0%` (20/20)**、未分類頁率 **`0.9% → 0.0%` (0/228)**。単体テスト 44/44 件・`run_test_suite.py`（Gate 1〜4）全合格。
- **背景・課題**: Drop 55 時点で残存していた `FORM17_HAS_ASSET_UNDECIDED` (`55%`)、`FORM01_ORG_NAME_MISMATCH` (`45%`)、`FORM13_GRAND_TOTAL_MISMATCH` (`40%`)、`FORM20_NOT_DETECTED` (`15%`)、`UNCLASSIFIED_PAGES_PRESENT` (`10%`)、および `form_02_summary` 残余 3 件の課題を一括解消するとともに、保存ファイル名および団体名正答から末尾の `(PDF 83.6KB)` / `(PDF形式)` 等ノイズを除去し、ファイル名由来団体名を正答として統一する要件に対応した。
- **技術的変更内容**:
  1. **[`download_seijishikin.py`](file:///d:/dev/Giin/download_seijishikin.py) / [`build_r7_download_list.py`](file:///d:/dev/Giin/build_r7_download_list.py) / [`download_r7_reports.py`](file:///d:/dev/Giin/download_r7_reports.py)**: 半角・全角両対応の `strip_pdf_noise` / `normalize_pdf_filename` を共通実装し、PDF ダウンロード時（`_download_one`・`build_round_robin_queue`・`sync_csv_download_flags`・`run_crawler`）にファイル名・CSV 保存パスから `(PDF 83.6KB)`・`(PDF形式)`・`（ＰＤＦ形式 197キロバイト）` 等を自動除去するよう組み込み（兵庫県 `(010735)` や分冊 `(その1)` 等は保持）。
  2. **[`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py) / [`scripts/eval_base_db_benchmark.py`](file:///d:/dev/Giin/scripts/eval_base_db_benchmark.py)**: 構造化ファイル名から抽出した正規化団体名を `form_01_cover.org_name_raw` およびベンチマーク正解の基準値として採用。`resolve_report_page_forms` の `その20` 誤除外遮断・DP 単桁昇格順序ガード・末尾余白頁 `0` 分類を実装。`eval_base_db_benchmark.py` へ参考指標として `v_base_report_summary.total_expense` 統合支出総額一致率を追加。
  3. **[`pipeline/extractor.py`](file:///d:/dev/Giin/pipeline/extractor.py) / [`pipeline/forms.py`](file:///d:/dev/Giin/pipeline/forms.py)**: `その17` の `囚`/`図`/`IZ`/空欄対比と双子列幅 `w*0.26`＋内枠ホール画素比較、表紙左半面 16px 空白分割・`会計責任者` ラベル拡張・ふりがな先頭補完、`その13` `支上の総括表`/`潮収書等→1015`・2D X非重複行統合・先行金額行ペアリング、`その2` 接頭辞一致修復（`5225406→52254064`）を実装。
  4. **[`testing/test_r7_pipeline.py`](file:///d:/dev/Giin/testing/test_r7_pipeline.py) / [`testing/test_base_db.py`](file:///d:/dev/Giin/testing/test_base_db.py)**: PDF容量/形式ノイズ除去、ダウンロード先正規化リネーム、Step C 各パーサー・ソルバーの単体テストを追加。
- **定量成果**: `quick20`（20件 / 228頁 / `484.61秒`）にて Drop 55 比 **`improved = 13` / `regressed = 0`**、Drop 54 比 **`improved = 64` / `regressed = 0`**。`form_02_summary` 5項目全一致 `90.0%`、`form_01_cover` 団体名一致 `100.0%`、`form_13` 支出総額一致 `65.0%`（`v_base_report_summary` 統合 `90.0%`）、`form_17` 有無確定 `96.1%`、`form_20` 検出 `100.0%`、未分類頁 `0.0%`。単体テスト 44/44 件・`run_test_suite.py`（Gate 1〜4）全合格。

### 【Drop 55】Track [DP-Base-DB-Architecture]: 構造的抽出精度改善 Step B（昇順様式解決・2Dグリッド・表紙ROI・`その17`画素判定・会計恒等式ソルバー）（2026-12-06）
- **主な変更対象**: `pipeline/base_db.py`, `pipeline/forms.py`, `pipeline/extractor.py`, `pipeline/db.py`, `run_batch.py`, `testing/test_base_db.py`, `Drops.md`
- **到達成果・定量数値（要約）**: 1. **5項目の構造的抽出・解決改修**: ①`resolve_report_page_forms` による論理報告書（複数分冊連結対応）の先頭=`その1`固定・後続誤上書き遮断・`その1〜20`単調昇順解決＋`その20`宣誓書添付リスト誤除外修正、②`src=text` 用 `_build_2d_text_grid_from_plumber_page` 2D座標グリッド化＆デジタルテキスト優先維持、③表紙 `その1` 左半面ラベル縦罫線分割ROI＋`(ふりがな)`位置補完、④`その17` OpenCVセル黒画素密度 `有`/`無` 判定、⑤`その2`/`その13` 複数金額候補＋`_solve_single_field` / `reconcile_son13_with_summary2`（`0`保護・`その2`支出総額アンカー保持）を実装。<br>2. **ベンチマーク実測 (`quick20`: 20件 / 228頁・`481.18秒` / `2.11秒/頁`、Drop 54 ベースライン比較)**: 退行ゲート **`improved = 51` チェック / `regressed = 0`** 合格。`form_02_summary` 5項目全一致率 **`25.0% → 85.0%`**（17/20；総務省 exact `0.0% → 80.0%`、総務省 manual `0.0% → 60.0%`、都道府県 `50.0% → 100.0%`）、項目別 `carry_over_prev 75.0%→85.0%` / `income_current_year 70.0%→95.0%` / `total_income 45.0%→90.0%` / `total_expense 65.0%→95.0%` / `carry_over_next 60.0%→90.0%`。`form_01_cover` 団体名一致 **`15.0% → 50.0%`**（NULL率 `60.0% → 5.0%`）、`form_13` 支出総額一致 **`40.0% → 60.0%`**、`form_17` 有無確定 **`25.8% → 50.2%`**、`form_20` 検出 **`5.0% → 85.0%`**、未分類頁率 **`18.0% → 0.9%`**。単体テスト 33/33 件・`run_test_suite.py`（Gate 1〜4）全合格。
- **背景・課題**: Drop 54 の自動採点ベンチマーク（`quick20`: 20件 / 228頁）において、`FORM20_NOT_DETECTED` (`95%`)、`UNCLASSIFIED_PAGES_PRESENT` (`95%`)、`FORM17_HAS_ASSET_UNDECIDED` (`65%`)、`FORM01_ORG_NAME_NULL` (`60%`)、`FORM13_GRAND_TOTAL_MISMATCH` (`60%`)、`FORM02_DIGIT_SCALE_OR_BORDER` (`45%`) の 6 項目が上位失敗要因として特定され、個別チューニングではなく文書構造・表座標・会計制約に基づく一括改善（Step B）が必要であった。
- **技術的変更内容**:
  1. **[`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py) / [`pipeline/db.py`](file:///d:/dev/Giin/pipeline/db.py) / [`run_batch.py`](file:///d:/dev/Giin/run_batch.py)**: `page_jobs` へ `detected_form_no` / `is_attachment` を非破壊追加し、分冊メタデータ解析（`（１／４）〔...〕`, `(その1) (PDF ...)`, `_1/_2` 識別および兵庫県 6 桁識別子 `(011025)` 保持）と `resolve_report_page_forms`（先頭頁=`その1` 固定・後続頁での表紙誤上書き禁止・`その1〜20` 単調昇順 DP・`15` 以降の `7→17` 補正・跨ページ明細継続伝播）を実装。
  2. **[`pipeline/extractor.py`](file:///d:/dev/Giin/pipeline/extractor.py)**: `その20` 宣誓書の添付書類チェックリスト内文言（「政治資金監査報告書」）による誤除外を解消し、テキスト埋め込み PDF 向け `_build_2d_text_grid_from_plumber_page`（X/Y 座標投影グリッド化＋デジタルテキスト保持）、表紙 `その1` 左半面の縦罫線（`label_div_x`）項目/値分割 ROI、および `その17` OpenCV セル黒画素密度判定（`_inspect_son17_asset_hints`）を実装。
  3. **[`pipeline/forms.py`](file:///d:/dev/Giin/pipeline/forms.py)**: `extract_row_amount_candidates` による複数金額候補生成（3桁区切り枠外桁切り捨て・二重線消去候補・分割セル枠線 `'1'`/`'11'`/`'111'`/`'○○○'`・収入区分小計和）と、`reconcile_son2_with_identities` / `reconcile_son13_with_summary2`（明示 `0` 非上書き・接尾辞桁欠落修復優先・タイ時非変更・`その2` 支出総額アンカー保持）、表紙 `(ふりがな)` 位置フォールバックを実装。
  4. **[`testing/test_base_db.py`](file:///d:/dev/Giin/testing/test_base_db.py)**: 分冊連結＆昇順シーケンス・`その20` 非除外・複数候補恒等式ソルバー・`その17` 画素判定・`0` 非上書き＆`その13` アンカー保護の各単体テストを追加（計 14 件合格）。
- **定量成果**: `quick20`（20件 / 228頁 / `481.18秒`）にて Drop 54 ベースライン比 **`improved = 51` チェック / `regressed = 0`** で退行ゲート合格。`form_02_summary` 5項目全一致 `25.0% → 85.0%`、`form_01_cover` 団体名一致 `15.0% → 50.0%`（NULL率 `60.0% → 5.0%`）、`form_13` 支出総額一致 `40.0% → 60.0%`、`form_17` 有無確定率 `25.8% → 50.2%`、`form_20` 検出率 `5.0% → 85.0%`、未分類頁率 `18.0% → 0.9%`。`testing/run_test_suite.py`（Gate 1〜4）全合格。

### 【Drop 54】Track [Political-Funds-OCR-Quality]: 既存R7検算確定データ（693件）活用 自動採点ベンチマーク＆パレート分析・退行検知ハーネス (`CR-OQ-10`)（2026-12-06）
- **主な変更対象**: `scripts/eval_base_db_benchmark.py` (新規), `testing/test_eval_benchmark.py` (新規), `Drops.md`
- **到達成果・定量数値**: 1. **自動採点・層化抽出・退行検知CLI実装 (`scripts/eval_base_db_benchmark.py`)**: `data/political_funds_public.db`（R7 確定済 `693`件：総務省 `exact` `338`件・`manual_verified` `136`件・都道府県 `219`件［36都道府県］）および `index_meta.json` を正解ラベルとし、シード固定の層化プリセット（`quick20` / `standard60` / `all`）、`--pages-mode {all,core}`、`--reuse-base-db`、失敗要因パレート順位表、および `--compare` / `--fail-on-regression` 退行検知ゲートを実装。<br>2. **Drop 53時点ベースライン実測 (`quick20`: 20件 / 228頁・398.38秒・1.747秒/頁)**: `form_02_summary` 5項目全一致率 **`25.0%`**（5/20；総務省 `0/10`, 都道府県 `5/10`）、項目別一致率は `carry_over_prev 75.0%` / `income_current_year 70.0%` / `total_income 45.0%` / `total_expense 65.0%` / `carry_over_next 60.0%`。`form_01_cover` 団体名一致 **`15.0%`**（NULL率 `60.0%`）、`form_13` 支出総額一致 **`40.0%`**、`form_17` 有無確定 **`25.8%`**、`form_20` 検出 **`5.0%`**、未分類頁率 **`18.0%`**。パレート上位原因は `FORM20_NOT_DETECTED` (`95%`)、`UNCLASSIFIED_PAGES_PRESENT` (`95%`)、`FORM17_HAS_ASSET_UNDECIDED` (`65%`)、`FORM01_ORG_NAME_NULL` (`60%`)、`FORM13_GRAND_TOTAL_MISMATCH` (`60%`)、`FORM02_DIGIT_SCALE_OR_BORDER` (`45%`) であることを定量特定。`test_eval_benchmark.py`（2/2）・`run_test_suite.py`（Gate 1〜4）全合格。

### 【Drop 53】Track [DP-Base-DB-Architecture]: 全22様式 基本DB実装（`NULL`/`0`厳密区別）・2行ヘッダCSV出力・抽出精度是正（2026-12-06）
- **主な変更対象**: `pipeline/base_db.py` (新規), `pipeline/forms.py`, `pipeline/extractor.py`, `pipeline/ov_backend.py`, `pipeline/db.py`, `run_batch.py`, `testing/test_base_db.py` (新規), `docs/base_db_table_definitions.md`, `AGENTS.md`, `Drops.md`
- **到達成果・定量数値（要約）**: 1. **基本DB 28テーブル＋ビュー＋2行ヘッダCSV実装 (`pipeline/base_db.py`)**: `base_reports`〜`form_1016_transfer_purpose` 全28テーブルと `v_base_report_summary`、`sync_batch_db_to_base_db`、および `AGENTS.md` 第6章準拠の2行ヘッダ（1行目物理名・2行目日本語論理名・UTF-8 BOM・SQL `NULL`→`"NULL"`文字列/`0`→`"0"`・0件テーブルもヘッダ出力）`export_base_db_to_csv` を実装し、`run_batch.py` へ `--base-db-path`/`--export-base-csv-dir` を統合。<br>2. **表紙 (`その1`)・総括表 (`その2`/`その13`)・資産 (`その17`)・明細 (`その7`等) & 横書きLTR固定/多桁ゼロ検知・検算是正**: `PARSEQ.preprocess` の縦書き90度左回転（`h > w * 0.8` による「木下→下木」転倒・`8`→`00`誤読）を `_preprocess_horizontal_ltr()` / `OpenVinoParseqRecognizer.preprocess()` で横書き左→右（LTR）に固定し、`join_split_amount_cells()` / `is_suspicious_multi_zero_cells()` により単一 `'0'` のみを `0` 許容・`'00'`/`'000'` 連続ゼロを `NULL` 拒否＋`SUSPICIOUS_MULTI_ZERO_AMOUNT` 検知・`validate_form02_consistency()` / `validate_form13_consistency()` による寄附小計/合計・支出小計/合計の不整合検知を実装。表紙左半面OCR・団体区分/活動区域（`同一の都道府県の区域内`）/資金管理/国会議員関係 `0/1` フラグ化、カンマ付き完全数値と備考 `0` の分離、先行 `1 1 1` 枠線ノイズ・円枠後続トークン・行番号氏名混入・監査報告書除外も完備し、`test_base_db.py`（9/9）・`run_test_suite.py`（Gate 1〜4）全合格。
- **背景・課題**: 実PDF検証により、①`form_01_cover` 左半面（所在地・代表者・会計責任者・事務担当者）の表検出漏れおよび活動区域 OCR 誤読（「一の都道府県の区域内」）とチェックボックス多値保持、②`その2` の党費/会費 `0`・納入員数 `0`・`〇` の欠落、③`その7` 1行目ドロップ・行番号の氏名混入・空枠 `1 1 1` ノイズ、④`その17` 有無マークの誤金額化・`政治資金監査報告書` の `16号様式` 誤分類、⑤未検知 `NULL` と原本 `0` の明確区別および2行ヘッダCSV出力対応が必要となった。
- **技術的変更内容**:
  1. **[`pipeline/base_db.py`](file:///d:/dev/Giin/pipeline/base_db.py) 新設 & [`run_batch.py`](file:///d:/dev/Giin/run_batch.py) 統合**: 全28テーブル＋`v_base_report_summary` を `DEFAULT NULL` 基準で生成し、`sync_batch_db_to_base_db` と 2行ヘッダ＋`"NULL"`/`"0"` 明示 CSV エクスポート（`export_base_db_to_csv`）を実装。
  2. **[`pipeline/forms.py`](file:///d:/dev/Giin/pipeline/forms.py) / [`pipeline/extractor.py`](file:///d:/dev/Giin/pipeline/extractor.py) / [`pipeline/db.py`](file:///d:/dev/Giin/pipeline/db.py) 改修**: 表紙左半面オープンレイアウト用水平/垂直罫線除去バンド分割・`0/1/NULL` チェックボックス正規化・`allow_zero=True` & 先行 `1 1 1` / 円枠後続/小数点アートファクト除外・`その17`/`その20` 構造化抽出・付随監査報告書除外を実装。
  3. **検証結果**: `testing/test_base_db.py`（7/7）・`testing/run_test_suite.py`（Gate 1〜4）全合格、および実PDF 2件（`2025_総務省_新時代政策研究会(髙市 早苗).pdf` 161p・`2025_奈良県_高市早苗連合後援会.pdf` 9p）での29 CSV 出力を検証完了。

### 【Drop 52】`[GI]` SNSシェア対応（URLパラメータ直リンク共有・OGP/Twitter Card・Cloudflare Pages Functions 動的OGP・フッター相互送客導線）（2026-12-06）
- **主な変更対象**: `index.html`, `app.js`, `style.css`, `scripts/generate_ogp_image.py` (新規), `ogp.png` (新規), `functions/_middleware.js` (新規), `testing/test_render_runtime.js`, `testing/test_ogp_middleware.js` (新規), `testing/run_test_suite.py`, `Drops.md`
- **到達成果・定量数値**: 1. **URLパラメータ双方向同期・初期復元 & コピーUI**: タブ（`tab`）・議員/寄附者詳細モーダル（`member`, `donor`）・議員一覧フィルタ/ソート（`house`, `gender`, `party`, `birthplace`, `school`, `fy`, `sort`, `dir`）・サマリーグラフ/寄附者分析・逆引きパラメータのリアルタイム `history.replaceState` 同期（`file://` 安全ガード付）、初期表示・`popstate` 復元、動的 `document.title` 更新、ヘッダー・モーダル内「URLをコピー」ボタン（`#share-url-btn`, `.modal-share-btn`）＋トースト通知（`#share-toast`）を実装。<br>2. **OGP / Twitter Card & 静的/動的OGP**: `index.html` へ `summary_large_image` 等メタタグを設定し、`generate_ogp_image.py` により 1200×630px 静的画像 `ogp.png` を生成。Cloudflare Pages 向け軽量 `HTMLRewriter` ミドルウェア `functions/_middleware.js`（外部依存・フォントバンドルなし）で SNS クローラアクセス時の `title` / `og:title` / `og:description` / `og:url` / `twitter:*` 動的書き換えを実装。<br>3. **制作者・姉妹ツールフッター導線**: `#site-footer` へ `m03k0103`（GitHub）および `PMHub`・`World Blocs` 導線を追加（Light/Dark 両テーマ対応）。`test_render_runtime.js`・`test_ogp_middleware.js`・`run_test_suite.py`（Gate 1〜4）全合格。

### 【Drop 51】Track [DP-Base-DB-Architecture]: 全22様式 基本DBテーブル定義書 & 基本DB→統合マスターDB変換アーキテクチャ設計（2026-12-06）
- **主な変更対象**: `docs/base_db_table_definitions.md` (新規), `docs/pipeline_db_table_definitions.md`, `Drops.md`
- **到達成果・定量数値（要約）**: 1. **全22様式 基本DB定義策定**: `Template/総務省.xlsx`（22シート）・`Template/都道府県.xlsx`（21シート）および `pipeline/form_specs.json` に基づき、共通管理6テーブル（複数年度・分冊PDF・訂正/解散対応の論理親 `base_reports`［`report_uid`］・`pdf_files`・`page_jobs`・`entities`・`entity_id_aliases`・`entity_sequences`）＋様式別22テーブル（`form_01_cover`〜`form_20_oath`, `form_1015_no_receipt_expenses`, `form_1016_transfer_purpose`）、共通メタ10列（`report_uid` 主連結＋`file_id`/`job_id` 物理証跡）・`row_kind` 二重計上防止・名寄せ8列の完全定義とER図を策定。<br>2. **差分吸収・ETLマッピング定義**: 総務省 `その2（全国）`＋`その13` vs 都道府県 `その2都` の差分および分冊完遂チェックを統合ビュー `v_base_report_summary` で吸収し、下流統合マスターDB 11テーブル＋分析ビューへのカラム単位抜粋・集計・`is_other_aggregate` 補完・二層個人情報除外仕様を明文化。
- **背景・課題**: 現行の汎用バッチ抽出 DB（`extracted_rows`：22列縦持ち）では、表紙（`その1`）の政治団体区分・活動区域・資金管理団体/国会議員関係政治団体区分・事務担当者情報、総括表（`その2`・`その13`）の収支細目、寄附・パーティーあっせん期間（`その8`・`その12`）、特定パーティー支払者数・開催場所（`その10`）、資産・不動産利用現況（`その17`〜`その19`）、宣誓書・添付確認（`その20`）、`15号様式`・`16号様式` の固有項目をそのまま保持できず、下流統合マスターDBとの責務境界の設計明文化が必要であった。
- **技術的変更内容**:
  1. **[`docs/base_db_table_definitions.md`](file:///d:/dev/Giin/docs/base_db_table_definitions.md) 新設**:
     - `PDF → Pipeline → 基本DB (data/private/political_funds_base.db) → 抜粋・集計・名寄せ・検算 ETL → 統合マスターDB（非公開/公開二層） → Giin / FundMesh` の全体アーキテクチャと各層の機微情報ポリシーを定義。
     - 共通管理・名寄せ基盤 6 テーブル（`base_reports`［`report_uid` 主連結］, `pdf_files`［`part_no`/`total_parts` 分冊対応］, `page_jobs`, `entities`, `entity_id_aliases`, `entity_sequences`）および全 22 様式テーブル（`form_01_cover`〜`form_20_oath`, `form_1015_no_receipt_expenses`, `form_1016_transfer_purpose`）の共通メタ 10 列・全固有列・制約・インデックス・ER図を策定（複数年度蓄積・1年度N分冊・訂正/解散・`row_kind` による小計/合計/その他一括の分離＋原票 `*_raw` 非破壊保持）。
     - 総務省（`その2（全国）`＋`その3〜6`＋`その13`）と都道府県（`その2都` 左右2カラム並列）の差異および分冊完遂チェックを統合する `v_base_report_summary` ビュー SQL、会計恒等式・年次連続性検算・`is_other_aggregate = 1` 補完算出式、統合マスター DB 11 テーブル＋分析ビューへの `report_uid` / `is_active = 1` 単位マッピング・個人情報物理除外仕様を定義。
  2. **[`docs/pipeline_db_table_definitions.md`](file:///d:/dev/Giin/docs/pipeline_db_table_definitions.md)・[`Drops.md`](file:///d:/dev/Giin/Drops.md) 連携更新**: 現行抽出 DB と次期基本DBの関係注記および `Track [DP-Base-DB-Architecture]`（`CR-BD-01`〜`03`）を追加。

### 【Drop 50】Track [Repo-Three-Way-Split]: `FundMesh/AGENTS.md` 新設 & `export_from_giin.py` の `GIIN_DIR` 疎結合化 (`CR-RS-01`)（2026-12-06）
- **主な変更対象**: `FundMesh/AGENTS.md` (新規), `FundMesh/scripts/export_from_giin.py`, `FundMesh/scripts/test_export_from_giin.py`, `FundMesh/README.md`, `Drops.md`
- **到達成果・定量数値**: 1. **リポジトリ間契約の明文化**: `D:\dev\FundMesh\AGENTS.md` を新設し、`D:\dev\Giin\Drops.md` を親マスター文書とする運用および `Giin` からの片方向 2 ファイル参照契約（`data/political_funds_public.db`, `party_colors.js`）を明文化。<br>2. **`GIIN_DIR` 環境変数・CLI 引数対応**: `export_from_giin.py` へ `resolve_giin_dir()` / `resolve_giin_paths()` および `--giin-dir` / `--palette` 引数を追加し、ハードコードされていた `D:\dev\Giin` 絶対パスを「引数 → `GIIN_DIR` → 兄弟フォルダ `../Giin`」の動的解決へ変更。`test_export_from_giin.py`（8/8）・`npm test`・`npm run build` 全合格。
- **補足**: 完了済 CR 記録: `CR-RS-01`（`FundMesh/AGENTS.md` 新設 & `export_from_giin.py` の `GIIN_DIR` 対応）。

### 【Drop 49】Track [Political-Funds-OCR-Quality]: OCR高精度化（小計統一・外周罫線除去・列別制約）＋FundMeshクレンジング＋ABR＋国税庁586万件ローカル索引・13桁統合ID 本番統合 (`CR-OQ-01`, `02`, `04`)（2026-12-06）
- **主な変更対象**: `pipeline/extractor.py`, `pipeline/forms.py`, `pipeline/db.py`, `pipeline/column_constraints.py` (新規), `pipeline/postprocess.py` (新規), `pipeline/cleansing/` (新規一式), `pipeline/entity_id/` (新規一式), `political_funds_db.py`, `run_batch.py`, `testing/test_cleansing.py`, `testing/test_entity_id.py`, `testing/test_abr_and_nta_api.py`, `testing/test_pipeline_integration.py`
- **到達成果・定量数値**: 1. **OCR前段高精度化 & 列別語彙制約 (`CR-OQ-04`)**: スキャナゴミ除去・外周切り残り罫線白塗り・日付列以降の固定位置マッピングにより「矢作 彰」職業誤読 (`0` → `会社役員`) を解消し、`(小計)`・ページ跨ぎ同一人物グループ統一を実装。さらに `PARSEQ` ONNX出力ロジットへの列別語彙マスク (`amount`/`date`/`occupation`、追加遅延 `+0.47ms/セル`、希少職業安全弁付) を本番統合。<br>2. **FundMeshクレンジング & ABRジオコーダー (`CR-OQ-01`)**: `raw_text` 非破壊のまま住所（郵便番号分離・番地のみ漢数字/ハイフン変換）・氏名（法人格統一・異体字 `entity_key`）・職業（編集距離1一意補正・ページ/表境界引継ぎガード）・同一報告書横断異常値検知を実装。`AbrGeocoderResolver`（SQLiteキャッシュ＋サーキットブレーカ付自動フォールバック）を統合。<br>3. **国税庁586万件ローカル索引 & 13桁統合ID (`CR-OQ-02`)**: `00_zenkoku_all_20261130.zip` より最新 **5,860,838件** をストリーミング索引化（`77.97s`）し、法人番号（13桁）・非法人政治団体 (`D`)・未特定法人 (`U`)・国会議員 (`M`)・個人 (`P`) の5系統13桁IDおよび昇格エイリアス管理を `extracted_rows` / 二層DBへ統合。実PDF 25ページ検証（**98.15s / 3.93秒/p**）で主要寄附者全件の `P` ID 名寄せ・職業統一を確認し、`pytest`（**17/17**）・`run_test_suite.py`（Gate 1〜4）全合格。

### 【Drop 48】Track [Political-Funds-OCR-Quality]: 本番パイプライン ハイブリッド NPU 統合（`CR-OQ-07`）& Phase 1/2 NPU PoC（`CR-OQ-05`/`06`）（2026-12-05）
- **主な変更対象**: `pipeline/ov_backend.py` (新規), `pipeline/extractor.py`, `run_batch.py`, `requirements.txt`, `testing/test_pipeline_batch.py`, `scripts/poc_npu_ocr_bench.py`, `scripts/poc_npu_embedding_bench.py`
- **到達成果・定量数値**: 1. **本番ハイブリッド NPU 統合 (`CR-OQ-07`)**: `OpenVinoDeimDetector` (`CPU`, 静的 `N=1`) ＋ `OpenVinoParseqRecognizer` (`NPU`, `.ov_cache/ndlocr_npu` 永続キャッシュ) を実装し、`NdlOcrEngine` / `run_batch.py` の `--device {auto,npu,cpu}`（デフォルト `auto`：NPU 不可時は ORT CPU へ自動フォールバック）を統合。実 PDF `001010_0026.pdf`（`--limit 3`）で `cpu` (`16.292s`) vs `npu` (`8.187s` = **1.99x**) / `auto` (`8.045s`) 全 **35/35 行 100% 一致**、`test_pipeline_batch.py`（**17/17**）および `run_test_suite.py`（Gate 1〜4）全合格。<br>2. **Phase 1/2 NPU PoC (`CR-OQ-05`/`06`)**: OCR 単体ベンチマーク（12頁/465行クロップ）で `ov_npu` ハイブリッドが **3.01x**（`12.227s`・`58.9 pages/min`・システムCPU `7.1%`・完全一致 `100.0%`）を達成。Embedding 検証（`multilingual-e5-small` 10,000件）で `ov_npu_b16` `37.652s`（**1.55x**・CPU `0.2%`）・`ov_gpu_b16` `18.810s`（**3.11x**）を確認しつつ、汎用 Embedding 単体自動名寄せは偽陽性のため不適（候補検索限定）と判定。

### 【Drop 47】リポジトリ棚卸・不要資材/デッドコード削除・`storage.py` 修正・統合テスト網羅性強化（2026-12-05）
- **主な変更対象**: `style.css`, `storage.py`, `political_funds_db.py`, `scraper.py`, `extract_expenses.py`, `extract_expense_grants.py`, `pipeline/extractor.py`, `test_wiki_client.py`, `testing/test_storage.py` (新規), `testing/test_charts_and_date.js` (統合), `testing/run_test_suite.py`, `requirements.txt`, `AGENTS.md`
- **到達成果・定量数値**: 1. **不要資材削除**: 旧 Colab/単発スクリプト 3件（`political_funds_colab_pipeline.py`, `generate_download_list.py`, `fetch_yamanashi.py`）、`scratch/` 一式（19件）、`data/private/` 検証用一時ファイル 8件（別プロセス使用中 3件は除外）を削除。<br>2. **デッドコード整理・潜在バグ修正**: `style.css` 未使用クラス 2件削除、`political_funds_db.py` 旧バックフィル関数 3件（約180行）削除、各ファイルの未使用インポート/定数削除、`storage.py` の `import sys` 欠落バグ修正および `os.replace()` リトライ追加。<br>3. **テスト・設定・ドキュメント整理**: JS チャート/日付テスト 4ファイルをソート順アサーション付の `test_charts_and_date.js` へ統合、`test_storage.py` 新設、`test_wiki_client.py` のライブ通信テストを環境変数オプトイン分離、`run_test_suite.py` の Gate 2 を全 `.py` 構文検査＋全単体テスト（`.venv` 経由 `test_pipeline_batch.py` 含む）へ拡張。`requirements.txt` および `AGENTS.md`（旧 `manualLock` 記述撤去）を最新化。

### 【Drop 46】Track [Political-Funds-OCR-Quality]: 商用OSS SQLite WAL レジューム対応 政治資金PDF抽出パイプライン (`CR-OQ-03`)（2026-12-05）
- **主な変更対象**: `pipeline/db.py` (新規), `pipeline/extractor.py` (新規), `pipeline/validator.py` (新規), `run_batch.py` (新規), `testing/test_pipeline_batch.py` (新規)
- **到達成果・定量数値**: Windows ローカル環境で数千ページ規模を安全処理できるよう、`pypdfium2` / `pdfplumber` / `opencv-python-headless` / `ndlocr-lite` (v2.0 CPU) / `pandas` / `sqlite3` WAL（GPL/AGPL 完全排除）によるページ単位抽出・検算パイプラインを構築。起動時ゾンビジョブ回収（`processing`→`pending`）、1ページ原子的コミット（`DELETE→INSERT→done`）、`Ctrl+C` Graceful Shutdown、`SetThreadExecutionState(0x80000002)` スリープ抑止、`PdfDocument` キャッシュ、HSV赤色訂正印検知、部分和検算（状態数ガード付）を実装。`test_pipeline_batch.py`（実スキャンPDF中断→再開・部分和検算・`--retry-errors`/`--retry-review` 含む **7/7 合格**）、実PDF `001010_0026.pdf`（`--limit 2` で41行抽出）、および `testing/run_test_suite.py`（Gate 1〜4＋21テスト）全合格。

### 【Drop 45】Track [FM-Public-Launch]: FundMesh ローカル実名／公開全匿名分離・3列政党縦レーン・重なり回避・支出区分UI (`CR-FM-01`〜`05`)（2026-12-05）
- **主な変更対象**: `FundMesh/scripts/export_from_giin.py`, `FundMesh/scripts/seed_d1.py`, `FundMesh/scripts/test_export_from_giin.py`, `FundMesh/package.json`, `FundMesh/src/App.tsx`, `FundMesh/src/components/`
- **到達成果・定量数値**: 1. **ローカル/公開DB分離 & 誤投入防止**: `export_from_giin.py` へ `--target {local, public}` を導入し、`local` は全個人実名（ローカルD1 `individual` `70,732件` 全件実名確認済）、`public` は100万円以上寄附者・支出先個人を含め全個人匿名化（非匿名 `0件` 確認済）。`seed_d1.py --remote` に `manifest.json` 検証ガードを実装しローカルバッチ誤投入を拒否。<br>2. **3列配置・政党縦レーン・重なり回避・UI**: 左（資金提供者）・中（政党・議員・外部含む全政治団体・両面法人）・右（支出先）の3列配置、11党＋その他縦レーン、$O(N)$ 空間ハッシュグリッド重なり解消、多重エッジ用 `MultiDirectedGraph` 化、支出区分フィルタ・詳細内訳・ポリシー表示を実装（凡例「外部政治団体」削除済）。ローカル D1（`106,569` ノード / `123,331` エッジ）投入、実ブラウザ `http://localhost:8012`（コンソールエラー0件）、Python `6/6`・Vitest `2/2`・`npm run build` 全合格。

### 【Drop 44】Track [DP-Expense-And-Prefecture] Phase 1: R7 全支出明細（経常経費＋政治活動費）4並列OCR抽出 & 公開DB統合 (`CR-DP-01`〜`03`)（2026-12-04）
- **主な変更対象**: `extract_expenses.py`, `political_funds_db.py`, `testing/test_extract_expenses.py`, `testing/test_political_funds_db.py`, `data/political_funds_public.db`
- **到達成果・定量数値**: `(その14)` 経常経費明細および `(その15)` 政治活動費全費目の抽出・検算を `--workers 4` 並列OCR・レポートキャッシュ対応で実装し、総務省 R7 全件（`67,246件`）および都道府県優先対象 `7,146件`（`125,205件`）を完了・集約補完。公開用 DB `data/political_funds_public.db`（`84.71 MB`：`organizations: 12,217`, `organization_party_links: 8,868`, `reports: 12,636`, `donors: 11,039`, `income_details: 24,431`, `expense_details: 192,451`, `payee_address` 非存在確認済）へ同期・push (`c2b5720`)。単体テスト25件および `testing/run_test_suite.py`（Gate 1〜4）全合格。
- **補足**: 完了済 CR 記録: `CR-DP-01`（全支出明細抽出 R7最優先）、`CR-DP-02`（支出先名寄せ・統合ビュー）、`CR-DP-03`（都道府県主要団体 Phase 1）。

### 【Drop 43】`[GI]` / `[FM]` 政党別カラーパレット一元管理（`party_colors.js` 1箇所定義）＆視認性向上アップデート（2026-12-05）
- **主な変更対象**: `party_colors.js` (新規), `index.html`, `app.js`, `political_funds_db.py`, `testing/test_render_runtime.js`, `data/political_funds_public.db`, `FundMesh/scripts/export_from_giin.py`, `Drops.md`
- **到達成果・定量数値**: 従来 `Giin/app.js`・`Giin/political_funds_db.py`・`FundMesh/scripts/export_from_giin.py` の3箇所に重複定義されていた政党カラーを [`party_colors.js`](file:///D:/dev/Giin/party_colors.js)（`window.PARTY_COLOR_MAP`）の1箇所へ統合し、Giin（フロントエンド・SQLite DB `parties.color_hex`）および FundMesh のすべてがそこから自動引き継ぎする構成へ統一。13政党（自民 `#D32F2F`、維新 `#6FBA2C`、国民 `#FBC02D`、公明 `#F48FB1`、立憲 `#1565C0`、参政 `#EF6C00`、民主改革の会 `#5C6BC0`、チームみらい `#00BFA5`、共産 `#8E24AA`、いのち `#D81B60`、社民 `#29B6F6`、日本保守党 `#1A237E`、中道改革連合 `#607D8B`）へ更新。`test_render_runtime.js`（全13政党カラー検証）、`run_test_suite.py`（Gate 1〜4）、`test_political_funds_db.py`（8件）、FundMesh `test_export_from_giin.py`（6件）・`npm test`・`npm run build` 全合格。

### 【Drop 42】Track [Donor-Analytics-And-Privacy-DB]: `v_organization_party_politician_links` 重複排除・関係別分離（1:N / 1:N:N）（2026-12-03）
- **主な変更対象**: `political_funds_db.py`, `testing/test_political_funds_db.py`, `data/political_funds_public.db`, `data/csv/organization_party_links.csv`, `data/csv/v_organization_party_politician_links.csv`, `Drops.md`
- **到達成果・定量数値**: `organization_party_links` から `fiscal_year` を撤去して `UNIQUE (org_id, party_id)` 化（`party_link_fiscal_year` 列削除）。`v_organization_party_politician_links` を①`org_party`（`政治団体:政党 = 1:N`・国会議員 `NULL`）、②`org_politician`（`政治団体:国会議員:政党 = 1:N:N`・国会議員と政党 1:1・`GROUP BY org_id, politician_id`）、③`unlinked`（未紐づけ団体）の3系統 `UNION ALL` へ再設計し重複を完全に排除（非公開DB重複 **0件**）。公開CSV `v_organization_party_politician_links.csv` は `2,866行 → 1,555行`（`org_party: 228`, `org_politician: 1,324`, `unlinked: 3`）、非公開CSVは `53,903行`、公開・非公開全18CSVをスキップなしで出力。単体テスト57件・Gate 1〜4 全合格。

### 【Drop 41】Track [Donor-Analytics-And-Privacy-DB]: 政治団体×政党×国会議員 統合ビュー（`v_organization_party_politician_links`）& CSV出力（2026-12-03）
- **主な変更対象**: `political_funds_db.py`, `testing/test_political_funds_db.py`, `data/political_funds_public.db`, `data/csv/v_organization_party_politician_links.csv`, `Drops.md`
- **到達成果・定量数値**: 政党・国会議員が未紐づけの政治団体も含めて一望できる統合ビュー `v_organization_party_politician_links`（`organizations` を起点に `organization_party_links`/`parties`・`organization_politician_links`/`politicians` を `LEFT JOIN`）を追加。`data/csv/v_organization_party_politician_links.csv`（2,866行・公開全18ファイル完全出力）およびローカル全件 `data/private/csv/v_organization_party_politician_links.csv`（55,214行・うち未紐づけ43,683行含む）を生成。単体テスト57件・Gate 1〜4 全合格。

### 【Drop 40】Track [Donor-Analytics-And-Privacy-DB]: 政党マスタ（`parties`）& 政治団体×政党 紐づけ管理テーブル（`organization_party_links`）新設（2026-12-03）
- **主な変更対象**: `political_funds_db.py`, `testing/test_political_funds_db.py`, `data/political_funds_public.db`, `data/csv/parties.csv`, `data/csv/organization_party_links.csv`, `Drops.md`
- **到達成果・定量数値**: 従来存在しなかった「政治団体 ↔ 政党」の紐づけ管理用テーブルとして、`parties`（政党マスタ・公式名・公式HEXカラー保持）および `organization_party_links`（`org_id`, `party_id`, `fiscal_year`, `link_source`, `confidence`, `matched_rule`, `is_verified`）を新設。`sync_organization_party_links()` により①議員紐づけ経由（`politician_link`: 1,713件）、②団体カテゴリ表記（`org_category`: 712件）、③団体名キーワード（`org_name_match`: 8,184件）の3段階で自動紐づけし（`manual`/`is_verified` 保護付）、非公開DBへ **10,609件**、公開DBへ **1,941件**（`parties: 15`）および `data/csv/`（`parties.csv` / `organization_party_links.csv`）を出力。単体テスト57件・Gate 1〜4 全合格。

### 【Drop 39】Track [Donor-Analytics-And-Privacy-DB]: 政治資金 寄附者分析 人数ベース／金額ベース切替 & デフォルト政党色分け設定（2026-12-03）
- **主な変更対象**: `index.html`, `app.js`, `style.css`, `testing/test_render_runtime.js`, `Drops.md`
- **到達成果・定量数値**: `#donor-analytics-section` へ集計基準切替 `#donor-metric-mode`（`count`: 人数ベース（寄附者数） / `amount`: 金額ベース（寄附総額））を追加し、`#donor-party-color-mode` のデフォルトを `color`（あり（政党別色分け））へ変更。`computeDonorAnalytics()`・`renderDonorRatioChart()`・`computeDonorPartyComparison()` が人数比と金額比（`amountByParty` / `partyOrderByAmount` / `amountRatio`）の両方を算出・描画し、`.donor-bar-chart .bar-row` 右値欄を `185px` + `white-space: nowrap` へ拡張して `1,047,053,752円 (55.7%)` 等を1行表示化。下段政党比較カードも `（人数比）` / `（金額比）` に連動。`Gate 1〜4` 全合格および実ブラウザ（Light / Dark 両テーマ・折り返し/見切れ/重なり 0件・コンソールエラー 0件）を検証完了。

### 【Drop 38】Track [Donor-Analytics-And-Privacy-DB]: 政治資金 寄附者分析 政党別色分け表示トグル（公式政党カラー適用）（2026-12-03）
- **主な変更対象**: `index.html`, `app.js`, `style.css`, `testing/test_render_runtime.js`, `Drops.md`
- **到達成果・定量数値**: `#donor-analytics-section` へ `#donor-party-color-mode`（`なし（単色）` / `あり（政党別色分け）`）および `#donor-party-color-legend` を新設。`computeDonorAnalytics()` へ寄附者単位の主寄附政党別内訳（`byParty`）・`partyOrder` を追加し、ユーザー指定の公式政党 HEX パレット（`自民: #3CA324`, `維新: #6FBA2C`, `国民: #F8BC00`, `公明: #F55881`, `立憲: #004098`, `参政: #D85D0F`, `民主改革の会: #1FACE0`, `みらい: #66FFCC`, `共産: #DB001C`, `いのち/れいわ: #E4027E`, `社民: #01A8EC`, `保守: #0A82DC`, `中道: #0073BD`）を `PARTY_COLOR_MAP` に定義。職業別/都道府県別スタック色分け棒グラフ（`background-image: none` で単色グラデーション上書き解消）と下段政党比較カードの上辺アクセント・ドット・ミニバー色を連動させ、`Gate 1〜4` 全合格および実ブラウザ（Light / Dark 両テーマ・11政党カード・職業106/都道府県141セグメント・コンソールエラー 0件）を検証完了。

### 【Drop 37】Track [Donor-Analytics-And-Privacy-DB]: 政治資金 寄附者分析の政党（会派）別 横並び傾向比較ビュー追加（2026-12-03）
- **主な変更対象**: `index.html`, `app.js`, `style.css`, `testing/test_render_runtime.js`, `Drops.md`
- **到達成果・定量数値**: `#donor-analytics-section` 下部へ `#donor-party-comparison-wrap`（政党別横並び比較カードグリッド）を新設。`computeDonorPartyComparison()` により全11政党・会派の「寄附総額・寄附者数・平均額」「寄附者区分構成スタックバー（個人／法人その他の団体／政治団体）」「主な職業（上位3）」「主な都道府県（上位3）」を集計し、並び順切替（寄附総額／寄附者数／平均寄附額／個人寄附比率）および政党名クリックによる上段グラフ連動ドリルダウンを実装（`BAN-09`/`BAN-10` 準拠）。実ブラウザ検証で判明したカード内金額桁あふれ・重なりを2段メトリクスグリッド（上段全幅: 寄附総額 / 下段2列: 寄附者数・平均額）へ改修し、Light / Dark 両テーマ 11/11 カードで重なり 0件・コンソールエラー 0件、および `Gate 1〜4` 全合格を確認。

### 【Drop 36】Track [Donor-Analytics-And-Privacy-DB]: `(その7)` OCR列境界キャリブレーション是正・法人類似度クラスタリング統合 & `office_address`/全CSV再出力（2026-12-03）
- **主な変更対象**: `extract_seijishikin_donors.py`, `donor_name_normalizer.py`, `political_funds_db.py`, `parsers.py`, `testing/test_donor_name_normalizer.py`, `testing/test_extract_donors.py`, `testing/test_political_funds_db.py`, `data/political_funds_public.db`, `seijishikin_donors.js`, `data/csv/`
- **到達成果・定量数値**: 1. **WinRT OCR 1文字トークン列校正 & 差替判定ガード**: `_calibrate_son7_columns()` にて1文字分割見出し（`'住'`+`'所'`, `'職'`+`'業'`, `'備'`+`'考'`, `y<=0.218` の `'都'`+`'道'/'府'/'県'`）を検出するよう修正し、都道府県欠落と職業先頭文字の住所混入を解消。`deduplicate_amended_son7_pages()` へ名称文字集合一致率（`>=40%`）ガードを追加し、毎月定額引落寄附の誤削除（+2,708件）を復元（全534件再パースで `income_details = 24,431` 件）。`CITY_TO_PREF`（多摩・神奈川主要市）も拡充。<br>2. **法人・政治団体の複合類似度クラスタリング & `office_address` 出力**: `cluster_and_merge_donors_by_similarity()`（Union-Find 異県ブリッジ防止＆汎用欠損名ガード付）で `409` クラスタ統合・重複 `1,142` 件削減（異県マージ 0件）。公開DB/CSVへ法人・政治団体のみの `office_address`（個人は空文字非公開維持）を追加し、`data/csv/` 全15ファイル・`data/private/csv/` 全15ファイルを更新。単体テスト56件・Gate 1〜4 全合格。

### 【Drop 35】Track [Donor-Analytics-And-Privacy-DB]: 収支報告書 表紙「(その1)」OCR による政治団体マスタ 7 区分判定・登録（2026-12-02）
- **主な変更対象**: `classify_org_categories.py`, `political_funds_db.py`, `testing/test_classify_org_categories.py`, `data/political_funds_public.db`, `Drops.md`
- **到達成果・定量数値**: 1. **表紙 `(その1)` 7区分判定パイプライン (`classify_org_categories.py`)**: 収支報告書表紙を `1800px` で WinRT 描画・OCR し、チェックボックス記号（`■`/`☑`/`回`/`ロ` 欠落検出）＋ Pillow チェックボックス内黒画素密度（相対比較）＋ X 空白/チェック記号による 2 段サブカラム分離を組み合わせ、指定 7 区分（`政党` / `政党の支部` / `政治資金団体` / `政治資金規正法第18条の2第1項の規定による政治団体` / `資金管理団体` / `国会議員関係政治団体` / `その他の政治団体`）を判定する仕組みを構築。<br>2. **マスタ一括登録 (`update_organization_categories`) & 実績**: 総務省 R7 全 **2,791 団体** を判定・登録（`政党: 21`, `政党の支部: 124`, `政治資金団体: 41`, `政治資金規正法第18条の2第1項の規定による政治団体: 375`, `資金管理団体: 492`, `国会議員関係政治団体: 144`, `その他の政治団体: 1,594`）し、公開 DB へ反映。全単体テスト 44 件・`Gate 1〜4` 全合格。

### 【Drop 34】Track [Donor-Analytics-And-Privacy-DB]: 寄附・交付金 収支突合DB基盤整備（`(その13)` vs `(その15)` 突合 & `v_org_fund_flows` 統合ビュー）（2026-12-02）
- **主な変更対象**: `political_funds_db.py`, `extract_expense_grants.py`, `testing/test_expense_grants.py`, `testing/test_political_funds_db.py`, `data/political_funds_public.db`, `Drops.md`
- **到達成果・定量数値**: 1. **DB スキーマ・マイグレーション＆統合ビュー整備**: `political_funds_db.py` の `reports` へ `grant_expense_total` / `grant_expense_itemized_total` / `grant_expense_other_total` / `grant_reconcile_status`、`expense_details` へ `recipient_type` / `recipient_org_id` / `is_other_aggregate` を非破壊追加（`_ensure_schema_migrations`）。突合ビュー `v_grant_reconciliation`（`grant_diff` 算出）および将来の資金フロー可視化向け `v_org_fund_flows`（収入・支出統合ビュー）を新設し、公開 DB エクスポート時も `payee_address` を物理除外。<br>2. **`(その13)` / `(その15)` 抽出・突合パイプライン (`extract_expense_grants.py`)**: 組織活動費・調査研究費等の他区分 `(その15)` を厳密除外しつつ、寄附・交付金明細および「その他の寄附・交付金（明細記載基準未満）」集約行を抽出・突合する再開可能パイプラインを実装。実 PDF スモークテスト（`日本看護連盟`）で **`556,769,720円` 完全突合（`grant_diff = 0`, `exact`）** を達成し、総務省 R7 先行 200 団体バッチから `2,769` 件の寄附・交付金明細を抽出（公開 DB `7.79 MB`）。単体テスト 37 件および `Gate 1〜4` 全合格。

### 【Drop 33】Track [UI-UX]: サマリー・個別リスト・寄附者分析・寄附先参照の4タブ統合（ヘッダー直下配置）（2026-12-02）
- **主な変更対象**: `index.html`, `app.js`, `style.css`, `testing/test_render_runtime.js`, `Drops.md`
- **到達成果・定量数値**: ヘッダー（「国会議員 属性データ可視化ダッシュボード」）直下へ `#data-tabs-bar`（`role="tablist"` / WAI-ARIA `aria-selected` / `ArrowLeft`/`ArrowRight` キー対応）を配置し、「サマリー・統計（`#summary-tab-panel`：年齢サマリー・会派別・出身地別・年代別）」「議員 個別リスト（`#members-section`）」「政治資金 寄附者分析（`#donor-analytics-section`）」「寄附者（個人・団体）別 寄附先参照（`#donor-lookup-section`）」を4タブで切替表示する UI を実装し、縦スクロール長を大幅圧縮。標準 Slate & Blue トークン（Light / Dark 両対応）および `Gate 1〜4` 完全合格。

### 【Drop 32】Track [Donor-Analytics-And-Privacy-DB]: 寄附明細 OCR 誤抽出根絶（横展開是正）& 寄附者別参照 1団体1行化＋寄附先詳細モーダル新設（2026-12-02）
- **主な変更対象**: `extract_seijishikin_donors.py`, `index.html`, `app.js`, `style.css`, `data/political_funds_public.db`, `seijishikin_donors.js`, `testing/test_extract_donors.py`, `testing/test_render_runtime.js`, `Drops.md`
- **到達成果・定量数値**: 1. **スキャナ文字化けテキスト層誤読・ドット枠境界ズレの根絶**: `102455_0026.pdf`（俊風会）において縦罫線が数字間に `I`/`i` として埋め込まれ `日本看護連盟 = 2,151,001,010円` と誤認されていた不具合に対し、`is_garbled_scanner_text()`（R6 `1件`・R7総務省 `15件`・R7都道府県 `1件` を画像 OCR へ自動フォールバック）、`_calibrate_son7_columns()` 動的境界補正＋`_parse_amount()` ドット枠 `ー` 正規化（`104010_0017.pdf` / `100390_0023.pdf` 等救済）、`deduplicate_amended_son7_pages()`（斜線訂正ページ重複除去：`103780_0021.pdf` 等）、検算済み `income_current_year` 上限ガードを実装。再抽出の結果、DB 全 `21,710件` 中の超過異常値を 0件化し、`日本看護連盟 → 俊風会` を `2,250,000円（25万円×9回）` へ是正（公開 DB `7.10 MB`・`seijishikin_donors.js` `4.18 MB`、`令和7年: 7,443者`、`令和6年: 5,294者`）。<br>2. **1団体1行化＋寄附先詳細モーダル新設**: `#donor-lookup-table` からインラインチップを撤去して1団体1行（`寄附先政党数` / `寄附先議員数` 列）へスリム化し、寄附者名クリックで政党別・政治家別寄附先一覧を表示する `#donor-detail-modal`（`openDonorModal` / `closeDonorModal`、議員詳細モーダル連動）を新設。全単体テスト・Gate 1〜4 全合格。

### 【Drop 31】Track [Nationwide-Political-Funds-R7]: 令和7年分 全国・都道府県 政治資金データベース構築＆複数年度可視化統合（2026-12-02）
- **主な変更対象**: `political_funds_db.py`, `extract_seijishikin_donors.py`, `extract_prefecture_r7.py`, `app.js`, `seijishikin_overrides/SS20261127.json`, `seijishikin_member_map.json`, `seijishikin_member_map.csv`, `seijishikin_summary.js`, `seijishikin_donors.js`, `data/political_funds_public.db`, `testing/test_political_funds_db.py`, `testing/test_render_runtime.js`, `testing/test_prefecture_r7.py`, `Drops.md`
- **到達成果・定量数値**: 3段階計画で令和7年分（2025年）データベースを構築：<br>① **Stage 1（全国一覧台帳＆公開DB軽量化）**: `2025_download_list.csv` `54,283`件を非公開 DB へ取込（`organizations: 53,771`, `reports: 54,348`）。公開 DB 抽出に `linked_or_parsed_only=True` を導入。<br>② **Stage 2（総務省 R7 100%検算＋寄附明細＆複数年度対応）**: `SS20261127` 全 665件中 `474`団体（`326`名）を紐づけ、`SS20261127.json`（136件目視訂正）と合わせて **474/474件 100% 会計恒等式検算確定**（`exact: 285`, `exact_zero_inferred: 46`, `manual_verified: 136`, `exact_cross_variant: 7`）。`(その7)` 1,526ページから R7 総務省寄附明細 `7,965`件（`153`団体）を抽出し、`seijishikin_summary.js`・`seijishikin_donors.js`・`app.js` を `令和7年` / `令和6年` 複数年度切替に対応。<br>③ **Stage 3（47都道府県 R7 抽出統合）**: `extract_prefecture_r7.py` により都道府県優先対象 `1,720`件を走査し、国会議員関係 **`818`団体（ユニーク `314`名）**を同定（2P収支検算確定 `219`件・`(その7)` `681`ページから R7 都道府県寄附明細 **`2,584`件**［`116`団体］を抽出）。<br>④ **最終データベース実績**: 公開 DB `data/political_funds_public.db`（`6.14 MB`・詳細住所カラム物理除外確認済：`organizations: 1,322`, `organization_politician_links: 1,733`, `reports: 1,741`, `donors: 9,826`, `income_details: 20,284`, 48ソース網羅）、`seijishikin_donors.js`（`3.19 MB`、`令和7年: 5,154者 / 5,184件`、`令和6年: 4,932者 / 4,948件`）。単体テスト 47件および Gate 1〜4 全合格。

### 【Drop 30】Track [Donor-Analytics-And-Privacy-DB]: 二層SQLite DB（非公開/公開分離）・寄附明細抽出・寄附者分析＆個人/団体別逆引きUI（2026-12-01）
- **主な変更対象**: `.gitignore`, `political_funds_db.py`, `extract_seijishikin_donors.py`, `data/political_funds_public.db`, `seijishikin_donors.js`, `index.html`, `app.js`, `style.css`, `testing/test_political_funds_db.py`, `testing/test_extract_donors.py`, `testing/test_render_runtime.js`, `Drops.md`
- **到達成果・定量数値（要約）**: 詳細住所保持の非公開 DB（`data/private/political_funds_private.db`, `3.62 MB`, `.gitignore` 除外）と詳細住所カラム物理除外の公開 DB（`data/political_funds_public.db`, `3.01 MB`）＋ `seijishikin_donors.js`（`1.02 MB`）の二層運用を確立。総務省 R6 441 団体の「(その7) 寄附の内訳」1,469ページから寄附明細 `9,735` 件・ユニーク寄附者 `4,932` 者（`個人: 4,027`, `政治団体: 454`, `法人その他の団体: 451`・総額 `1,472,704,909円`・平均 `298,602円`・対象 `146` 名）を抽出。Web 上に政治家全体/政党別/政治家別分析（ユニーク人数・平均寄附額・職業割合・都道府県割合）・個人/団体別寄附先逆引き検索・モーダル内訳を実装（詳細住所非表示・`escapeHtml` 72箇所・Dark対応）。単体テスト 42件・Gate 1〜4・実ブラウザ検証全合格。
- **背景・課題**: `political_funds_colab_pipeline.py` のスキーマを発展させ、政治団体×国会議員の紐づけおよび収入・支出管理を行う SQLite DB を整備するとともに、Web ダッシュボード上で「政治家全体・政党ごと・政治家ごとの寄附者人数・平均寄附額・職業割合・都道府県割合」と「個人・団体ごとの政党別/政治家別寄附逆引き」を可視化することが求められた。あわせて個人情報保護のため、詳細住所（市区町村以下）は非公開用 DB のみに保持し、公開用 DB および Web サイトには一切露出させない仕組みが必要であった。
- **技術的変更内容**:
  1. **二層 SQLite DB 設計 & プライバシー物理分離（`political_funds_db.py`, `.gitignore`）**:
     - `.gitignore` へ `data/private/` を追加し、旧単一 `data/political_funds.db` を削除。非公開用 DB（`data/private/political_funds_private.db`）と公開用 DB（`data/political_funds_public.db`）へ分離。
     - `donors` テーブル・`organization_politician_links`（多対多）・`v_donor_politician_totals`・`v_politician_donor_stats` を追加し、詳細住所ベースの SHA-256 匿名キー `make_donor_key()` により同姓同名×別住所を厳密分離しつつ複数回寄附を名寄せ統合。
     - `normalize_prefecture_from_address()` および `normalize_occupation()`（会社役員・会社員・医師・医療・弁護士・士業・団体役員・職員・自営業・個人事業・公務員・議員・農林水産業・無職等）を実装。
     - `export_public_db()` で `full_address`/`payer_address`/`payee_address` カラムを公開用 DB のテーブル定義から物理除外し、`export_donors_js()` で詳細住所非含有の `seijishikin_donors.js` をアトミック生成。
  2. **総務省 R6 441団体「(その7) 寄附の内訳」抽出パイプライン（`extract_seijishikin_donors.py`）**:
     - `pypdf` テキスト抽出＋プログレッシブウィンドウ WinRT ページ描画/OCR（`(その8)` 以降到達で後続ページを打ち切る高速スキャン）および増分キャッシュ `donors_ocr_cache.json` を実装。
     - 列 X 座標自動キャリブレーション＋行アンカーベース結合（上下2行折り返し住所統合・和文不要空白除去・`この頁の小計`/誤認識 `ロ 計`/個人上限異常値除外）により、441団体 1,469ページから `9,735` 件の寄附明細を抽出。
  3. **寄附者分析・逆引き・モーダル連動 UI（`index.html`, `app.js`, `style.css`）**:
     - `#donor-analytics-section`（政治家全体/政党ごと/政治家ごと・寄附者区分フィルタ、KPI 4カード、職業割合・都道府県割合横棒グラフ）および `#donor-lookup-section`（検索・区分・ソート・政党別/政治家別寄附チップ＋クリック連動モーダル・100件単位ロードモア）を実装。
     - `openMemberModal` 内 `buildModalDonorSection()` に当該議員のユニーク寄附者数・平均寄附額・職業/都道府県上位割合・上位寄附者一覧（都道府県・職業のみ、詳細住所非表示）を追加し、`escapeHtml()`（72箇所）と Slate & Blue Dark テーマを完全適用。
- **定量成果**: 非公開 DB `3,796,992 bytes`（`donors: 4,934`, `income_details: 9,735`）、公開 DB `3,158,016 bytes`（詳細住所カラム 0件）、`seijishikin_donors.js` `1,073,403 bytes`（公開寄附者 `4,932` 者 / 集計対象 `146` 議員 / 総額 `1,472,704,909円` / 平均 `298,602円`）。単体テスト（`test_political_funds_db.py` 5件, `test_extract_donors.py` 3件, `test_r7_pipeline.py` 9件, `test_seijishikin.py` 26件 = 計43件）および `run_test_suite.py`（Gate 1〜4）全合格、実ブラウザ（Light/Dark/逆引き/モーダル）正常確認完了。

### 【Drop 29】Track [Nationwide-Political-Funds-R7]: 全国（総務省＋47都道府県）令和7年分 政治資金収支報告書 PDF 収集パイプライン構築・全件取得完了（2026-12-01）
- **主な変更対象**: `.gitignore`, `build_r7_download_list.py`, `audit_existing_reports.py`, `download_r7_reports.py`, `testing/test_r7_pipeline.py`, `DROPS.md`
- **到達成果・定量数値（要約）**: 総務省（`SS20261127`）＋全47都道府県選管の 48ソースからエラー 0件でユニーク URL `54,283` 件の一覧（`2025_download_list.csv`）を生成。既存ファイル精査で過年度報告書 `383` 件を `Reports/2019`〜`2024` へ移動、対象外・破損 `125` 件を削除し `2025_全国_` 2,799件を `2025_総務省_` へ正規化。ラウンドロビン DL＋東京都 CloudFront 一時 HTTP 404 再試行（232件完全回収）により、一覧 `54,283` 件中 **`54,281` 件（`99.996%`）を取得完了**（未取得 2件は対応不要の神奈川リンク切れ 1・鳥取非報告書 1）、`Reports/2025` 計 `54,885` 件。`test_r7_pipeline.py`（9件）含む `unittest` 全件および `run_test_suite.py`（Gate 1〜4）全合格。
- **背景・課題**: これまで `seijishikin_reports/` で扱っていた総務大臣届出分に加え、全国の都道府県選挙管理委員会が公表する令和7年（2025年）分政治資金収支報告書 PDF を網羅的にローカル（`Reports/2025/`）へ収集し、今後 `Giin` ダッシュボードへデータ反映するための基盤整備が求められた。既存の暫定取得ディレクトリ（`Reports/2025`）には過年度（令和6年分以前）報告書・概要資料・破損ファイル・命名揺れ（`2025_全国_*.pdf`）が混在しており、正確な一覧作成、既存資産の整理・再利用、およびサーバー負荷を抑えたラウンドロビン収集が必要であった。
- **技術的変更内容**:
  1. **全国 48 ソース URL 一覧生成 & 既存照合（`build_r7_download_list.py`）**:
     - `R7_Pages.csv`（47都道府県）の `DIRECT` / `HOP1` / `KVIEWER`（岩手県 REST API ＋ `/public/file/download/`）および総務省 `SS20261127`（`SF`/`SL`/`SC`/`SS`/`SO`/`SG` 138サブページ）の計48ソースに対応。
     - 北海道14支所2ホップポータル、東京都 Liferay `/documents/d/senkyo/` PDF 拡張子なしリンク、佐賀県 `title_prefix` 部分一致、PDF 容量サフィックス除去を実装し、重複除外後のユニーク URL `54,283` 件を `Reports/2025_download_list.csv`（旧 Colab 版はバックアップ退避）へアトミック出力。既存の `2025_全国_*.pdf` 2,799件は `2025_総務省_*.pdf` へ正規化し、既存ダウンロード済みファイル（`%PDF-` 検証）との照合・スキップを実現。
  2. **既存ファイル年度精査・移動・削除（`audit_existing_reports.py`）**:
     - `Reports/2025` 内 `8,195` 件のうちリスト外 `1,112` 件について、`pypdf` テキスト抽出＋テキスト不足 913件への WinRT OCR 判定を実施。分割スキャン画像 PDF（`imgs_p0 != 1`, 435件）は単一画像抽出ではなくページ全体 WinRT レンダリングへ切り替え、分冊（`その2`等）判定・OCR 年次誤読（`R9` 除外）ガードを組み込んだ上で `--apply` を実行。
     - 過年度報告書 `383` 件を年別フォルダ（`Reports/2019`〜`2024`）へ退避し、破損・非報告書・対象外資料計 `125` 件を削除、`keep_r7_unlisted` `604` 件を保持。
  3. **ラウンドロビン PDF 収集 & 耐障害強化（`download_r7_reports.py`, `build_r7_download_list.py`, `.gitignore`, `testing/test_r7_pipeline.py`）**:
     - 全48ソースを交互に巡回する `build_round_robin_queue` とホスト別直列ロック `HostRateLimiter`（最小 `0.35s` ガード、標準ブラウザヘッダー、403/429 即時ホスト停止）により、1回目の全件実行（47,186件）で `46,952` 件を回収。
     - 終盤の単一ホスト連続アクセス等で発生した東京都（CloudFront + Liferay）の一時的 HTTP 404（232件）に対し、`HostRateLimiter.fetch()` へ `retry_on_404`（Cookie クリア＋バックオフ再試行）を追加、`--source` 絞込オプションと CSV ロック（`WinError 5`）代替出力・継続ガードを実装し、2段階の再取得（120件＋112件）で東京都残件を `0` 件へ完全回収。
     - `Reports/` を `.gitignore` へ追加し、`testing/test_r7_pipeline.py`（9件）を新設。
- **定量成果**: 全48ソース エラー 0件、ユニーク URL `54,283` 件中 **`54,281` 件（`99.996%`）取得完了**（残 2件は対応不要の神奈川県リンク切れ 1件・鳥取県非報告書バナー 1件）、`2025_download_list.csv` および `download_failed.csv` 同期完了、`Reports/2025` 総ファイル数 `54,885` 件、`test_r7_pipeline.py`（9件）・`test_seijishikin.py`（26件）・`run_test_suite.py`（Gate 1〜4）全合格。

### 【Drop 28】Track [UI-Wide-And-Annual-Funds]: 13列見切れ解消（ワイドレイアウト）& 次年度URL連携・複数年度切替対応（2026-11-28）
- **主な変更対象**: `style.css`, `index.html`, `app.js`, `data.js`, `wiki_client.py`, `update_seijishikin_year.py`, `download_seijishikin.py`, `map_seijishikin_members.py`, `extract_seijishikin_finance.py`, `seijishikin_overrides/SS20251128.json`, `seijishikin_summary.js`, `docs/seijishikin-annual-update.md`, `testing/test_seijishikin.py`, `testing/test_render_runtime.js`, `AGENTS.md`, `README.md`, `Drops.md`
- **到達成果・定量数値（要約）**: `.header-container`/`.container` を `1520px` へ拡張し、`#members-table` の余白・文字サイズ・短い属性列の `white-space: nowrap` 最適化により 13列の見切れ・縦文字折り返しを解消（実ブラウザ `1440px`/`1520px` で横スクロールゼロ検証）。令和6年分 138件オーバーライド外出し、公開ID・年度引数化、複数年度スキーマ対応 `seijishikin_summary.js`、一括更新 CLI `update_seijishikin_year.py`、未確定レビューシート出力、年度切替 UI、手順書を配備。さらに全712名 Wikidata `P21` 横展開監査により、Wikipedia 曖昧さ回避ページ起因の性別誤判定 4名（`215 鈴木 貴子`・`122 金子 恵美`・`466 青木 愛`・`564 小林 さやか`）を `女性` へ是正し、`wiki_client.py` へ `redirects=1` ＋ `(政治家)` 再試行再発防止ガードを実装。`test_seijishikin.py`（26件）・`run_test_suite.py`（Gate 1〜4）全合格。
- **背景・課題**: 個別リスト 13 列化（Drop 27）に伴い、標準 PC 幅（`max-width: 1200px` 制限）では右端列（`R6支出額`）の見切れおよび議院・会派・年齢・性別等の縦文字折り返しが発生していた。また、総務省ホームページで次年度（令和7年分等）の一覧 URL が公開された際、年1回自動化に依らず URL 連携のみで既存年度を保持したままスムーズに反映・年度切替閲覧できる運用基盤が要望された。
- **技術的変更内容**:
  1. **見切れ・縦折り返し解消（`style.css`）**:
     - `.header-container` および `.container` の `max-width` を `1200px` → `1520px` へ拡張。
     - `#members-table` のセル余白（`10px 8px`）・フォントサイズ（`0.875rem` / `th: 0.8125rem`）・列別 `white-space: nowrap`（列 1〜9, 12, 13）および `出身校`/`政治団体` 列の上限幅調整により、13列すべてを横切れ・縦文字割れなく整列表示。
  2. **次年度 URL 連携・複数年度パイプライン（`update_seijishikin_year.py`, `seijishikin_overrides/SS20251128.json`, `download_seijishikin.py`, `map_seijishikin_members.py`, `extract_seijishikin_finance.py`）**:
     - `SS20251128` 分の 138 件目視補正値を `seijishikin_overrides/SS20251128.json` へ外出しし、`load_verified_overrides()` で会計恒等式チェックを自動適用。
     - 各スクリプトの `SS20251128` / `令和6年` 固定値を引数化（`extract_release_id_from_url`, `fiscal_year_to_short_label`, `merge_multi_year_summary_payload`, `--url`, `--fiscal-year`, `--rebuild-only`）。
     - `update_seijishikin_year.py` を新設し、URL と対象年度を指定するだけで取得〜OCR名寄せ〜収支抽出〜複数年度マージを一気通貫で実行可能に。自動検算未確定分がある場合は `review_pending.json` と `review_sheet_*.png` を自動生成して目視補正＆`--rebuild-only` 再反映を支援。
  3. **複数年度保持・年度切替 UI（`seijishikin_summary.js`, `index.html`, `app.js`, `style.css`）**:
     - `window.SEIJISHIKIN_DATA` を `years` / `available_years` / `default_year` 構造へ拡張しつつトップレベル互換を維持（令和6年分 441/441 件 検算値を完全保持）。
     - フィルタ欄へ常設「収支年度」セレクト（`#filter-fiscal-year`）を追加し、一覧の `政治団体`/金額・ソートヘッダー（`R○収入額`/`R○支出額`）・出典注記・詳細ポップアップ内タブ（`.modal-finance-year-tabs`）を連動切替（`escapeHtml` 40 箇所完全適用）。
  4. **手順書・テスト拡充（`docs/seijishikin-annual-update.md`, `AGENTS.md`, `README.md`, `testing/test_seijishikin.py`, `testing/test_render_runtime.js`）**:
     - 次年度公開時の標準手順書 `docs/seijishikin-annual-update.md` および `AGENTS.md` §5 を整備し、公開ID抽出・年度ラベル・複数年度マージ・オーバーライド読込・確認シート出力・フロント年度切替テストを追加。
  5. **性別データ精査是正・曖昧さ回避再発防止ガード（`data.js`, `wiki_client.py`）**:
     - ご指摘の `215 鈴木 貴子` のほか、全 712 名 Wikidata `P21` 横展開監査で同一原因（Wikipedia 曖昧さ回避ページで `P21` 欠落→デフォルト `男性` フォールバック）により誤分類されていた 3 名（`122 金子 恵美`, `466 青木 愛`, `564 小林 さやか`）を検出・アトミックに `女性` へ修正（計 4 名是正、女性議員数 142 名）。
     - `wiki_client.py` の `GENDER_OVERRIDE_BY_ID` へ 4 名を追加し、`resolve_all_members_gender()` へ `redirects=1` 正規化解決と未解決時の `<氏名> (政治家)` 再試行ガードを実装。
- **定量成果**: `seijishikin_summary.js`（`令和6年` 299名 / 441団体 100% 検算維持）、性別 4名是正（女性 142名 / 男性 570名）、`test_seijishikin.py`（26件 OK）、`testing/run_test_suite.py`（Gate 1〜4 全合格）。

### 【Drop 27】Track [UI-Political-Funds-List]: 政治団体名・令和6年収支額抽出・個別リスト合算表示・ポップアップ内訳表示（2026-11-28）
- **主な変更対象**: `extract_seijishikin_finance.py`, `seijishikin_summary.js`, `seijishikin_member_map.json`, `seijishikin_member_map.csv`, `index.html`, `app.js`, `style.css`, `testing/test_seijishikin.py`, `testing/test_render_runtime.js`, `README.md`, `Drops.md`
- **到達成果・定量数値（要約）**: 紐づけ済 441 団体（299 名）の収支報告書 PDF 2ページ目（「収支の総括表」）等から令和6年「本年の収入額」「支出総額」を全件抽出・2つの会計恒等式により **441/441 件 100% 検算確定**（`exact`: 261, `manual_verified`: 138, `exact_zero_inferred`: 25, `exact_cross_variant`: 17、`partial`/`unverified` 0 件）。`seijishikin_summary.js`（`matched_member_count: 299`, `matched_org_count: 441`）をアトミック生成し、個別リストを 10列→13列（`政治団体`, `R6収入額`, `R6支出額`）へ拡張。複数団体保有議員（112 名）の団体名改行並記＋合算額表示、金額ソート時の未該当 `-` 末尾固定、詳細ポップアップ内での団体別収支テーブル・`合計` 行・総務省 PDF 直リンク表示（Light/Dark 両対応）を実装。`run_test_suite.py`（Gate 1〜4）・`test_seijishikin.py`（22 件）全件合格。
- **背景・課題**: 個別リストに各議員の保有政治団体名および令和6年分政治資金収支報告書（通常2ページ目「収支の総括表」の本年の収入額・支出総額）を表示すること、また複数団体を保有する議員は一覧上で「団体名を改行並記＋金額を合算表示」し詳細ポップアップに団体別の内訳を表示することが要望された。
- **技術的変更内容**:
  1. `extract_seijishikin_finance.py`, `seijishikin_summary.js`, `seijishikin_member_map.json`, `seijishikin_member_map.csv`:
     - 紐づけ済み 441 団体（299 名）の PDF（JBIG2・マルチ画像含む）に対し、`Windows.Data.Pdf` レンダリング＋傾き推定補正・桁マス罫線除去・水平コンテキストアンカー付帯画像生成＋WinRT `ja` OCR を適用し、2つの会計恒等式（`収入総額 == 前年繰越 + 本年収入`、`収入総額 - 支出総額 == 翌年繰越`）で検算を実施。
     - `[blank]` 3行以上の別表備考欄等による `all-0` 偽確定ガード、3桁カンマ整合チェック、非ゼロ 4/5 逆算禁止、2〜5ページ目フォールバック非数値ノイズ除外、バリエーション交差統合、精査済目視オーバライド辞書 `VERIFIED_FINANCE_OVERRIDES`（138 件）を組み合わせ、441 件すべてを 100% 検算確定。
     - フロントエンド静的読込用の `seijishikin_summary.js`（`window.SEIJISHIKIN_DATA`）を `os.replace()` でアトミック生成し、`seijishikin_member_map.json` / `.csv` も更新。
  2. `index.html`, `style.css`, `app.js`:
     - `#members-table` ヘッダーへ `政治団体`、`R6収入額`、`R6支出額` を追加（10列→13列）、`.source-legend` 直下へ出典注記を追加。
     - `fetchData()` で `window.SEIJISHIKIN_DATA.by_member_id` を各議員へ結合し、`renderMembersList()` で複数団体保有議員（112 名）の団体名を `.org-name-list` で改行並記・合算金額を `.num-cell` へ右寄せ表示（全項目 `escapeHtml()` 適用）。
     - `handleTableSort` / `updateSortHeaders` に `income`・`expenditure` ソートを追加し、`null`（`-`）を昇順・降順問わず常に最下段へ固定。
     - `openMemberModal()` / `buildModalFinanceSection()` にて、団体別収支テーブル・`合計` 行（2団体以上）・総務省 PDF リンク（未該当時は `.modal-finance-empty` 注記）を表示（Light / Dark 両トークン対応）。
  3. `testing/test_seijishikin.py`, `testing/test_render_runtime.js`, `README.md`, `Drops.md`:
     - `TestFinanceExtraction`（7 ケース）および 13 列・並記・合算・ソート・ポップアップ内訳の描画回帰テストを追加。
- **定量成果**: 441/441 団体検算確定（`exact`: 261, `manual_verified`: 138, `exact_zero_inferred`: 25, `exact_cross_variant`: 17、`partial`/`unverified` 0 件）、紐づけ議員 299 名（複数団体保有 112 名）。`testing/run_test_suite.py`（Gate 1〜4）・`testing/test_seijishikin.py`（22 件）全件合格。

### 【Drop 26】Track [UI-Birthplace-Chart]: 出身地別グラフのデフォルト地域順化・「日本国外」表現統一・「不明」非表示化（2026-11-28）
- **主な変更対象**: `index.html`, `app.js`, `parsers.py`, `data.js`, `test_parsers.py`, `testing/test_birthplace_chart.js`, `AGENTS.md`, `README.md`, `Drops.md`
- **到達成果・定量数値（要約）**: 出身地別棒グラフ（`#birthplace-sort`）のデフォルト並び順を `geo`（地域順：北海道〜沖縄・日本国外）へ変更。出身地属性・パーサー（`extract_birthplace`）・既存 `data.js` 4件および UI 全体の「外国」表記を「日本国外」へ統一（`normalizeBirthplace` による後方互換正規化を実装）。棒グラフ・フィルタ・`PREFECTURE_ORDER`（48区分）から「不明」（0件）を除外。`test_birthplace_chart.js`（デフォルト地域順・`all` 48行・`外国`/`不明` 非表示検証）および `run_test_suite.py`（Gate 1〜4）・`test_seijishikin.py`（15件）全件合格。
- **背景・課題**: 出身地別データ（棒グラフ）において、デフォルトの並び順を北から南への地域順とすること、また「外国」という表現を「日本国外」へ統一し、データ上 0 件となっている「不明」項目を棒グラフから非表示とすることが要望された。
- **技術的変更内容**:
  1. `parsers.py`, `data.js`, `test_parsers.py`:
     - `extract_birthplace()` の海外出身返却値を `"外国"` から `"日本国外"` へ変更し、今後の再スクレイピング時の再発防止を実装（`test_parsers.py` 2ケース更新）。
     - `data.js` 内の既存 `"birthplace": "外国"` 4件を `"日本国外"` へアトミック置換（`os.replace`）。全712名中 `"不明"` は 0件であることを確認。
  2. `index.html`:
     - `#birthplace-sort` の先頭選択肢を `geo`（`地域順 (北海道〜沖縄・日本国外)`、デフォルト選択）へ変更。
     - `#birthplace-display-mode` の `all` オプション表記を `全国47都道府県＋日本国外` に更新。
  3. `app.js`:
     - `PREFECTURE_ORDER` から `'不明'` を削除し、`'外国'` を `'日本国外'` に置換（計48区分）。
     - `normalizeBirthplace(bp)` ヘルパーを追加し、`renderBirthplaceChart()`、`populateBirthplaceFilter()`、`formatMemberAttributes()`、`renderMembersList()` で旧値 `'外国'` を受けた場合も `'日本国外'` として統一処理。
     - `renderBirthplaceChart()`（`nonzero` / `top20` / `all` の全表示モード）および `populateBirthplaceFilter()` から `'不明'` を非表示化。
  4. `testing/test_birthplace_chart.js`, `AGENTS.md`, `README.md`:
     - `test_birthplace_chart.js` にデフォルト `geo` 地域順（先頭 `北海道`・末尾 `日本国外`）、`all` モード48行確認、`外国`/`不明` 非含確認を追加。
     - `AGENTS.md` §3-2 および `README.md` の出身地仕様説明を更新。
- **定量成果**: `PREFECTURE_ORDER` 48区分構成（47都道府県＋`日本国外`）、`data.js` 対象4件置換、`testing/run_test_suite.py`（Gate 1〜4）・`testing/test_birthplace_chart.js`・`testing/test_seijishikin.py`（15件）全件合格。

### 【Drop 25】Track [UI-Member-Modal]: 議員詳細ポップアップ実装・外部リンクアイコン維持・一覧から学部名削除（2026-11-28）
- **主な変更対象**: `index.html`, `app.js`, `style.css`, `testing/test_render_runtime.js`, `testing/run_test_suite.py`, `Drops.md`, `README.md`
- **到達成果・定量数値（要約）**: 一覧テーブルから「学部名」列を削除（11列→10列）。氏名クリックで詳細ポップアップモーダル（`#member-detail-modal`：ふりがな・学部名を含む全10項目・Wikipedia出典色分け維持）を表示し、公式プロフィール外部リンク（`🔗`）を分離維持。属性フォーマット関数 `formatMemberAttributes()` の共通化によるコード重複解消。Light/Dark 両テーマ対応、`run_test_suite.py`（Gate 1〜4）・`test_render_runtime.js`・`test_seijishikin.py` 全件合格。
- **背景・課題**: 議員個別リストの横幅を抑えつつ各議員の詳細属性（ふりがな、学部名等）を確認しやすくするため、一覧テーブルから「学部名」列を削除してポップアップ表示へ移行し、氏名クリックで詳細モーダルを表示しつつ外部リンクアイコン（🔗）による公式プロフィール遷移を維持する UI 改善が要望された。
- **技術的変更内容**:
  1. `index.html`:
     - `#members-table` のヘッダーから `sort-faculty`（学部名列）を削除（11列→10列）。
     - `#member-detail-modal`（モーダルヘッダー・本文・フッター）を新規配備。
  2. `app.js`:
     - 一覧テーブルの氏名セルを、詳細モーダル起動ボタン（`.member-name-btn`）と公式プロフィールへの外部リンクアイコン（`.profile-link-icon`）の分離構成へ変更。
     - `formatMemberAttributes(m)` ヘルパー関数を抽出し、一覧テーブル描画とモーダル内表示の双方で Wikipedia 補完色分け（`.source-wiki`）および `escapeHtml()` サニタイズ（`BAN-10`）を共通化。
     - `initMemberModal()`, `openMemberModal(memberId)`, `closeMemberModal()` を実装し、イベント委譲起動および閉じるボタン・背景クリック・`Escape` キーによる閉じ操作に対応。
     - `updateSortHeaders()` および `renderMembersList()` から学部名ソート・学部名セル出力を削除。
  3. `style.css`:
     - `Design.md` §1.1 の標準トークン（`--bg-input`, `--bg-secondary`, `--border-color-strong`, `--shadow-modal`, `--accent-primary` 等）を用いた `.member-name-cell`, `.member-name-btn`, `.profile-link-icon`, `.modal-overlay`, `.modal-dialog`, `.modal-detail-grid` 等のスタイルを定義し、Light / Dark 両テーマおよびレスポンシブ幅に対応。
  4. `testing/test_render_runtime.js`, `testing/run_test_suite.py`:
     - 一覧テーブルの 10 列構成検証、`.member-name-btn` / `.profile-link-icon` 共存検証、`openMemberModal('001')` / `closeMemberModal()` の実行時テスト、および Gate 1（`member-detail-modal` 存在確認・`sort-faculty` 非存在確認）を追加。
- **定量成果**: 一覧テーブル列数を 11 列から 10 列へ削減、モーダル内全 10 項目（学部名・ふりがな含む）表示実装、`testing/run_test_suite.py`（Gate 1〜4）および `testing/test_seijishikin.py`（15 件）全件合格。

### 【Drop 24】Track [Political-Funds-Data]: 総務省 収支報告書 PDF 取得・名寄せマスターDB構築・OCR ID紐づけ（2026-11-28）
- **主な変更対象**: `.gitignore`, `member_name_db.py`, `member_name_db.json`, `download_seijishikin.py`, `map_seijishikin_members.py`, `seijishikin_member_map.json`, `seijishikin_member_map.csv`, `testing/test_seijishikin.py`, `README.md`, `Drops.md`
- **到達成果・定量数値（要約）**: 総務省 SS20251128 国会議員関係政治団体 PDF 全 672 件取得（失敗 0 件、`seijishikin_reports/` は `.gitignore` 除外済）。名寄せ DB (`member_name_db.json`) へ 712 名・24 名の戸籍名/通称名 `aliases`・3,895 キー登録。PDF 1枚目 WinRT OCR 照合（`exact`: 556 件 / 82.7%, `partial`: 66 件 / 9.8%, 計 92.6%）および ID 紐づけ完了（紐づけ済 441 件・ユニーク 299 名、内 `matched_official_name`: 388, `matched_alias`: 39, `matched_variant_name`: 13, `matched_pdf_ocr_override`: 1［`103520_0055.pdf` → `611 辻元 清美`］、未該当 231 件）。`test_seijishikin.py` 15 件 OK・`run_test_suite.py` Gate 1〜4 全 PASS。
- **背景・課題**: 今後の資金・属性分析の下地として、総務省公開の「令和7年11月28日公表（令和6年分 定期公表）国会議員関係政治団体の収支報告書（`SS20251128`）」PDF を収集・保管し（GitHub にはアップロードしない運用）、各 PDF 1枚目（「収支報告書（その1）」右下の「国会議員関係政治団体の区分」内「公職の候補者の氏名」）を読み取って `data.js` の国会議員 ID と紐づける管理基盤が求められた。PDF にはテキスト層が存在しないスキャン画像が多く、回転角（0/90/180/270度）や複数様式、JBIG2 圧縮、さらには国会議員の戸籍名と通称名・ひらがな表記の差異への対応が必要であった。また、毎回の照合処理を避けるため、国会議員 ID・衆参表記名・名寄せ用通称名/ひらがなを管理するマスターデータベースの構築が求められた。
- **技術的変更内容**:
  1. `.gitignore`（更新）:
     - ダウンロード先フォルダ `seijishikin_reports/` を Git 管理対象から除外。
  2. `member_name_db.py`, `member_name_db.json`（新設）:
     - `data.js` の全 712 名から `id`, `house`, `official_name`, `furigana`, 異体字展開（`variant_names`）, 通称名・戸籍名（`aliases`）を管理するマスター DB を構築（`lookup_index` 3,895 キー、同姓同名 `鬼木誠` や同音異字 `いとうたかえ` 等 5 件の衝突安全管理を実装）。
     - 既存 `aliases` の非破壊引き継ぎ、アトミック保存を実装。総務省名簿および Wikipedia 裏取りにより確認した 24 名分の通称名・戸籍名ペア（`石﨑聖子`→`橋本聖子`, `橋本英子`→`自見はなこ`, `小川惠里子`→`山谷えり子`, `三好雅子`→`森まさこ`, `下村清`→`中条きよし`, `土肥理緒`→`友納理緒`, `井之上智子`→`浮島智子`, `大塚珠代`→`丸川珠代`, `森千里`→`森下千里`, `保岡広武`→`保岡宏武`, `川崎秀人`→`川崎ひでと`, `犬童周作`→`いんどう周作`, `釜萢敏`→`かまやち敏`, `小鑓隆史`→`こやり隆史`, `郡山玲`→`郡山りょう`, `田村麻美`→`田村まみ`, `永江孝子`→`ながえ孝子`, `森裕子`→`森ゆうこ`, `阿部俊子`→`あべ俊子`, `安藤高夫`→`安藤たかお`, `上野蛍`→`上野ほたる`, `福島瑞穂`→`福島みずほ`, `三原順子`→`三原じゅん子`, `英利アリフェヤー`→`英利アルフィヤ`）を登録。
  3. `download_seijishikin.py`（新設）:
     - 総務省 `robots.txt` および公共データ利用規約（第1.0版）を確認の上、`GLOBAL_RULES.md` §4 に準拠したクローラーを構築（`Chrome/156` 標準ヘッダー、`--delay 0.7` / 最小 `0.35` 秒ガード、`403`/`429` 即時中断、`.tmp` アトミック保存、レジューム対応）。
     - `D:\dev\Giin\seijishikin_reports\SS20251128\pdfs\` へ全 672 件の PDF を取得、`index_meta.json` を保存。
  4. `map_seijishikin_members.py`, `seijishikin_member_map.json`, `seijishikin_member_map.csv`（新設）:
     - `pypdf` による 1 ページ目画像抽出・回転角正規化、少数（約 3〜5%）の JBIG2 圧縮 PDF に対する `Windows.Data.Pdf.PdfDocument` 一括レンダリングフォールバック、NumPy 高速水平罫線除去・デュアルクロップ、Windows 標準 `Windows.Media.Ocr`（`ja`）バッチ処理、`ocr_cache.json` による増分・差分 OCR 処理を実装。
     - 標準様式・右寄りラベル・縦2行分割ラベル・上段ヘッダー配置等の複数帳票様式に対応する位置ベースパーサー（`parse_ocr_candidate_box`）および `resolve_member_match` を実装し、公式一覧名と PDF 実体が異なる `103520_0055.pdf`（一覧: `津島 淳` / PDF 実体: `辻元 清美`）については PDF 1 枚目記載実体に基づき `611 辻元 清美`（`matched_pdf_ocr_override`）へ紐づけ。
     - 紐づけ管理ファイル `seijishikin_member_map.json` および `seijishikin_member_map.csv`（UTF-8 BOM 付）を出力（出典・公共データ利用規約第1.0版準拠・編集加工済である旨を明記）。
  5. `testing/test_seijishikin.py`, `README.md`（新設・更新）:
     - クローラー制約、名寄せ DB、OCR パーサー、`.gitignore` 除外、出力ファイル参照整合性を検証する 15 件の単体・統合テストを配備。
- **定量成果**:
  - 取得 PDF 数: **672 / 672 件**（`downloaded_valid_pdfs: 672`, `pending_download_pdfs: 0`, 取得失敗 `0` 件）。
  - PDF 1枚目 OCR 照合: `exact` **556 件** (82.7%)、`partial` **66 件** (9.8%)、計 **622 / 672 件 (92.6%)** を OCR 抽出氏名で照合検証（`index_fallback` 38 件、`mismatch_or_fallback` 12 件）。
  - 国会議員 ID 紐づけ: 紐づけ成功レコード **441 件** (65.6%)・ユニーク現職議員 **299 名**（`matched_official_name`: 388、`matched_alias`: 39、`matched_variant_name`: 13、`matched_pdf_ocr_override`: 1）。現行 `data.js` 非該当レコード **231 件** (34.4%, 前職・落選・引退議員・候補者等)。
  - テスト検証: `testing/test_seijishikin.py` **15 件 OK**、`testing/run_test_suite.py`（Gate 1〜4・パーサー 21 件テスト・Node.js 5 スクリプト）**すべて PASS**。

### 【Drop 23】Track [Security-ZAP-DAST]: 脆弱性スキャン（OWASP ZAP DAST）パイプライン配備 & セキュリティ防御強化（2026-11-20）
- **主な変更対象**: `.github/workflows/zap-dast.yml`, `.zap/evaluate_zap_report.py`, `.zap/rules.tsv`, `.zap/.gitignore`, `docs/security-scan.md`, `scripts/`, `README.md`, `Drops.md`
- **到達成果・定量数値（要約）**: OWASP ZAP DAST 自動スキャンワークフロー（PR/push: baseline, 週次: full）新設、High リスク 0 件のゲート通過判定、非ローカル URL スキャン拒否安全ガード（`--validate-target`）、静的ホスティング向けルール制御（`rules.tsv` によるノイズ除外および CSP/SRI 等の WARN 管理）、ローカル Docker 再現スクリプト（PowerShell/Bash）および詳細仕様書（`docs/security-scan.md`）配備、`BAN-10`（`escapeHtml` 網羅適用）と連携した多層防御の確立、`test_zap_config.py` 合格。
- **背景・課題**: 国会議員ダッシュボードの公開運用に伴い、Web アプリケーションとしてのセキュリティ堅牢性を客観的・自動的に担保する体制が求められていた。特に、静的サイト環境における潜在的な動的脆弱性（DOM-based XSS、安全でない外部リソース読み込み、セキュリティヘッダー不備等）を CI/CD で自動検出し、High リスクの混入を未然に防止する動的脆弱性スキャン（DAST）基盤の導入が必要であった。また、CI 上で一時起動するローカル HTTP サーバー環境特有の無害なアラートと本番環境におけるセキュリティ課題を明確に分類・管理するルール設定、および外部サーバーに対する意図しない誤スキャンを物理的に防ぐ安全制約の実装が課題であった。
- **技術的変更内容**:
  1. `.github/workflows/zap-dast.yml`（新設）:
     - PR および `main` ブランチプッシュ時の `zap-baseline.py`（パッシブスキャン中心・高速チェック）、および毎週日曜 04:00 JST の `zap-full-scan.py`（アクティブスキャンを含む包括診断）を自動実行する GitHub Actions ワークフローを配備。
     - CI 環境内で `python3 -m http.server 8007 --bind 127.0.0.1` を一時起動し、`http://127.0.0.1:8007/index.html` に対して ZAP DAST を実行。
     - スキャン結果の Artifact 保管（HTML / JSON / Markdown）、GitHub Actions Job Summary へのサマリー出力、PR への自動コメント連携を実装。
  2. `.zap/evaluate_zap_report.py`（新設）:
     - ZAP の JSON レポートをパースし、High (`riskcode == 3`), Medium (`riskcode == 2`), Low (`riskcode == 1`), Informational (`riskcode == 0`) を分類・集計する判定エンジンを配備。
     - High リスク検出時のみ CI を失敗（`exit 1`）とし、Medium / Low は警告として通過させるゲート判定を実装。
     - 安全制約ガード（`--validate-target`）: 対象 URL が `127.0.0.1`, `localhost`, `host.docker.internal` 以外の外部ホストまたは本番ドメインである場合、スキャン実行前に例外を送出して処理を即時中断するフェイルセーフを実装。
  3. `.zap/rules.tsv`（新設）:
     - ローカル一時サーバー特有の無害な検出（`10096` Timestamp Disclosure, `10027` Suspicious Comments, `10049` Storable Content, `10050` Cached Content）を `IGNORE` に設定し、CI ノイズを抑制。
     - GitHub Pages などの静的ホスティング基盤層で管理されるべきセキュリティヘッダー（`10038` CSP, `10020` X-Frame-Options, `10021` X-Content-Type-Options, `10035` HSTS, `10063` Permissions-Policy, `90004` Cross-Domain）および動的 CDN リソースの SRI（`90003`）を `WARN` に設定して追跡管理。
  4. `scripts/run-zap-scan.ps1`, `scripts/run-zap-scan.sh`（新設）:
     - 開発者がローカル環境で Docker を用いて CI と同一の ZAP DAST スキャンを即座に再現・検証できるスクリプトを配備。
  5. `docs/security-scan.md`, `README.md`（新設・更新）:
     - パイプライン仕様、ローカル実行手順、安全制約、ルール調整方法をまとめた詳細ドキュメント `docs/security-scan.md` を作成。
     - `README.md` に「セキュリティスキャン (OWASP ZAP DAST)」セクションを追加し、仕様書への導線を設置。
  6. XSS 多層防御連携（`BAN-10` 既存強化）:
     - DAST スキャンの重要検査項目である DOM-based XSS に対し、Drop 19〜22 で配備した `escapeHtml()` サニタイズ処理（`app.js` 全 20 箇所）によりスクリプトインジェクション耐性を確立。静的テスト（`testing/run_test_suite.py` Gate 1）と動的スキャン（ZAP DAST）の多層防御を実現。
- **成果**: OWASP ZAP DAST 自動スキャンパイプラインの導入完了。High リスク 0 件（PASS）を確認。Orchestration 側の統合テスト（`D:\dev\Orchestration\zap\test_zap_config.py`）全 6 件合格、Giin 統合テスト（`testing/run_test_suite.py` Gate 1〜4）全件合格。

### 【Drop 22】Track [Design-Harness]: 統合デザインハーネス準拠改修 & Design Quality Gate 統合テスト配備（2026-11-18）
- **主な変更対象**: `style.css`, `index.html`, `app.js`, `testing/run_test_suite.py`
- **到達成果・定量数値（要約）**: `Design.md` 準拠の標準 Slate & Blue トークン体系への移行、`[data-theme="dark"]` & テーマ切替ボタン（`localStorage` 永続化）、Sticky グラスモーフィズムヘッダー、初期ソート（`id` 昇順）・ヘッダー（`ID ▲`）の100%一致、件数ステータスバーのテーブル直上配置、0件選択肢除外（`BAN-02`）、全動的埋め込みへの `escapeHtml` 適用（`BAN-10`）、4段階品質ゲートを検証する `testing/run_test_suite.py` の配備（Gate 1〜4 完全合格）。
- **背景・課題**: `D:\dev\Orchestration\Design.md`（統合デザインハーネス仕様書）および `GLOBAL_RULES.md` §6 に準拠するため、独自 CSS 変数（`--bg-color`, `--text-color`, `--card-bg` 等）の標準 Slate & Blue トークン体系への統一、Light / Dark 両対応、Sticky グラスモーフィズムヘッダーの導入が求められた。また、初回表示時のソートヘッダー（`ID ▲`）と実際の描画順の乖離解消、件数表示のテーブル直上への配置、0件選択肢の非露出（`BAN-02`）、全動的文字列埋め込みに対する `escapeHtml()` の徹底適用（`BAN-10`）、および Design Quality Gate 4段階を一括検証する統合テスト基盤（`testing/run_test_suite.py`）の配備が必要であった。
- **技術的変更内容**:
  1. `style.css`:
     - `:root, [data-theme="light"]` に `Design.md` §1.1 の標準トークン（`--bg-primary`, `--bg-secondary`, `--bg-card`, `--bg-glass`, `--border-color`, `--text-primary`, `--text-secondary`, `--accent-primary`, `--color-wiki` 等）を完全配備。
     - `[data-theme="dark"]` セレクタおよび対応するダークカラートークンを定義。
     - `header`: Sticky グラスモーフィズム仕様（`position: sticky; top: 0; z-index: 100; background: var(--bg-glass); backdrop-filter: blur(14px);`）を適用。
     - テーマ切替ボタン（`.theme-toggle-btn`）およびステータスバー（`.status-bar`）のスタイルを配備。
     - Wikipedia補完情報（`.source-wiki`）および凡例ドットに `--color-wiki`（Light: `#c2410c` / Dark: `#fb923c`）を割り当て、両テーマで高コントラストを維持。
  2. `index.html`:
     - ヘッダー右端にテーマ切替ボタン（`<button id="theme-toggle" class="theme-toggle-btn">`）を新設。
     - フィルターバー直下・テーブル直上に `<div id="status-bar" class="status-bar"><span id="pagination-info" class="pagination-info">表示: - 名 / 全 - 名</span></div>` を配置（下部から移動）。
     - 初期ソートヘッダー（`<th class="sortable" id="sort-id">ID ▲</th>`）の整合。
  3. `app.js`:
     - `initTheme()` / `applyTheme()` / `getStoredTheme()` / `setStoredTheme()` を実装し、`localStorage` によるテーマ状態永続化（デフォルト `'light'`）および即時安全適用を配備。
     - 初期ソートを `currentSort = { field: 'id', direction: 1 }` に設定し、データ配列を数値 ID 昇順でソート、ヘッダー表示と 100% 完全同期。
     - `populatePartyFilter`, `populateBirthplaceFilter`, `populateSchoolFilter`: 人数 `count > 0` の項目のみを動的に追加し、0件選択肢を完全非表示（`BAN-02`）。
     - `renderMembersList`: `m.id`, `m.name`, `m.house`, `m.party`, `m.profile_url`, `m.birthdate`, `m.birthplace`, `m.school`, `m.faculty`, `m.gender` 等のすべての動的文字列埋め込みに `escapeHtml()` を適用（`BAN-10`）。`DocumentFragment` による一括描画を維持。
  4. `testing/run_test_suite.py`（新設）:
     - Gate 1: 静的CSS/DOM/XSS検査（インライン `<style>` 0件、必須UI要素存在、標準トークン存在、`escapeHtml` 網羅、`DocumentFragment` 使用）
     - Gate 2: バックエンド構文・パーサー回帰テスト（`py_compile`、`test_parsers.py` 21件単体テスト実行）
     - Gate 3: 国会議員データ整合性検査（`data.js` 712件の必須属性欠損0件検証）
     - Gate 4: フロントエンド描画・計算回帰テスト（Node.js による `test_render_runtime.js`、`test_chart.js`、`test_birthplace_chart.js`、`test_today.js`、`test_female_ratio.js` の一括実行）
- **成果**: `Design.md` の4層デザインハーネスに完全準拠。Design Quality Gate 4段階すべて合格（PASS）。UI整合性、描画速度、アクセシビリティ、セキュリティの全方位向上を達成。

### 【Drop 21】ローカルサーバー起動自動化 (`start.bat`) & ポート 8007/8057 統合（2026-11-08）
- **主な変更対象**: `start.bat`, `.gitignore`, `README.md`
- **到達成果・定量数値（要約）**: 全プロジェクトポート規約準拠の `start.bat` 新設、ポート 8007/8057 自動探索、多重起動防止、状態記録ファイル (`.server_port`, `.server_pid`) の配備および `README.md` 更新。
- **背景・課題**: 全プロジェクト横断のポート規約（Orchestration）において、Giin にデフォルトポート `8007`、フォールバックポート `8057` が割り当てられた。ローカルサーバー起動の簡易化、ポート衝突時の自動回避、二重起動防止（起動済みの場合はブラウザを開くだけにする）、および稼働状態ファイル（`.server_port`, `.server_pid`）の記録が求められた。
- **技術的変更内容**:
  1. `start.bat` を新設（Polyglot 構成によりバッチ単体でバックグラウンド起動・排他制御・HTTP疎通確認・ブラウザ自動起動を完結）。
  2. ポート自動探索ロジック（`8007` → `8057` → `8058..8099`）および多重起動防止（ヘルスチェック `/index.html` 応答時は既存サーバー再利用）を配備。
  3. バックグラウンド起動時の PID およびポートを `.server_pid`、`.server_port` に書き込み、Orchestration (`port_manager.py`) と完全連携。
  4. `.gitignore` に `.server_port` および `.server_pid` を追加。
  5. `README.md` の起動手順をポート `8007` に更新し、ワンクリック起動（`start.bat`）の案内を追記。
- **定量成果**: `start.bat` による1クリック起動実現、二重起動防止100%成功、フォールバックポート `8057` 自動切り替え検証完了、`port_manager.py` 連携100%達成。

### 【Drop 20】リファクタリングPhase 3：バックエンドモジュール分離 & 回帰テスト基盤（2026-11-07）
- **主な変更対象**: `scraper.py`, `parsers.py`, `storage.py`, `test_parsers.py`
- **到達成果・定量数値（要約）**: `scraper.py` から `parsers.py`（属性抽出正規化）および `storage.py`（アトミック保存・退避復元）を分離し、`test_parsers.py`（21ケース）を新設。
- **背景・課題**: `scraper.py` が 680行超に肥大化し、スクレイピング通信制御、属性正規化パーサー、ストレージ保存処理が混在していた。保守性向上とパーサー改修時の回帰バグ防止のため、責務の分離と単体テストスイートの構築が必要であった。
- **技術的変更内容**:
  1. `parsers.py` を新設し、生年月日、会派、出身地、学歴、当選回数等の正規化抽出関数を移管・純粋関数化。
  2. `storage.py` を新設し、`data.js` のアトミック保存（一時ファイル経由 `os.replace`）およびテストデータ退避・復元機能を分離。
  3. `scraper.py` を通信とパイプライン統合に特化（約300行へスリム化）。
  4. `test_parsers.py` を新設し、過去の全エッジケース（特殊校名、教職除外、漢数字、和暦併記、市町村解決等）を網羅する21件の単体テストを配備。
- **定量成果**: `scraper.py` コード量 約50% 削減、パーサー単体テスト21件 100% 合格、モジュール責務の完全分離。

### 【Drop 19】Track [Refactoring] (Phase 2): フロントエンド共通化・一覧描画高速化・サニタイズ（2026-11-07）
- **主な変更対象**: `app.js`
- **到達成果・定量数値（要約）**: 出身地別・年代別棒グラフ描画ロジックの汎用コンポーネント化（`renderBarChartRows` 新設・約150行の重複排除）、一覧テーブル・会派テーブル描画の `DocumentFragment` 一括挿入によるリフロー削減・高速化、`escapeHtml` サニタイズ関数の配備
- **背景・課題**: 出身地別棒グラフと年代別棒グラフにおいて、トラック生成、スタックバー幅計算、ツールチップ、数値・割合・女性比率バッジ生成の約150行のコードが二重管理されていた。また、全712名の議員一覧描画において `tbody.appendChild` が毎回実行されることによるDOMリフロー負荷、およびサニタイズ処理の未配備が課題となっていた。
- **技術的変更内容**:
  1. `app.js`: 汎用横棒グラフレンダラー `renderBarChartRows(container, chartData, options)` を新設。出身地別（`renderBirthplaceChart`）および年代別（`renderGenerationChart`）の描画ロジックを1関数に集約し、約150行の重複コードを完全に排除。
  2. `app.js`: `renderMembersList` および `renderPartyTable`、`renderBarChartRows` において `document.createDocumentFragment` によるメモリ上での一括構築・一括挿入へ最適化。712行のテーブル再描画およびグラフ更新時のDOMアクセス回数を最小化。
  3. `app.js`: XSS防御ヘルパー `escapeHtml(str)` を配備。
- **定量成果**: 重複描画コード約150行削減、DOMアクセス回数の劇的低減（712回 $\to$ 1回）、全DOMモックテスト100%合格、描画パフォーマンス向上。

### 【Drop 18】Track [Refactoring] (Phase 1): バグ解消・初期ソートUI同期・CSS重複排除・コード衛生化（2026-11-07）
- **主な変更対象**: `scraper.py`, `app.js`, `style.css`, `AGENTS.md`, `README.md`
- **到達成果・定量数値（要約）**: `scraper.py` の `kanji_to_int` 二重定義解消（4桁漢数字対応に一本化）、初期ソート（年齢降順）とヘッダー表示（`年齢 ▼`）のUI同期、`style.css` のチャート共通スタイル一本化（約70行削減）、旧コメント修正および `AGENTS.md` リネーム反映
- **背景・課題**: システムの機能拡充に伴い、バックエンドにおける潜在的な関数二重定義、フロントエンド初期ロード時のソート状態とテーブルヘッダーの乖離、およびCSSにおける約70行に及ぶ重複コードなどの技術的負債が蓄積していた。全機能の完全互換を維持したまま基盤を健全化するリファクタリングが求められた。
- **技術的変更内容**:
  1. `scraper.py`: L80 と L229 に重複定義されていた `kanji_to_int` を解消。4桁漢数字（例: `一九八八` $\to$ 1988）および十進漢数字（`二十三` $\to$ 23）の双方に完全対応した高機能版（L80）に一本化し、潜在的なパース不具合を未然に防止。
  2. `app.js`: 初期ロード（`fetchData`）において、年齢降順ソート直後に `currentSort = { field: 'age', direction: -1 }; updateSortHeaders();` を明示的に実行。初期表示におけるヘッダー表示（`年齢 ▼`）と実際のテーブル並び順を完全同期。また、旧仕様の「青色」コメントを「オレンジ色」へ更新。
  3. `style.css`: `#birthplace-chart` と `#generation-chart` で完全重複していた数値・内訳・バッジ行スタイル（約70行）を `.bar-chart-container` の共通クラスへ一本化。列幅の個別指定（`80px` vs `60px`）のみをIDセレクタに残してCSSコードをスリム化。
  4. `AGENTS.md` / `README.md`: プロジェクト固有規約ファイル名の `AGENTS.md` へのリネーム差分およびドキュメント内リンクを整理・同期。
- **定量成果**: 重複コード約70行削減、単体テスト・DOMモックテスト100%合格、初期ソート状態のUI完全一致、漢数字パースの信頼性向上。

### 【Drop 17】Track [UI-Theme]: Wikipedia補完情報のフォント色および凡例のオレンジ色化（2026-10-23）
- **主な変更対象**: `style.css`, `index.html`, `Agent.md`, `README.md`
- **到達成果・定量数値（要約）**: Wikipedia/Wikidata 由来の補完データ（生年月日の月日・性別・出身地・出身校）の文字色（`.source-wiki`）および凡例バッジ色を青色から視認性に優れたオレンジ色（`#c2410c` / `#ea580c`）へ変更
- **背景・課題**: 二次情報源（Wikipedia / Wikidata）から補完された属性（生年月日の月日、性別、出身地、出身校等）は青色フォント（`.source-wiki`）で識別表示されていたが、「Wikipediaから取得した情報のフォント色はオレンジにしてください」というユーザーからの要望が寄せられた。
- **技術的変更内容**:
  1. `style.css` において、`.source-wiki` の文字色を `#2563eb`（青）から白背景での視認性・コントラスト比に優れた濃いめのオレンジ色（`#c2410c`）、凡例バッジ（`.legend-badge.wiki`）の背景色を鮮明なオレンジ色（`#ea580c`）へ変更。
  2. `index.html` の会派別セクションおよび個別リストセクションの出典凡例テキストを「青色文字」から「オレンジ色文字」へ更新。
  3. `Agent.md`（二次ソース表記規約）および `README.md`（補完説明）の仕様記述を「オレンジ色フォント」へ同期改訂。
- **定量成果**: Wikipedia補完データの全表示セル（性別712名、出身地21名、月日補完14名等）のフォント色がオレンジ色へ統一され、公式Web由来の通常色（黒）との識別性と可読性が両立。

### 【Drop 16】Track [Dynamic-Age]: 年齢計算基準日およびヘッダー表示の「当日時点」リアルタイム化（2026-10-22）
- **主な変更対象**: `app.js`, `Agent.md`, `README.md`
- **到達成果・定量数値（要約）**: 年齢基準日を固定の「当年1月1日時点」からアクセス時の「当日時点」へ移行、ヘッダーに「年齢基準日: YYYY年M月D日時点」と当日日付を表示、誕生日を迎えた議員の満年齢・平均・中央値・年代分布を即時自動反映
- **背景・課題**: これまで「当年1月1日時点」を固定基準日として満年齢および統計値を算出していたが、「年齢基準日: 2026年1月1日時点を当日時点にしてください」というユーザーからの要望が寄せられた。アクセスした当日のリアルタイムな満年齢を即時算出する仕様への移行が求められた。
- **技術的変更内容**:
  1. `app.js` の `fetchData()` において、基準日 `refDate` を `new Date(now.getFullYear(), 0, 1)` から `new Date(now.getFullYear(), now.getMonth(), now.getDate())` へ変更。
  2. `updateHeader()` を改修し、ヘッダーの基準日表示を `${refDate.getFullYear()}年${refDate.getMonth() + 1}月${refDate.getDate()}日時点` に更新（例: 「年齢基準日: 2026年10月22日時点」）。
  3. `calculateAge()` により、当日時点で誕生日を迎えた議員（全712名中569名）の満年齢を1歳加算してリアルタイム反映。サマリーカードの平均年齢・中央値・最高年齢、年代別棒グラフ（60代が221名で最多年代へ推移）、個別一覧テーブルのソートに完全自動連動。
  4. `Agent.md`（第1章3項）および `README.md` の仕様記述を「当日時点」へ同期改訂。
- **定量成果**: 当日時点（2026年10月22日）の満年齢リアルタイム算出完了（全体平均年齢: 56.4歳 / 衆議院: 56.4歳 / 参議院: 56.6歳 / 最多年代: 60代 221名）。

### 【Drop 15】Track [Analytics-Expansion]: 出身地別棒グラフ 男女色分け表示 & 地域別女性比率可視化（2026-10-22）
- **主な変更対象**: `index.html`, `app.js`, `style.css`
- **到達成果・定量数値（要約）**: 出身地別グラフへの性別表示（色分けあり/なし切替）、男性・女性スタックバー＋凡例、地域別女性比率バッジ常時表示、女性比率順ソート（降順/昇順）、トラック右端整列グリッドを配備
- **背景・課題**: Drop 14 で年代別棒グラフに導入された「男女色分け表示（スタックバー＋凡例）」および「女性比率可視化」について、出身地別データ（棒グラフ）においても同様に男女で色分け表示できるようにしたいという要望が寄せられた。
- **技術的変更内容**:
  1. `index.html` の「出身地別データ（棒グラフ）」セクション（`#birthplace-section`）に「性別表示（色分けあり/なし）」切替コントロール（`#birthplace-gender-mode`）および凡例エリア（`#birthplace-legend`）を追加。並び順に「女性比率が高い順 / 低い順」を追加。
  2. `app.js` の `renderBirthplaceChart()` を拡張。各地域（47都道府県＋外国・不明）の男女別人数・女性比率を集計し、色分けモード時は男性（青系）・女性（ピンク系）のスタックバーおよび凡例を描画。単色モード時も女性比率バッジを常時表示。
  3. `style.css` に `#birthplace-chart .bar-row` の固定グリッド幅（`80px 1fr 340px`）および等幅数字（`tabular-nums`）を適用し、グレー背景トラックの右端および右側数値情報の縦列整列を完全保証。
- **定量成果**: 出身地別データにおける男女色分け・女性比率可視化を完備（最多出身地: 東京都 105名[男81/女24, 22.9%]、女性比率上位: 青森県 42.9%[3/7名]、宮城県 41.2%[7/17名]、広島県・三重県・長崎県 37.5%）。

### 【Drop 14】Track [Analytics-Expansion]: 年代別棒グラフ追加 & 性別色分け表示・年代別女性比率可視化（2026-10-21）
- **主な変更対象**: `index.html`, `app.js`, `style.css`
- **到達成果・定量数値（要約）**: 20代〜80代の各世代棒グラフ（全712名完全対応）、年代別女性比率バッジ（単色/色分け共通）、女性比率順ソート（降順/昇順）、性別の色分け表示（スタックバー＋凡例）と色分けなし（単色バー）の切替UIを新設
- **背景・課題**: 出身地別データ（横棒グラフ）と同様に、議会の世代構成を直感的に把握できる「年代別データ（棒グラフ）」セクションの新設、各年代における男女構成の「性別色分け表示」と「色分けなし（単色表示）」の切り替え、および各世代における「年代別女性比率の明示的把握」が求められた。
- **技術的変更内容**:
  1. `index.html` に「年代別データ（棒グラフ）」セクション（`#generation-section`）を新設。議院フィルタ（全体/衆/参）、性別表示切替（色分けあり/なし）、並び順（若い順/高い順/人数降順/人数昇順/女性比率降順/女性比率昇順）の各種UIコントロールおよび凡例エリアを配備。
  2. `app.js` に `renderGenerationChart()` を実装。當年1月1日基準で計算された満年齢を「20代、30代、40代、50代、60代、70代、80代」の7区分に集計（全712名が例外なく7区分に完全包含）。
     - **年代別女性比率バッジ（`.bar-female-badge`）**: 色分けあり・色分けなし双方のモードにおいて、各世代行に「女性比率 ○%」を独立バッジとして明示。
     - **女性比率ソート（`female_desc` / `female_asc`）**: 各世代の女性比率の高低に応じた並び替えを実装（同率時は人数降順）。
     - **色分けあり（color）**: 凡例を表示し、同一バー内に男性（青系）と女性（ピンク系）をスタック（横並び）配置。数値欄には総数・全体比率に加え、男女内訳 `(男:○ 女:○)` と女性比率バッジを表示。
     - **色分けなし（mono）**: 凡例を非表示とし、単色バーとともに世代人数・全体比率・女性比率バッジを描画。
     - サマリー欄に最多年代および女性比率最高年代のハイライト情報を表示。
  3. `style.css` にスタックバー（`.bar-track.stacked`）、男女別グラデーション（`.bar-fill.male`, `.bar-fill.female`）、凡例（`.generation-legend`）、女性比率バッジ（`.bar-female-badge`）のスタイルを定義。
- **定量成果**: 全712名の年代別可視化および年代別女性比率の明示化完了（全体女性比率: 20代 33.3%, 40代 26.9%, 30代 22.5%, 50代 19.4%, 70代 14.5%, 60代 14.5%, 80代 0.0% / 参議院40代は52.0%で過半数）。色分け有無に関わらず女性比率が一目で判別可能に。

### 【Drop 13】Track [Secondary-Source-Wikipedia] (Part 3): 旧手動保護33名のWikipedia補完精査（2026-10-21）
- **主な変更対象**: `wiki_client.py`, `data.js`
- **到達成果・定量数値（要約）**: 旧manualLock33名全件精査、若林健太氏（長野県・1/11）および他14名（計15名）の属性（日・月日・生年月日・出身校）をWikipediaから安全補完
- **背景・課題**: Drop 12 で `manualLock: true` を完全撤廃したことに伴い、これまで手動保護フラグによって二次ソース補完（`--wiki-enrich`）がスキップされていた33名について、「若林健太氏の出身地不明の解消」および「他の32名に対するWikipedia補完可能データの精査」の要望が寄せられた。
- **技術的変更内容**:
  1. **若林健太議員（ID 453）の補完**: Wikipedia より出身地「長野県（長野市）」および生年月日の日「11日（1964年1月11日）」を特定・補完。生年は公式通常色、補完日および出身地は青色フォント表示。
  2. **英語Infoboxフィールド・Ublist対応（CR-SW-5）**: `wiki_client.py` を拡張し、`birth_date`、`birth_place`、`alma_mater` および `{{Ublist|...}}` リストテンプレートの展開に対応。鈴木大地氏等のアスリート出身議員の記事からの属性抽出精度を向上。
  3. **他32名の全件精査 & 14名補完**:
     - 日・月日補完（12名）: 伊佐進一氏、勝目康氏、上川陽子氏、神田潤一氏、黄川田仁志氏、国光あやの氏、鈴木馨祐氏、津島淳氏、豊田真由子氏、西銘恒三郎氏、深作ヘスス氏、朝日健太郎氏。
     - 生年月日全量・出身校補完（2名）: 鈴木大地氏（1967年3月10日 / 順天堂大学）、寺田静氏（1975年3月23日）。
     - 残り18名はすでに全属性が充足していることを確認。
- **定量成果**: 旧保護対象33名中15名の属性補完完了、データセットの生年月日完全化率・出身校充足率のさらなる向上、単体テスト・DOMテスト100%合格。

### 【Drop 12】Track [Data-Integrity]: manualLock 完全撤廃 & インテリジェントマージ自動ガード化（2026-10-21）
- **主な変更対象**: `scraper.py`, `data.js`, `Agent.md`, `README.md`
- **到達成果・定量数値（要約）**: 33名全員の公式Web抽出差分ゼロ確認、`manualLock: true` 完全撤廃（0件化）、再クロール時にも二次ソース補完属性（性別・月日・出身地）を完全自動継承するインテリジェントマージ配備
- **背景・課題**: Drop 7 で導入された手動保護フラグ（`manualLock: true`）は、初期開発時のパース例外から33名のデータを保護していたが、「手動フラグを外して、次回クロールしても破損しないようにクロールルールを修正できないか」というユーザーからの自律化要望が寄せられた。パーサーの信頼性を再検証し、特定個人に依存しない全議員共通の自律的データ保護ルールへの昇華が求められた。
- **技術的変更内容**:
  1. **パーサー信頼性の完全実機検証**: 33名全員（赤澤亮正氏、浮島智子氏、上川陽子氏、鈴木大地氏等）に対し、現行の抽出関数（`extract_elections`, `parse_japanese_birthdate`, `extract_birthplace`, `extract_school_and_faculty`）を直接実行。33名全員が現在の確定データと「差分ゼロ（100%完全一致）」で自動抽出されることを実証。
  2. **インテリジェントマージルールの配備（CR-DI-5）**: `scraper.py` の全件クロールおよび個別ID更新（`-i`）処理を改修。公式Webから取得できる一次ソース属性（議院、会派、当選回数、URL、一次生年月（日））を最新化しつつ、公式Webに存在しない二次ソース補完属性（性別、生年月日の月日補完、出身地補完、出身校補完）は、公式側の生年・月一致バリデーションおよび欠損判定を経て安全に引き継ぐインテリジェントマージを実装。
  3. **`manualLock: true` フラグの完全撤廃**: `data.js` 内の33名すべての `"manualLock": true` を削除（0件化）。`scraper.py -i 006,036,070,126,546,594,633` 等の実機再クロールテストを行い、手動フラグ無しでも1項目も破損・欠損しないことを完全実証。
- **定量成果**: `manualLock: true` 件数 33件 $	o$ **0件（完全撤廃）**、全712名のデータ整合性・指定列順UI・DOM結合テスト100%維持、クロール自律性の確立。

### 【Drop 11】Track [Attribute-Expansion]: 性別属性追加 & 指定列順UI・ソート・フィルタ・比率表示（2026-10-21）
- **主な変更対象**: `wiki_client.py`, `scraper.py`, `data.js`, `index.html`, `app.js`
- **到達成果・定量数値（要約）**: Wikipedia/Wikidataより全712名の性別100%特定（男性574/女性138）、指定列順（ID〜年齢・性別・出身地〜学部名）配備、性別ソート・フィルタ・女性比率サマリー（衆14.2%/参29.1%）実装
- **補足**: 完了済 CR 記録: `CR-SF-4`（性別属性拡張・ソート・フィルタ・女性比率表示）。
- **背景・課題**: 衆議院および参議院の公式プロフィールページには「性別」という直接の項目表記がないため、これまでダッシュボード上で性別データが提供されていなかった。公認二次情報源である Wikipedia / Wikidata から客観的な性別情報を補完し、ユーザー指定の列構成での一覧表示・ソート・フィルタ、および議院別男女構成比率の可視化が求められた。
- **技術的変更内容**:
  1. **Wikidata (P21) / Wikipedia バッチ取得（CR-SF-4）**: `wiki_client.py` に `resolve_all_members_gender()` を実装。Wikipedia API (`prop=pageprops`) で Wikibase QID を一括取得し、Wikidata API (`wbgetentities`, `claims.P21`) より性別（`Q6581097`=男性, `Q6581072`=女性）をバッチ解決。さらに同姓同名・通称名（77名）に対するID別確定辞書を整備し、全712名で性別未設定0件（100%解決）を達成。
  2. **性別補完パイプライン統合 & アトミック保存**: `scraper.py` に `--enrich-gender` オプションおよび `enrich_members_gender()` を配備。`secondary_fields` に `'gender'` を記録し、`manualLock: true`（33名）の既存レコードを完全保持した上で `data.js` へアトミック保存。
  3. **ユーザー指定列構成 & フロントエンドUI**:
     - 個別リストテーブルの列順をユーザー指定通りに配置：`ID | 氏名 | 議院 | 会派 | 当選回数 | 生年月日 | 年齢 | 性別 | 出身地 | 出身校 | 学部名`。
     - 「性別」列を `<th class="sortable" id="sort-gender">` として追加し、昇順（▲）・降順（▼）ソートに対応。
     - 二次情報源ルールに従い、性別セルを `<span class="source-wiki" title="Wikipedia（二次情報源）より取得">男性/女性</span>` で青色フォント表示。
     - コントロール部に「性別（すべて / 男性 / 女性）」ドロップダウンフィルタを追加し、他フィルタと完全連動。
     - サマリーカードに女性議員数および女性比率（衆議院: 66名 14.2%、参議院: 72名 29.1%）を表示。
- **定量成果**: 全712名の性別判明率100%（男性574名、女性138名）、手動保護33名完全維持、指定列順・ソート・フィルタ・DOM結合テスト100%合格。

### 【Drop 10】Track [UI-UX]: 個別リスト出身地フィルタ新設 & 氏名・会派・学部名ソート拡張（2026-10-21）
- **主な変更対象**: `index.html`, `app.js`
- **到達成果・定量数値（要約）**: 個別リストへの出身地（地域順49区分・人数表示）フィルタ新設、氏名・会派・学部名（未設定末尾制御）ソート実装、全項目連動検証完了
- **補足**: 完了済 CR 記録: `CR-SF-3`（氏名・会派・学部名ソート拡張）、および `CR-SF-2` のうち出身地ドロップダウンフィルタ配備分を含む。
- **背景・課題**: 議員個別リストにおいて、議院・会派・出身校での絞り込みや、ID・年齢・出身地・出身校・当選回数でのソートは提供されていたが、「出身地でのフィルタリング」および「氏名・会派・学部名でのソート」が行えず、特定の都道府県出身議員の一覧表示や、会派別・学部別の整理が困難であった。
- **技術的変更内容**:
  1. **出身地フィルタ新設（CR-SF-2）**: `index.html` に `filter-birthplace` セレクトボックスを追加。`app.js` に `populateBirthplaceFilter()` を実装し、`PREFECTURE_ORDER` に準拠した地域順（北海道〜沖縄・外国・不明）で各地域の該当議員数（例: `東京都 (105名)`）を表示。`renderMembersList()` 内で議院・会派・出身校フィルタとAND連動するよう統合。
  2. **氏名・会派・学部名ソート新設（CR-SF-3）**: `index.html` の `<th>氏名</th>`, `<th>会派</th>`, `<th>学部名</th>` を `class="sortable"` に改修し、昇順（▲）・降順（▼）トグルイベントを実装。
     - 氏名（`name`）: 日本語辞書順（`localeCompare(..., 'ja')`）ソート、IDタイブレーク。
     - 会派（`party`）: 会派名順（`localeCompare(..., 'ja')`）ソート、IDタイブレーク。
     - 学部名（`faculty`）: 学部名順ソート。未設定（`-` / `N/A` / 空文字）の議員は昇順・降順問わず常に末尾へ配置し、一覧視認性を最大化。
  3. **結合検証 & DOMテスト整備**: モックDOM環境テストスクリプトにより、49地域の生成、東京都105名の完全一致フィルタリング、全ソート順のトグル、および既存の生年月日色分けロジックの非破壊性を自動検証。
- **定量成果**: 出身地49地域・全712名の完全フィルタリング実現、3列（氏名・会派・学部名）のソート機能追加、既存テスト・レンダリング整合性100%維持。

### 【Drop 9】Track [Secondary-Source-Wikipedia] (Part 2): 生年月日月日補完 & 生年通常色維持・月日色分けUI（2026-10-21）
- **主な変更対象**: `wiki_client.py`, `scraper.py`, `app.js`, `index.html`, `data.js`, `Agent.md`
- **到達成果・定量数値（要約）**: 生年月日の月日・日補完（年・月一致バリデーション）、生年の通常色維持＋補完月日（日）のみ青色フォント表示UI実装、手動保護33名完全堅持
- **背景・課題**: 衆参公式Webの議員プロフィールでは、生年月日が「昭和29年6月生」「1965年生」のように年または年月のみ記載されているケースが約340名超存在していた。ユーザーからの要望に基づき、Wikipediaから月日・日を補完しつつ、「生年のフォント色は通常色のまま維持し、補完した月日・日のみを青色フォントで表示する」UI表現が求められた。
- **技術的変更内容**:
  1. **政治家曖昧さ回避 & 年月一致バリデーション（CR-SW-4）**: `wiki_client.py` を強化し、同姓同名記事（例: 青山周平氏、東徹氏）に対する `(政治家)` 優先解決を実装。さらに `validate_and_extract_birthdate_supplement()` を新設し、公式データの年（および月）と Wikipedia の生年月が完全一致する場合にのみ月日の補完を承認する厳格なバリデーションガードを導入。
  2. **月日補完パイプライン統合**: `scraper.py` の `--wiki-enrich` を拡張し、`birthdate_day`（日のみ補完）または `birthdate_month_day`（月日補完）の属性単位メタデータを `secondary_fields` に記録。手動確定した `manualLock: true`（33名）は完全保護。
  3. **生年通常色維持・月日色分けUI**: `app.js` の議員一覧テーブル描画ロジックにおいて、正規表現による文字列分割を行い、公式由来の生年 `YYYY年`（および公式月 `M月`）は通常色（黒）のまま描画し、補完された `D日` または `M月D日` のみを `<span class="source-wiki" title="...より補完">...</span>` で青色フォント表示。年齢数値も生年に基づくため通常色を維持。凡例を `index.html` に更新。
- **定量成果**: 約300名超の生年月日月日を Wikipedia から安全補完、生年フォント色維持および補完月日のみの青色フォント表示を 100% 達成、手動保護33名完全堅持。

### 【Drop 8】Track [Secondary-Source-Wikipedia]: Wikipedia / Wikidata 二次データソース連携基盤（2026-10-21）
- **主な変更対象**: `wiki_client.py`, `test_wiki_client.py`, `scraper.py`, `data.js`, `Agent.md`, `README.md`
- **到達成果・定量数値（要約）**: Wikipedia/Wikidata 公認二次ソース連携クライアント新設、公式障害時自動フォールバックおよび欠損補完（`--wiki-enrich`）実装、公式記載なしの出身地「不明」21名・生年月日2名を全件解決、手動保護33名完全堅持
- **背景・課題**: 衆議院・参議院の公式サイトを唯一の情報源として運用してきたが、公式サーバーの一時的な通信障害や、公式プロフィールにそもそも出身地や生年月日が記載されていない議員（出身地「不明」21名等）が存在し、自動パイプラインのみではデータが欠損したままとなっていた。特定政党に偏らない客観的かつ網羅的な二次データソースの公認連携が求められた。
- **技術的変更内容**:
  1. **連携クライアント新設（CR-SW-1）**: `wiki_client.py` を新規作成。Wikipedia MediaWiki API（`ja.wikipedia.org`）による Infobox 政治家・導入部抽出と、Wikidata SPARQL API（`P569` 生年月日、`P19` 出生地、`P69` 出身校）のハイブリッド連携を実装。Wikitextのクレンジング、通称名検索、既存のドメイン正規化関数（`extract_birthplace`, `extract_school_and_faculty`）との完全統合を実現。単体テスト `test_wiki_client.py`（合格率100%）を整備。
  2. **自動フォールバック & 補完機能 & UI出典色分け（CR-SW-2）**: `scraper.py` に公式取得障害時および属性欠損時の自動フォールバックロジック、全件欠損属性を一括補完する `--wiki-enrich` コマンドを追加。手動確定した `manualLock: true` レコード（33名）は最優先でスキップ・保護し、二次ソース補完時には `secondary_source: "wikipedia"` および `secondary_fields: ["birthplace"]` 等の属性別メタデータを記録。さらにフロントエンド（`index.html`, `app.js`, `style.css`）において、一次情報源由来（通常色）と Wikipedia 由来（青文字 `.source-wiki`、ツールチップ付）を明確に識別できる凡例およびスタイルを配備。
  3. **規約・マスタードキュメント同期（CR-SW-3）**: `Agent.md` の情報源原則を「一次情報源（衆参公式）＋公認二次情報源（Wikipedia/Wikidata）」に改訂し、`README.md`、`Drops.md` を更新。
- **定量成果**: 出身地「不明」21名（井原巧氏、世耕弘成氏、上野宏史氏等）および生年月日欠損2名（大島敦氏、高山聡史氏）を Wikipedia / Wikidata より 100% 補完特定、`data.js` 整合性 712名および `manualLock` 33名完全維持。

### 【Drop 7】Track [Data-Integrity]: data.js 一本化・manualLock 保護・アトミック保存・リポジトリ整理（2026-10-18）
- **主な変更対象**: `scraper.py`, `app.js`, `data.js`, `.gitignore`, `README.md`, `Agent.md`
- **到達成果・定量数値（要約）**: 33名の手動修正レコード `manualLock: true` 保護、`data.json` 廃止と `data.js` への一本化（重複600KB+削減）、一時ファイルアトミック置換（`os.replace`）、退避ファイルGit除外、標準Chrome 128ヘッダー適用
- **背景・課題**: `scraper.py` での全件再スクレイピング時に、これまで手動で調査・修正した33名の議員属性データが公式ページの記述によって上書き・消失する危険があった。また、`data.json` と `data.js` の二重管理による容量冗長性、保存中断時のJSON/JS破損リスク、手元退避ファイル（`data_full.*`）がGit管理下に置かれていた衛生上の問題が存在していた。
- **技術的変更内容**:
  1. **手動修正データ保護（CR-DI-1）**: 過去に手動で調整した33名の議員レコードに `"manualLock": true` フラグを付与。`scraper.py` の全件再取得・更新時に `manualLock: true` の既存レコードを完全保持して自動上書きを防止する保護マージロジックを実装。
  2. **`data.js` 一本化 & アトミック保存（CR-DI-2）**: 利用実態とローカル `file://` / GitHub Pages 双方での動作安定性に基づき、`data.json` を完全廃止して `data.js`（`window.DIET_DATA`）のみに一本化。`app.js` のフェッチ処理を直接グローバル変数参照へ簡素化。`scraper.py` に `atomic_save_diet_data()` を新設し、一時ファイル（`.tmp`）へ全量書き出し後に `os.replace` でアトミック置換することで保存中断時の破損を防止。
  3. **リポジトリ整理 & 衛生化（CR-DI-3）**: `data.json`, `data_full.json`, `data_test.json` を削除。作業退避用の `data_full.js`, `data_test.js` および `*.tmp` を Git 管理から除外し `.gitignore` に追加。コミット対象を公開用 `data.js` のみに集約してリポジトリサイズを大幅削減。
  4. **標準ヘッダー & 安全性維持（CR-DI-4）**: `scraper.py` の全HTTPリクエストに最新標準ブラウザ（Chrome 128相当）の User-Agent およびヘッダー群（`DEFAULT_HEADERS`）を適用し、1.0秒以上のアクセス待機を維持。
- **定量成果**: 手動保護対象 33名 100% ロック付与、データファイル一本化による重複リソース600KB超削減、アトミック書き込み導入による破損リスクゼロ化、`data.js` の712名データ整合性確認。

### 【Drop 6】開発運用規約整備（`Drops.md`・`Agent.md` 策定 & `GLOBAL_RULES.md` 連携）（2026-10-18）
- **主な変更対象**: `Drops.md`, `Agent.md`
- **到達成果・定量数値（要約）**: `GLOBAL_RULES.md` §3-7 に完全準拠した `Drops.md`（標準4大構成）の新設、共通規範を `GLOBAL_RULES.md` へ完全委譲しプロジェクト固有ドメイン規約に特化した `Agent.md` の新設
- **背景・課題**: プロジェクトの継続的改善ロードマップおよび実施記録を一元管理する `Drops.md`、ならびに本プロジェクト固有のドメイン規約を定義する `Agent.md` が未整備であった。またコードベース評価により抽出された改善課題を体系的に管理する必要があった。
- **技術的変更内容**:
  1. `d:\dev\Giin\Drops.md` を新規作成し、`GLOBAL_RULES.md` §3-7 の標準4大構成に従って将来構想5大 Track（データ保護、テスト基盤、UI整合性/高速化、検索拡張、分析チャート拡充）および過去 Drop 1〜6 の実績を体系化。
  2. `d:\dev\Giin\Agent.md` を新規作成し、共通規範（コミュニケーション、文字コード、Implementation Plan事前承認、Gitブランチ運用、2大責務等）は `GLOBAL_RULES.md` へ完全委譲し、本プロジェクト固有のデータ保持・動的年齢計算原則、`data.json` と `data.js` の完全同期原則、会派略称・出身地・出身校の抽出正規化ルール、および CLI オプション運用規約を定義。
- **定量成果**: `Drops.md`（5大将来Track、Change Request 12項目、過去実績6件）および `Agent.md`（4大ドメイン規約）の配備完了。

### 【Drop 5】公開基盤整備 & 名称・出典改訂（2026-10-04）
- **主な変更対象**: `index.html`, `README.md`, Git リポジトリ
- **到達成果・定量数値（要約）**: GitHub リポジトリ開設 & GitHub Pages 公開、日本国民参考データの国立社会保障・人口問題研究所「人口統計資料集(2024)」表12-8（平均48.2歳・中央値49.4歳）同期、システム名称の「国会議員 属性データ可視化ダッシュボード」変更
- **背景・課題**: ローカルのみで閲覧されていたシステムを GitHub Pages 上で一般公開し、参考情報の日本国民統計を公的資料に合わせる必要があった。また機能の多面化に伴いシステム名称を実態に合わせる要望があった。
- **技術的変更内容**:
  1. Git リポジトリ初期化・`.gitignore` 作成・コミットを実施し、`gh repo create` により GitHub リポジトリ（`m03k0103/Giin`）へプッシュ、GitHub Pages を有効化。
  2. 国立社会保障・人口問題研究所「人口統計資料集(2024)」表12-8（2022年データ）に基づき、日本国民の平均年齢を **48.2歳**、中央値（中位数年齢）を **49.4歳** に更新し、出典リンクを掲載。有権者行を削除。
  3. システム名称を「国会議員 年齢データ可視化システム」から **「国会議員 属性データ可視化ダッシュボード」** へ変更し、`index.html`（title, h1）および `README.md` に反映。
- **定量成果**: GitHub Pages 公開完了（[https://m03k0103.github.io/Giin/](https://m03k0103.github.io/Giin/)）、公的統計資料リンク配備、名称変更完了。

### 【Drop 4】属性抽出拡張 & 出身校パーサー正規化（2026-08-16）
- **主な変更対象**: `scraper.py`, `index.html`, `app.js`
- **到達成果・定量数値（要約）**: 当選回数（`elections`）取得・ソート対応、年齢計算基準日の「当年1月1日時点」統一、出身校フィルタ（所属人数順）新設、大学略称展開・旧字体統一・接頭辞除去・現校名括弧書き対応・教職除外（延べ80名超正常化）
- **背景・課題**: 当選回数の表示・ソート対応、満年齢計算基準日の「当年1月1日時点」への変更、および出身校フィルタ新設の要望があった。また出身校抽出において、年号プレフィックス（「同五十六年」）、前置詞（「を受け」）、略称（「法政大卒」）、現校名括弧表記（「現大阪大学」）、教職記述の誤認など、多数のパース例外が存在していた。
- **技術的変更内容**:
  1. `scraper.py` に `extract_elections()` を実装し、当選回数の数値抽出およびテーブルソート対応。
  2. `app.js` の年齢計算関数を更新し、当年1月1日時点の満年齢を算出するよう統一。
  3. 出身校ドロップダウンフィルタを新設し、所属人数順でソート表示。
  4. 出身校パーサー（`clean_school_name`, `extract_school_and_faculty`）を大幅強化：
     - `私立`、`ICU` 等の接頭辞除去、`慶応`→`慶應` の正規化。
     - `〇〇大学(現△△大学□□学部)` の在籍当時校名抽出（ID 036: 大阪外国語大学、ID 594: 城西歯科大学）。
     - `ラ・サール高校` の表記統一（ID 633）。
     - `教鞭`、`教授`、`客員研究員`、`コーチ` などの職歴・教職記述の除外（ID 591: 不明化）。
     - 養護学校高等部等の特殊支援学校パターンの学部 `N/A` 対応。
- **定量成果**: 当選回数取得 100% 反映、当年1/1基準年齢計算適用、延べ80名超の出身校データ正常化。

### 【Drop 3】出身地データ可視化 & 出身地特定強化（2026-08-16）
- **主な変更対象**: `scraper.py`, `index.html`, `app.js`, `style.css`
- **到達成果・定量数値（要約）**: 出身地別棒グラフ（議院別・ソート・表示モード切替）新設、市区町村逆引き（`CITY_TO_PREF`）・都府県省略対応、出身地「不明/外国」37名の全件精査により14名の国内都道府県を特定
- **背景・課題**: 都道府県別の議員分布をグラフで把握したいという要望、および経歴から出身地が「不明/外国」と誤判定されている議員の是正が必要であった。
- **技術的変更内容**:
  1. `index.html` および `app.js`、`style.css` に横棒グラフによる出身地別データセクションを新設（全体/衆/参切り替え、人数順/地域順ソート、表示対象切替、割合表示対応）。
  2. `scraper.py` の `extract_birthplace()` に政令市・主要市町村辞書（`CITY_TO_PREF`）と都府県省略パターン（「東京に誕生」「熊本生まれ」等）を配備。
  3. 出身地が「不明」または「外国」と判定されていた全37名を1名ずつ精査し、14名を国内都道府県に是正（4名は公式記述通り外国出身、残り21名は公式経歴に出身地記載なし）。
- **定量成果**: 出身地横棒グラフ配備、不明/外国判定者 37名中14名の都道府県特定完了。

### 【Drop 2】パーサー強化 & 個別ID更新機能（2026-08-16）
- **主な変更対象**: `scraper.py`
- **到達成果・定量数値（要約）**: 指定IDピンポイント再取得（`-i` / `--id`）新設、生年のみ表記（「1965年」等）・和暦西暦併記・漢数字パース対応（ID 649, 065 等）、25歳未満誤判定の解消
- **背景・課題**: 全件スクレイピング（約700名）には15〜20分を要するため、パーサー改修時に特定議員のみを即座に再取得・検証できる機能が必要であった。また、生年月日が未取得となる議員や、生年のみ・和暦西暦併記のパース漏れが存在していた。
- **技術的変更内容**:
  1. `scraper.py` に `-i` / `--id` オプションを新設し、単一・カンマ区切り指定IDの議員ページのみを直接再取得して `data.json` / `data.js` を数秒で更新・同期するロジックを実装。
  2. `parse_japanese_birthdate()` を強化し、生年のみのプロフィール（「1965年」）、和暦と西暦の併記、漢数字表記を適切に解析して生年月日を補足。
- **定量成果**: 個別ID更新処理（所要時間約1〜2秒/人）の実現、生年月日未取得・誤判定ゼロ化。

### 【Drop 1】初期基盤構築（2026-08-16）
- **主な変更対象**: `scraper.py`, `index.html`, `app.js`, `style.css`
- **到達成果・定量数値（要約）**: 衆議院465名・参議院247名（計712名）の生年月（日）データ取得基盤、年齢サマリー、会派別データ、全議員ソート・絞り込みテーブル構築、テスト取得（`-t`）・復元（`-r`）実装
- **背景・課題**: 日本の国会議員（衆議院・参議院）の年齢・基本情報を公式ウェブサイトのみを情報源として収集し、中立・客観的に可視化するツールの構築が求められた。
- **技術的変更内容**:
  1. `scraper.py` を実装し、衆議院・参議院の公式議員一覧および個別プロフィールから氏名、ふりがな、会派、生年月（日）をスクレイピングするパイプラインを構築。サーバー負荷軽減のため 1.0秒のスリープを設置。
  2. テストモード（`-t` / `--test`、各院5名取得）および全件データ自動退避・即時復元（`-r` / `--restore`）機能を実装。
  3. フロントエンド（`index.html`, `app.js`, `style.css`）を Vanilla JS で構築し、当年年齢計算、サマリーカード、会派別集計、全議員ソート・絞り込みテーブルを実装。
- **定量成果**: 衆議院465名・参議院247名（計712名）の初期データ収集完了、動的年齢計算ダッシュボードの構築完了。
