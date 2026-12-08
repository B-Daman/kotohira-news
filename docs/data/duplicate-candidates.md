# 重複候補（同日・類似）

2組（イベントDB 1042件を監査）。同じ日に題名が似ている組です。別の行事なら `docs/data/duplicate-allowlist.json` に id の組を追記すると外れます。消すかどうかは人が決めます。

| 日付 | 題名A（作成日） | 題名B（作成日） | 一致率 | リンク |
|---|---|---|---|---|
| 2026-12-01 | 元気力アップ教室（2026-12-07） | 元気力キープ教室（2026-12-07） | 0.80 | [A](https://app.notion.com/p/42f0b4e5ff5b81e58aabe0be1ba75507) [B](https://app.notion.com/p/42f0b4e5ff5b81fcb513ed63ef864bf9) |
| 2026-12-28 | 不燃ごみ臨時収集あり（2026-12-07） | 可燃ごみ臨時収集あり（2026-12-07） | 0.90 | [A](https://app.notion.com/p/42f0b4e5ff5b8170b4afe2cc5272c3f9) [B](https://app.notion.com/p/42f0b4e5ff5b81cd8b51ea197b1f2d74) |
