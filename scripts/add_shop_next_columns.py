"""お店DBに、来月のカレンダー用の3列を足す（一回限りの道具。2026-12-16）。

既定は dry-run（いまの列を表示するだけ）。--apply で、無い列だけを足す。既存の列と行には触らない。
使い方（notion-event-formatter の .venv の python で）:
    python scripts/add_shop_next_columns.py [--apply]
"""
import json
import sys

SKILL_DIR = "C:/Users/user/.claude/skills/kotohira-news-register"
sys.path.insert(0, SKILL_DIR)
import register_news as rn  # noqa: E402
from notion_client import Client  # noqa: E402

from fetch_notion import SHOP_DB_ID  # noqa: E402

NEW = {
    "来月のカレンダー": {"files": {}},
    "来月の更新月": {"rich_text": {}},
    "来月の元投稿URL": {"url": {}},
}


def main() -> None:
    with open(SKILL_DIR + "/config-events.json", encoding="utf-8") as f:
        client = Client(auth=rn.load_token(json.load(f)))
    db = client.databases.retrieve(database_id=SHOP_DB_ID)
    sources = db.get("data_sources") or []
    if sources:
        api, key = client.data_sources, {"data_source_id": sources[0]["id"]}
    else:
        api, key = client.databases, {"database_id": SHOP_DB_ID}
    props = api.retrieve(**key)["properties"]
    print("いまの列:", {k: v["type"] for k, v in props.items()})
    missing = {k: v for k, v in NEW.items() if k not in props}
    print("足す列:", list(missing))
    if missing and "--apply" in sys.argv:
        api.update(**key, properties=missing)
        after = api.retrieve(**key)["properties"]
        print(f"列 {len(props)} → {len(after)} 個", {k: after[k]["type"] for k in NEW if k in after})


if __name__ == "__main__":
    main()
