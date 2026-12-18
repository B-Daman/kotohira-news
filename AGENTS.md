# kotohira-news

表示名「ことひらいふ」。琴平町のニュース・イベント・キャンペーン・グルメ等を集約する静的サイト。2026-07-19 に GitHub Pages で公開し、2026-08-26 に https://kotohilife.com/ （Cloudflare Pages。push で自動デプロイ）へ移行した。GitHub Pages も残してある。

## Scope And Sources of Truth

- 表示部の正本は `index.html`。`index-legacy.html` / `index-redesign.html` / `index-redesign2.html` / `index-before-portal-sidebar-20260714.html` は旧版・比較用であり、通常の作業対象ではない。
- データは複数系統あり、それぞれ生成経路が異なる。**手編集せず生成元を経由する**:
  - Notion（イベント/キャンペーン/ニュース ほか。お店・団体・投稿・会場を含め計7DB）→ `scripts/fetch_notion.py` 経由で `notion-data.js` を再生成（GitHub Actions `.github/workflows/update-notion-data.yml` が毎時30分〈JST 6:30〜翌0:30。cron `30 21-23,0-15 * * *` UTC〉に自動実行し、内容が変わった回だけコミット・pushまで行う）
  - 早明浦ダム貯水率（香川県「かがわの水」。2026-11-29 に国交省の旧取得元の廃止を受けて切り替え）→ `scripts/fetch_dam.py` 経由で `dam-data.js` を再生成（GitHub Actions `.github/workflows/update-dam-data.yml` が1日1回＝03:00 UTC〈JST 12:00〉に自動実行し、県のページが替わっていればコミット・pushまで行う。平日更新の0時現在の値でリアルタイム値ではないため、表示側は必ず日時を明示する。国交省「川の防災情報」は定期的な自動収集を控えるよう明記しているので取得に使わない）
  - 琴平町お店DB（お店の営業カレンダー）→ Notion 3DBと同じ `scripts/fetch_notion.py` 経由で `notion-data.js` の `shops` キーを再生成（表示対象✓かつ画像ありのみ。画像はNotionネイティブアップロードのためassets/thumbsへローカル保存）。来月版は別の3列（来月のカレンダー／来月の更新月／来月の元投稿URL）→ `shops[].next` に入り、サイトの「来月」タブに出る。月替わりに今月分の列へ移すのは konpie-bot
  - 団体（2026-09-05にNotionへ移行）→ 団体DB「琴平町関連団体」＋投稿DB「関連団体の投稿」の2DBを同じ `scripts/fetch_notion.py` 経由で取得し、`notion-data.js` の `orgs` キーを再生成する。団体DBの表示対象✓のみ、投稿DBは全行対象（表示対象列が無い）で投稿URLのドメインからinstagram/x等を自動判定、note等のテキスト記事は団体DBのnoteプロフィールURLから自動導出したRSSで別途取得する。表示側（`index.html`のND定義）は`notion-data.js`の`orgs`があればそれを正とし、無ければ`registry.json`→`data.js`（**レガシー・フォールバック。以後は凍結し、新規団体の追加はNotion側でのみ行う**）に落ちる
  - こんぴらカレンダー（広報「ことひら」の誌面）→ `scripts/fetch_towncal.py --auto` が `update-notion-data.yml` の1段として毎月20日以降の09:00 JSTに翌月号を取り込み `towncal-data.js` の `issues[]` に追加（失敗時のみ人が手動実行）。行事CSV（`assets/towncal/events-YYYY-MM.csv`）は日曜の週次ランが `scripts/towncal_csv.py` で転記。詳細は `docs/こんぴらカレンダー自動更新_要件定義.md`
  - `udon-data.js` / `parking-data.js` / `links-data.js` / `experiences-data.js` / `cool-sweets-data.js` / `site-widgets-data.js` は手編集運用（現状把握、生成スクリプトは未確認）
- 画像は長辺1200pxのWebPに揃える。`fetch_notion.py` が取得時に圧縮し、`find_local_thumb` は
  同名ファイルがあれば `.webp` を優先する。手動で `assets/` に画像を足す場合も、
  数MBの原寸ファイルをそのまま置かない（閲覧者の通信量に直結する）
- `.env` / `.env.example` が直下に存在する。**中身は読み取らず、値を回答に表示しない。** GitHub Actions側ではNotionトークンをGitHub Secretsで参照する設計（ワークフローyaml上で確認済み）。

## Safe Static Verification

- `python scripts/fetch_notion.py` — Notionからデータ取得し `notion-data.js` を再生成（pip依存なし、README記載）。ただし外部API呼び出しを伴うため実行前に確認する。
- `index.html` をブラウザで開いての目視確認。

## Live Operations

- GitHub Actions によるNotionデータの自動取得・自動コミット・自動pushは無人で動いている。手動での `git push` は既存の自動更新と衝突しないよう `git status` / `git log` を確認してから行う。
- 公開リポジトリに個人情報・未公開の数値をコミットしないよう特に注意する（公開済み）。

## Project Shape

- `index.html` — 表示部の正本
- `registry.json` / `data.js` — 団体データの**レガシー・フォールバック（2026-09-05に凍結）**。団体の正本はNotion 2DB（琴平町関連団体／関連団体の投稿）に移行済みで、新規団体の追加・更新はNotion側でのみ行う。この2ファイルは`notion-data.js`の`orgs`が空の場合にのみ表示側が読みにいく保険として残す（手編集・スキル再生成の対象外）
- `notion-data.js` / `udon-data.js` / `parking-data.js` / `links-data.js` / `experiences-data.js` / `cool-sweets-data.js` / `site-widgets-data.js` / `towncal-data.js` / `dam-data.js` — 表示用データ（生成物または手編集、上記参照）
- `scripts/fetch_notion.py` — Notionデータ取得スクリプト
- `scripts/fetch_dam.py` — 早明浦ダム貯水率取得スクリプト（香川県「かがわの水」から1日1回取得。
  pip依存なし。www.pref.kagawa.lg.jp のみアクセス許可。読み方と取得元の経緯はスクリプト冒頭コメント参照）
- `scripts/image_utils.py` — 画像をWebPへ縮小・圧縮する共通処理（Pillowが無ければ無圧縮で続行）
- `scripts/compress_thumbs.py` — 既存画像を一括でWebP化する一回性スクリプト（2026-08-25実行済み）
- `scripts/fetch_towncal.py` — 🗓 こんぴらカレンダー月次更新スクリプト。町HPのPDF/画像URLからカレンダー面を取得し、
  assets/towncal/YYYY-MM.webp に変換保存、towncal-data.js の issues[] に追加する（--auto で広報一覧から自動判定）。`scripts/towncal_csv.py` は誌面画像から行事CSVを転記
- `assets/` — サムネイル・リンク・体験・手動画像
- 書類の置き場 — 要件定義書・設計書・ロードマップ・運用手順・各種調査・統合カレンダー要件定義は、このリポジトリの外（`..\kotohilife\site-docs\`・非公開）にある。2026-12-18 に `docs/` から移した。本書や各ファイルのコメントにある `docs/○○.md` はそこを指す。`docs/data/` だけはこのリポジトリに残る。**書類をこのリポジトリへ戻さない（公開されるため）**
- `docs/開発ダッシュボード.base.html` — 開発ダッシュボードの**編集元**（各文書タブ＝原本md注入マーカー「本文」＋手書きの「追補」）。
  `python scripts/build_dashboard.py` で `docs/開発ダッシュボード.html`（生成物・直接編集しない）を生成する
- `scripts/build_dashboard.py` — 開発ダッシュボードのビルド（pip依存なし。base内の `@MD`/`@CODE`/`@BUILT`/`@MTIME` マーカーへ原本・更新日を注入）
- `.github/workflows/update-notion-data.yml` — 日次自動更新ワークフロー
- `.github/workflows/update-dam-data.yml` — 早明浦ダム貯水率の自動更新ワークフロー（1日1回）
- `operator.html` / `contact.html` / `privacy.html` — 2026-09-05にindex.htmlのSPAビュー（`#operator`/`#contact`/`#privacy`）へ統合済み。
  本体はこれらではなくindex.html側の`operatorTabHTML`/`contactTabHTML`/`privacyTabHTML`。この3ファイルは
  旧URL直リンク対策の即時リダイレクト殻（`index.html#xxx`へ`meta refresh`＋JSで転送）として残している

## Development Notes

- **UIのスタイル数値を変更したら、`python scripts/verify_ui_styles.py "<セレクタ>"` で算出スタイルを実測し、書いた値が実際に反映されていることを確認する**（スクリーンショットの見た目だけで合格にしない）。変更したのに実測値が変わらない場合は、宣言自体が無効（例: `font:700 16px/1.4 inherit` はCSSとして無効で丸ごと無視される。2026-08-28に実害）。
- 実機での表示報告が修正後も変わらない場合、キャッシュや端末設定を疑う前に自分の修正が本当に効いているかを実測で確認する。実機に届いているビルドの同定は、ドロワー下端のビルドタグ（`.drawer-build`）を更新して行う。
- `.env` の値は絶対に読み取らない・出力しない。
- 旧版HTML（`index-legacy.html` 等）を誤って本番導線に混ぜない。
- 生成物系のJSファイルを直接編集すると、次回の自動更新やスキル実行で上書きされる。
- `docs/開発ダッシュボード.html` も生成物。内容を直すときは `docs/開発ダッシュボード.base.html` を編集して再ビルドする（原本mdを直しただけなら再ビルドのみでよい）。

## Definition of Done

- データ変更は正しい生成元（registry.json → スキル、Notion → fetch_notion.py）を経由している。
- `.env` の中身を読んだり出力したりしていない。
- 公開想定のファイルに個人情報・未公開の数値が含まれていない。
- GitHub Actionsの自動更新との競合が無いことを確認した。
