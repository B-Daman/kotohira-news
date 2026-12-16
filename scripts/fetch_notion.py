#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Notion API からニュース／イベント／キャンペーンの3DBを取得し、
ダッシュボード表示用の notion-data.js を生成するスクリプト。

- Notion API バージョン: 2025-09-03（data_sources API）
  konpie-bot（src/utils/kotohira_notion.py, notion_register.py,
  news_notion_writer.py）が使う notion-client 2.7.0 と同じ流儀
  （databases.retrieve → data_sources.query）に合わせている。
  同一DBを読むため、プロパティの解釈も konpie-bot 側の
  get_property_value 等に揃えた。
- 標準ライブラリのみで動く（pip依存なし）。Pillow が入っている場合だけ、
  保存前にサムネイルを縮小してWebPへ圧縮する（無ければ原寸のまま保存）。
- サムネイル/参考画像は署名付きURL（Notion S3は約1時間、Discord CDNは
  約24時間で失効）が大半のため、取得直後にローカル（assets/thumbs/）へ
  保存し、notion-data.js には相対パスを書き込む。

使い方:
    python scripts/fetch_notion.py

環境変数:
    KOTOHIRA_DASHBOARD_NOTION_TOKEN … 優先されるトークン
    NOTION_TOKEN                    … 上記が無い場合のフォールバック
    NEWS_NOTION_DB_ID / KOTOHIRA_DATABASE_ID / CAMPAIGN_NOTION_DB_ID
                                     … 各DB IDの上書き（省略時は既定値を使用）

リポジトリ直下に .env ファイル（KEY=VALUE形式）を置けば、
そこからも読み込む（OS側の環境変数が優先）。
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable

NOTION_VERSION = "2025-09-03"
API_BASE = "https://api.notion.com/v1"
JST = timezone(timedelta(hours=9))

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
OUTPUT_PATH = os.path.join(REPO_ROOT, "notion-data.js")
ENV_PATH = os.path.join(REPO_ROOT, ".env")

if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
from image_utils import compress_to_webp  # noqa: E402


def load_env_file(path: str) -> None:
    """リポジトリ直下の .env を読み、未設定の環境変数のみ取り込む。

    書式は KEY=VALUE（# 始まりの行と空行は無視、値の前後の引用符は除去）。
    OS側で既に設定済みの環境変数が優先される。
    """
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip("'\"")
            if key:
                os.environ.setdefault(key, value)


load_env_file(ENV_PATH)

NEWS_DB_ID = os.environ.get(
    "NEWS_NOTION_DB_ID", "37c0b4e5ff5b80788422f5a83da8351c"
)
EVENT_DB_ID = os.environ.get(
    "KOTOHIRA_DATABASE_ID", "1530b4e5ff5b80fc9f16d42c112dcba9"
)
CAMPAIGN_DB_ID = os.environ.get(
    "CAMPAIGN_NOTION_DB_ID", "37c0b4e5ff5b8078b558e7cf2148744e"
)
# 体験・滞在DB（体験プログラム／おてつたび／ワーキングホリデー／求人／滞在）。
# 既定は空文字。Notion側でDBを作成しインテグレーションをコネクトしたうえで、
# 環境変数 EXPERIENCE_NOTION_DB_ID にDB IDを設定すると取得対象になる。
# 未設定の間は取得処理そのものをスキップし、既存3DBの動作に影響を与えない。
EXPERIENCE_DB_ID = os.environ.get("EXPERIENCE_NOTION_DB_ID", "")
# 琴平町お店DB（お店の営業カレンダー）。EVENT_DB_ID等と同じくデフォルトを直書きする方式
# （2026-09-04接続確認済み、読み取り専用インテグレーション）。
SHOP_DB_ID = os.environ.get("SHOP_NOTION_DB_ID", "3d10b4e5ff5b805caaa3e8ac1feaa083")
# 団体2DB（2026-09-05にregistry.json/data.jsからNotionへ移行）。
# IDは /search API（filter object=data_source）で「琴平町関連団体」「関連団体の投稿」を
# 名前で特定した結果を定数化したもの（取得手順は本ファイルのgit履歴・作業ログを参照）。
ORG_DB_ID = os.environ.get("ORG_NOTION_DB_ID", "3d10b4e5ff5b80c6a922ebfa8ab11ae6")
# 場所の台帳（Notion 上の名前は「香川県イベント会場DB」。イベントDB「開催場所」の結び先）。
# 2026-11-30 に種別・緯度・経度・親の場所・状態などの列を足し、町内の場所を登録した。地図タブが位置を使う。
PLACE_DB_ID = os.environ.get("PLACE_NOTION_DB_ID", "1a50b4e5ff5b8061bc71dd95c5459924")
PLACE_MAX = 3000
ORG_POST_DB_ID = os.environ.get(
    "ORG_POST_NOTION_DB_ID", "3d10b4e5ff5b8024a440c3162bb6bd00"
)

# 取得件数の安全上限。絞り込みは Notion 側の filter で行う（fetch_news / fetch_events）ので、
# 通常はこの上限に届かない。届いた場合は警告を出す（2026-11-11: 旧 60/200 は「先頭 N 件を
# 取ってから絞る」方式で、ニュースが26日分・イベントが10/1以降しか出なくなっていた）。
NEWS_MAX = 300
EVENT_MAX = 1000
# ニュースの取得期間。画面は「直近2か月」（index.html の isWithinMonths(…, 2)）なので少し広めに取る。
NEWS_WINDOW_DAYS = 62
EXPERIENCE_MAX = 200
SHOP_MAX = 100
ORG_MAX = 50
ORG_POST_MAX = 300
RECENT_WINDOW_DAYS = 60

THUMBS_DIR = os.path.join(REPO_ROOT, "assets", "thumbs")
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp")
# 保存済みファイルを探す時は .webp を優先する。compress_thumbs.py で変換すると
# 同じIDの .png と .webp が併存するため、軽い方を選ぶ。
THUMB_EXT_PREFERENCE = (".webp",) + tuple(
    ext for ext in IMAGE_EXTENSIONS if ext != ".webp"
)
# 画像の“正”はこのローカルフォルダ。Notionは信用しない（表示バグ・URL失効あり）。
# assets/image-overrides.json のマッピングにマッチした項目は、Notionから一切
# 取得せず assets/manual/ のファイルを使う（local-first）。
MANUAL_DIR = os.path.join(REPO_ROOT, "assets", "manual")
OVERRIDES_PATH = os.path.join(REPO_ROOT, "assets", "image-overrides.json")
DOWNLOAD_TIMEOUT = 20
# 一部の新聞社サイト等は UA無しのリクエストを拒否するため、
# 一般的なブラウザ風の User-Agent を付与する。
DOWNLOAD_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
# これらのホストのURLは期限付き署名URL（保存に失敗したら再取得不能）。
SIGNED_URL_HOSTS = ("prod-files-secure.s3", "cdn.discordapp.com")

# HTMLタグ本体、末尾で閉じられていないタグ断片、連続空白の除去用。
HTML_TAG_RE = re.compile(r"<[^>]*>")
TRAILING_TAG_RE = re.compile(r"<[^>]*$")
WHITESPACE_RE = re.compile(r"\s+")


def get_token() -> str | None:
    """トークンを環境変数から取得。

    KOTOHIRA_DASHBOARD_NOTION_TOKEN を優先し、
    無ければ NOTION_TOKEN にフォールバックする。
    """
    return os.environ.get("KOTOHIRA_DASHBOARD_NOTION_TOKEN") or os.environ.get(
        "NOTION_TOKEN"
    )


def print_setup_guide() -> None:
    """トークン未設定時の日本語セットアップ案内。"""
    print(
        """
Notion連携のトークンが設定されていません。

【セットアップ手順】
1. https://www.notion.so/my-integrations で「新しいインテグレーション」を作成する
   - 種類: 内部インテグレーション
   - 権限: 「コンテンツを読み取る」のみを付与する（読み取り専用。更新・挿入・削除の権限は付けない）
2. 発行された Internal Integration Secret（"ntn_..." 等）を控える
3. Notion上で以下の3つのデータベースをそれぞれ開き、右上「...」メニュー→
   「コネクト」から、手順1で作成したインテグレーションを追加する
   - ニュースDB
   - イベントDB
   - キャンペーンDB
4. 環境変数 KOTOHIRA_DASHBOARD_NOTION_TOKEN にトークンを設定する
   例（PowerShell）: $env:KOTOHIRA_DASHBOARD_NOTION_TOKEN = "ntn_xxxxxxxx"
5. 再度 python scripts/fetch_notion.py を実行する
""".strip()
    )


def http_request(
    path: str,
    token: str,
    method: str = "GET",
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Notion APIへリクエストを送る（urllib標準ライブラリのみ）。"""
    url = f"{API_BASE}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Notion-Version", NOTION_VERSION)
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.loads(res.read().decode("utf-8"))


def get_data_source_id(database_id: str, token: str) -> str:
    """database_id から data_source_id を取得する。

    2025-09系APIではdata_sources経由でクエリするため必要。
    """
    data = http_request(f"/databases/{database_id}", token)
    sources = data.get("data_sources", [])
    if not sources:
        raise RuntimeError("data sourceが見つかりません")
    return sources[0]["id"]


def query_data_source(
    data_source_id: str,
    token: str,
    sorts: list[dict[str, Any]],
    max_total: int,
    filter_: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """data_sources/{id}/query をページネーションしながら呼び出す。

    最大 max_total 件まで取得する。filter_ は Notion の filter オブジェクト（省略時は全件）。
    上限に届いて続きが残っている場合は警告を出す（黙って切り捨てない）。
    """
    results: list[dict[str, Any]] = []
    cursor: str | None = None
    while len(results) < max_total:
        body: dict[str, Any] = {
            "page_size": min(100, max_total - len(results)),
            "sorts": sorts,
        }
        if filter_:
            body["filter"] = filter_
        if cursor:
            body["start_cursor"] = cursor
        res = http_request(
            f"/data_sources/{data_source_id}/query",
            token,
            method="POST",
            body=body,
        )
        results.extend(res.get("results", []))
        if not res.get("has_more"):
            break
        cursor = res.get("next_cursor")
        if not cursor:
            break
        if len(results) >= max_total:
            print(f"[警告] 取得上限 {max_total} 件に達しました。続きは取得していません（上限の見直しが必要）")
    return results[:max_total]


# ---- プロパティ読み取りヘルパー ----
# （konpie-bot側の get_property_value 等と同じ解釈に合わせる）


def _prop(properties: dict[str, Any], key: str) -> dict[str, Any] | None:
    return properties.get(key) if isinstance(properties, dict) else None


def get_title(properties: dict[str, Any], key: str) -> str:
    p = _prop(properties, key)
    if not p or not p.get("title"):
        return ""
    return "".join(t.get("plain_text", "") for t in p["title"])


def get_rich_text(properties: dict[str, Any], key: str) -> str:
    p = _prop(properties, key)
    if not p or not p.get("rich_text"):
        return ""
    return "".join(t.get("plain_text", "") for t in p["rich_text"])


def get_url(properties: dict[str, Any], key: str) -> str:
    p = _prop(properties, key)
    if not p:
        return ""
    return p.get("url") or ""


def get_select(properties: dict[str, Any], key: str) -> str:
    p = _prop(properties, key)
    if not p or not p.get("select"):
        return ""
    return p["select"].get("name", "")


def get_multi_select(properties: dict[str, Any], key: str) -> list[str]:
    """multi_selectプロパティの選択肢名のリストを返す（未選択は空リスト）。"""
    p = _prop(properties, key)
    if not p or not p.get("multi_select"):
        return []
    return [o.get("name", "") for o in p["multi_select"] if o.get("name")]


def get_checkbox(properties: dict[str, Any], key: str) -> bool:
    p = _prop(properties, key)
    if not p:
        return False
    return bool(p.get("checkbox", False))


def get_relation_ids(properties: dict[str, Any], key: str) -> list[str]:
    """relationプロパティのリンク先ページIDのリストを返す（未リンクは空）。"""
    p = _prop(properties, key)
    if not p or p.get("type") != "relation":
        return []
    return [r.get("id", "") for r in p.get("relation", []) if r.get("id")]


def get_date_start(properties: dict[str, Any], key: str) -> str:
    """日付を返す。

    時刻があればJSTの 'YYYY-MM-DDTHH:MM'、無ければ 'YYYY-MM-DD'。
    """
    p = _prop(properties, key)
    if not p or not p.get("date"):
        return ""
    start = p["date"].get("start") or ""
    if not start:
        return ""
    has_time = "T" in start
    try:
        dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
    except ValueError:
        return start
    if has_time:
        if dt.tzinfo is not None:
            dt = dt.astimezone(JST)
        return dt.strftime("%Y-%m-%dT%H:%M")
    return dt.strftime("%Y-%m-%d")


def get_files_url(properties: dict[str, Any], key: str) -> str:
    """files配列の先頭ファイルのURL（external/fileのどちらにも対応）。"""
    p = _prop(properties, key)
    if not p or not p.get("files"):
        return ""
    f = p["files"][0]
    file_type = f.get("type")
    if file_type == "external":
        return f.get("external", {}).get("url", "")
    if file_type == "file":
        return f.get("file", {}).get("url", "")
    return f.get("external", {}).get("url") or f.get("file", {}).get("url") or ""


def _format_number(n: Any) -> str:
    """数値を表示用文字列にする（整数はそのまま、桁区切りは付けない）。"""
    if isinstance(n, float) and n.is_integer():
        return str(int(n))
    return str(n)


def _value_to_text(v: dict[str, Any]) -> str:
    """1つのプロパティ値オブジェクトから表示用の平文を取り出す。

    rich_text / title / number / select / multi_select / formula / date /
    rollup（配列・数値・日付）に対応する。ロールアップ中身の型ゆらぎ
    （テキスト・数値・リレーション先タイトル等）も吸収する。
    """
    if not isinstance(v, dict):
        return ""
    t = v.get("type")
    if t == "rich_text":
        return "".join(x.get("plain_text", "") for x in v.get("rich_text", []))
    if t == "title":
        return "".join(x.get("plain_text", "") for x in v.get("title", []))
    if t == "number":
        n = v.get("number")
        return "" if n is None else _format_number(n)
    if t == "select":
        return (v.get("select") or {}).get("name", "")
    if t == "multi_select":
        return " / ".join(o.get("name", "") for o in v.get("multi_select", []))
    if t == "formula":
        f = v.get("formula") or {}
        ft = f.get("type")
        if ft == "string":
            return f.get("string") or ""
        if ft == "number":
            n = f.get("number")
            return "" if n is None else _format_number(n)
        if ft == "date":
            return (f.get("date") or {}).get("start") or ""
        return ""
    if t == "date":
        return (v.get("date") or {}).get("start") or ""
    if t == "rollup":
        r = v.get("rollup") or {}
        rt = r.get("type")
        if rt == "array":
            parts = [_value_to_text(el) for el in r.get("array", [])]
            return " / ".join(p for p in parts if p)
        if rt == "number":
            n = r.get("number")
            return "" if n is None else _format_number(n)
        if rt == "date":
            return (r.get("date") or {}).get("start") or ""
        return ""
    return ""


def get_any_text(properties: dict[str, Any], key: str) -> str:
    """プロパティ型に依存せず平文を取り出す（rich_text/number/rollup等に対応）。

    「参加費（日本円）」のように型がテキストか数値か不定な項目や、
    「住所」のようなロールアップ項目に用いる。get_rich_text では
    リッチテキスト以外の型が空になってしまうため、その代替。
    """
    p = _prop(properties, key)
    if not p:
        return ""
    return _value_to_text(p)


def strip_html(text: str) -> str:
    """HTMLタグ・壊れたタグ断片・実体参照を除去した平文を返す。

    Google News RSS由来の要約に、Notionのrich_text文字数上限で
    タグの途中が切れた断片（例: 末尾が `<a href="https:...`）が
    混入することがあるため、完全なタグを除去した後、閉じられて
    いない末尾のタグ開始断片も除去する。&amp; 等のHTMLエンティティは
    アンエスケープし、連続する空白は1つに畳む。
    """
    if not text:
        return text
    stripped = HTML_TAG_RE.sub("", text)
    stripped = TRAILING_TAG_RE.sub("", stripped)
    stripped = html.unescape(stripped)
    return WHITESPACE_RE.sub(" ", stripped).strip()


def is_signed_url(url: str) -> bool:
    """署名付き（期限切れになる）URLかどうかをホスト名で判定する。"""
    host = urllib.parse.urlparse(url).netloc.lower()
    return any(signed_host in host for signed_host in SIGNED_URL_HOSTS)


def guess_extension(url: str, content_type: str | None) -> str:
    """URLパスの拡張子、無ければContent-Typeから拡張子を推定する。

    どちらからも判定できなければ .jpg を返す。
    """
    path = urllib.parse.urlparse(url).path.lower()
    for ext in IMAGE_EXTENSIONS:
        if path.endswith(ext):
            return ext
    content_type_map = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/gif": ".gif",
        "image/webp": ".webp",
    }
    if content_type:
        main_type = content_type.split(";")[0].strip().lower()
        if main_type in content_type_map:
            return content_type_map[main_type]
    return ".jpg"


def find_local_thumb(file_id: str) -> str:
    """file_id（ページIDのハイフン除去）で既に保存済みのファイルを探す。

    見つかれば相対パス、無ければ空文字を返す。
    """
    for ext in THUMB_EXT_PREFERENCE:
        if os.path.exists(os.path.join(THUMBS_DIR, f"{file_id}{ext}")):
            return f"assets/thumbs/{file_id}{ext}"
    return ""


def quote_non_ascii_url(url: str) -> str:
    """URLのパス・クエリに残る非ASCII文字（日本語ファイル名等）をパーセント
    エンコードする。urllibは非ASCIIを含むURLを開けないため。既存の%エスケープは
    safeに'%'を含めることで二重エンコードしない。
    """
    parts = urllib.parse.urlsplit(url)
    path = urllib.parse.quote(parts.path, safe="/%")
    query = urllib.parse.quote(parts.query, safe="=&%+")
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, path, query, parts.fragment)
    )


def download_image(
    url: str, page_id: str, force: bool = False, meta: dict[str, str] | None = None
) -> tuple[str, bool]:
    """画像をダウンロードしてローカルへ保存し、相対パスと成否を返す。

    既に同名ファイル（拡張子違いも含む）があれば再ダウンロードせず
    そのパスを返す。force=True のときは既存ファイルがあっても取り直して
    上書きする（同じページの画像が差し替わった時用）。meta を渡すと、取得した
    時に応答の Last-Modified（＝ファイルが置かれた日時）を meta["lastModified"]
    に入れる。失敗時、署名URL
    （Notion S3/Discord CDN）は空文字、それ以外の恒久URLは元URLをそのまま
    返す（どちらも成否は False）。
    """
    file_id = page_id.replace("-", "")
    if not file_id:
        return ("" if is_signed_url(url) else url), False

    existing = find_local_thumb(file_id)
    if existing and not force:
        return existing, True

    req = urllib.request.Request(quote_non_ascii_url(url))
    req.add_header("User-Agent", DOWNLOAD_USER_AGENT)
    try:
        with urllib.request.urlopen(req, timeout=DOWNLOAD_TIMEOUT) as res:
            content_type = res.headers.get("Content-Type")
            if meta is not None:
                meta["lastModified"] = res.headers.get("Last-Modified") or ""
            data = res.read()
    except Exception:
        return ("" if is_signed_url(url) else url), False

    ext = guess_extension(url, content_type)
    # Pillow があれば縮小＋WebP化する（無い・失敗時は取得したまま保存）。
    # 元画像は数MBのことがあり、そのまま置くと閲覧者の通信量を圧迫する。
    compressed = compress_to_webp(data)
    if compressed is not None:
        data = compressed
        ext = ".webp"
    os.makedirs(THUMBS_DIR, exist_ok=True)
    file_path = os.path.join(THUMBS_DIR, f"{file_id}{ext}")
    with open(file_path, "wb") as f:
        f.write(data)
    return f"assets/thumbs/{file_id}{ext}", True


def load_image_overrides() -> dict[str, str]:
    """assets/image-overrides.json（キー→ファイル名）を読む。無ければ空dict。

    キーは出典URL または タイトル。'_' で始まるキーは説明用として無視する。
    """
    if not os.path.exists(OVERRIDES_PATH):
        return {}
    try:
        with open(OVERRIDES_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        return {k: v for k, v in data.items() if not str(k).startswith("_") and v}
    except Exception as e:
        print(f"[警告] image-overrides.json の読み込みに失敗（無視します）: {e}")
        return {}


def _override_matches(key: str, item: dict[str, Any]) -> bool:
    """オーバーライドのキーが item にマッチするか。

    http... で始まるキーはURL照合（部分一致・双方向）、それ以外はタイトルの
    トークンAND一致（空白区切りの語がすべてタイトルに含まれれば一致）。
    """
    key = str(key).strip()
    if not key:
        return False
    url = item.get("url") or ""
    title = item.get("title") or ""
    if key.startswith("http"):
        return bool(url) and (key in url or url in key)
    tokens = key.split()
    return bool(tokens) and all(tok in title for tok in tokens)


def apply_image_overrides(
    items: list[dict[str, Any]], field: str, overrides: dict[str, str]
) -> int:
    """image-overrides.json を最優先で適用する（Notion非依存のローカル画像）。

    マッチした item は field を assets/manual/<file> に差し替える。以後
    save_images はローカルパスを見てNotion取得をスキップする。指定ファイルが
    無い場合は警告して据え置く（誤って空表示になった時に気づけるように）。
    先に一致したキーを採用。返り値は適用件数。
    """
    if not overrides:
        return 0
    applied = 0
    for item in items:
        for key, filename in overrides.items():
            if not _override_matches(key, item):
                continue
            path = os.path.join(MANUAL_DIR, filename)
            if os.path.exists(path):
                item[field] = f"assets/manual/{filename}"
                applied += 1
            else:
                print(
                    f"[警告] image-overrides: '{key}' の画像が見つかりません: "
                    f"assets/manual/{filename}"
                )
            break
    return applied


def save_images(items: list[dict[str, Any]], field: str) -> tuple[int, int]:
    """items内のfield（thumbnail/image）を対象にローカル保存する。

    値がある項目のみを対象とし、(対象件数, 成功件数) を返す。
    item[field] は保存後のパス（または空文字/元URL）に書き換える。
    既に assets/ で始まるローカルパス（手動オーバーライド等）はNotionから
    取得せずそのまま使う。
    """
    total = 0
    success = 0
    for item in items:
        url = item.get(field, "")
        if not url or url.startswith("assets/"):
            continue
        total += 1
        page_id = str(item.get("id", ""))
        local_path, ok = download_image(url, page_id)
        item[field] = local_path
        if ok:
            success += 1
    return total, success


def image_source_key(url: str) -> str:
    """画像の出どころを表す短い鍵（URLからクエリを除いたもののハッシュ）。

    Notionにアップロードした画像のURLは取得のたびに署名（クエリ）が変わるが、
    パスにはファイルごとの固有IDが入っていて、差し替えるとパスが変わる。
    これを前回の値と比べて「画像が差し替わったか」を判定する。
    """
    if not url:
        return ""
    parts = urllib.parse.urlsplit(url)
    return hashlib.sha1(f"{parts.netloc}{parts.path}".encode("utf-8")).hexdigest()[:12]


def edited_date_jst(iso: str) -> str:
    """Notionの last_edited_time（UTCのISO文字列）を JST の YYYY-MM-DD にする。"""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return ""
    return dt.astimezone(JST).strftime("%Y-%m-%d")


def http_date_jst(value: str) -> str:
    """HTTPの日付（Last-Modified）を JST の YYYY-MM-DD にする。読めなければ空文字。"""
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(JST).strftime("%Y-%m-%d")


def save_shop_images(
    items: list[dict[str, Any]], prev_shops: list[dict[str, Any]]
) -> tuple[int, int]:
    """お店のカレンダー画像を保存する。差し替わった画像は取り直して上書きする。

    お店は毎月同じページの画像を差し替える運用なので、ページIDだけで
    「保存済み」と判断すると最初の1枚が出続ける（2026-10〜12 に実際に起きた）。
    前回の notion-data.js の imageKey と比べ、変わっていれば取り直す。

    updated は「その画像をNotionに入れた日」（画像ファイルの Last-Modified。
    取れない時はページの更新日）。画像が同じ間は前回の値を引き継ぐ。ページの
    更新日をそのまま使わないのは、「表示対象」のチェックや住所の修正など、
    画像以外の編集でも日付が進んでしまうため。
    取り直しに失敗した時は前回の画像・鍵・日付のまま残し、次回また試す。
    来月版（item["next"]）も同じ扱いで、別のファイル名（ページID＋next）に保存する。
    月替わりに来月版が今月分へ移った時は、来月版だった時の updated を引き継ぐ
    （移す時に画像を入れ直すので、Last-Modified だと移した日になってしまう）。
    (対象件数, 成功件数) を返す。
    """
    prev_by_id = {str(p.get("id", "")): p for p in prev_shops if isinstance(p, dict)}
    total = 0
    success = 0
    # (画像を持つ辞書, 保存名のもと, 前回の同じ枠, ページの更新日, 店名)
    slots: list[tuple[dict[str, Any], str, dict[str, Any], str, str]] = []
    for shop in items:
        edited = edited_date_jst(str(shop.pop("edited", "")))
        page_id = str(shop.get("id", ""))
        prev = prev_by_id.get(page_id, {})
        name = str(shop.get("name", ""))
        prev_next = prev.get("next") or {}
        slots.append((shop, page_id, prev, edited, name))
        if shop.get("next"):
            slots.append((shop["next"], f"{page_id}next", prev_next, edited, name))
        if (
            prev_next.get("updated")
            and prev.get("month") != shop.get("month")
            and prev_next.get("month") == shop.get("month")
            and prev_next.get("sourcePost") == shop.get("sourcePost")
        ):
            shop["updated"] = prev_next["updated"]
    for item, page_id, prev, edited, name in slots:
        url = item.get("image", "")
        if not url or url.startswith("assets/"):
            continue
        total += 1
        key = item.get("imageKey", "")
        unchanged = bool(key) and prev.get("imageKey") == key
        meta: dict[str, str] = {}
        local_path, ok = download_image(url, page_id, force=not unchanged, meta=meta)
        if ok:
            item["image"] = local_path
            item["updated"] = (
                (prev.get("updated") if unchanged else item.get("updated", ""))
                or http_date_jst(meta.get("lastModified", ""))
                or edited
            )
            success += 1
            continue
        fallback = find_local_thumb(page_id.replace("-", ""))
        print(f"[警告] お店の画像を取得できませんでした: {name}")
        if page_id.endswith("next") and prev.get("month") != item.get("month"):
            # 残っているのは別の月の来月版なので使わない（画像なしなら表示側は出さない）
            fallback = local_path = ""
        item["image"] = fallback or local_path
        item["imageKey"] = prev.get("imageKey", "")
        item["updated"] = prev.get("updated", "")
    return total, success


# 同じ中身の画像をこの件数以上のニュースが使っていたら、媒体や町のロゴ等の汎用画像とみなす
GENERIC_THUMB_MIN = 3


def mark_generic_thumbnails(items: list[dict[str, Any]]) -> int:
    """ロゴ等の汎用サムネに thumbGeneric=True を付け、付けた件数を返す。

    記事元の og:image がサイトのロゴ（町のロゴ・新聞社のロゴ等）のとき、どの記事も
    同じ画像になり見分ける手がかりにならない。保存済みファイルの中身のハッシュが
    GENERIC_THUMB_MIN 件以上で一致したものを汎用画像とみなす。サイト側は
    thumbGeneric の記事を画像の代わりに媒体の色の四角で表示する。
    """
    by_hash: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        path = item.get("thumbnail", "")
        if not path.startswith("assets/"):
            continue
        try:
            with open(os.path.join(REPO_ROOT, *path.split("/")), "rb") as f:
                digest = hashlib.sha1(f.read()).hexdigest()
        except OSError:
            continue
        by_hash.setdefault(digest, []).append(item)
    marked = 0
    for group in by_hash.values():
        if len(group) >= GENERIC_THUMB_MIN:
            for item in group:
                item["thumbGeneric"] = True
            marked += len(group)
    return marked


def parse_news(page: dict[str, Any]) -> dict[str, Any]:
    properties = page.get("properties", {})
    return {
        "id": page.get("id", ""),
        "title": get_title(properties, "見出し"),
        "url": get_url(properties, "出典URL"),
        "summary": strip_html(get_rich_text(properties, "要約")),
        "org": get_select(properties, "出典団体"),
        "media": get_select(properties, "出典媒体"),
        "date": get_date_start(properties, "公開日"),
        "thumbnail": get_files_url(properties, "サムネイル"),
        "duplicate": get_checkbox(properties, "重複の可能性"),
        "pickup": get_checkbox(properties, "定例で紹介"),
        "show": get_checkbox(properties, "表示対象"),
    }


def status_from_dates(start: str, end: str) -> str:
    """開始/終了日からステータス（実施前/実施中/終了）を算出する。

    NotionのステータスプロパティはkonpieBotが登録時に一度書くだけで
    日付が過ぎても更新されない（空のことも多い）ため、保存値は使わず
    取得のたびに計算する。ベースは konpie-bot の
    register_watcher.py: _status_from_dates。ただし終了日が無い場合は
    「開始日当日で終了」とみなす（原典は登録時の一度きりの計算なので
    過去の単発イベントが実施中のままになる問題がなかった）。
    """
    today = datetime.now(JST).date()
    s = e = None
    try:
        s = datetime.fromisoformat(start[:10]).date() if start else None
    except ValueError:
        s = None
    try:
        e = datetime.fromisoformat(end[:10]).date() if end else None
    except ValueError:
        e = None
    if s is None and e is None:
        return "実施前"
    if s and today < s:
        return "実施前"
    eff_end = e or s
    if eff_end and today > eff_end:
        return "終了"
    return "実施中"


def parse_event(page: dict[str, Any]) -> dict[str, Any]:
    properties = page.get("properties", {})
    start = get_date_start(properties, "開催日時（開始）")
    end = get_date_start(properties, "開催日時（終了）")
    return {
        "id": page.get("id", ""),
        "title": get_title(properties, "イベント名"),
        "url": get_url(properties, "ソース"),
        "start": start,
        "end": end,
        "status": status_from_dates(start, end),
        "city": get_select(properties, "市町村"),
        # 「開催場所」は会場DBへの relation、「住所」はその relation 経由の rollup。
        # 会場名は fetch_events が relation 先ページのタイトルを解決して place に
        # 埋める（_place_ids は解決時に取り除かれ、出力JSONには含まれない）。
        # 「住所」rollup は会場を紐づければ自動で入る（get_any_text が対応済み）。
        "place": "",
        "_place_ids": get_relation_ids(properties, "開催場所"),
        "address": get_any_text(properties, "住所"),
        "image": get_files_url(properties, "参考画像"),
        "comment": strip_html(get_rich_text(properties, "コメント")),
        "fee": get_any_text(properties, "参加費（日本円）"),
        "organizer": get_any_text(properties, "主催/運営"),
        # 統合カレンダーのソース切替用。multi-selectの配列（空＝未分類＝サイトでは基本のイベント扱い）。
        # get_multi_select・get_checkbox はプロパティ非存在で空/Falseを返すため、同じparse_eventを
        # 共用するキャンペーンDB（該当プロパティ無し）にも無害。
        "calendar": get_multi_select(properties, "カレンダー"),
        "featured": get_checkbox(properties, "大規模イベント"),
    }


def filter_events(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """ステータスによる絞り込み。

    実施前/実施中は全件、終了は開始日が実行日の60日前以降のみ残す。
    """
    today = datetime.now(JST).date()
    cutoff = today - timedelta(days=RECENT_WINDOW_DAYS)
    filtered: list[dict[str, Any]] = []
    for item in items:
        if item.get("status") == "終了":
            start = item.get("start", "")
            if not start:
                continue
            try:
                start_date = datetime.fromisoformat(start[:10]).date()
            except ValueError:
                continue
            if start_date < cutoff:
                continue
        filtered.append(item)
    return filtered


def fetch_news(token: str) -> list[dict[str, Any]]:
    """ニュースDBを取得し、「表示対象」チェック済みの項目のみ返す。

    notion-data.js は公開ファイルのため、非表示指定の記事はそもそも
    書き出さない（公開事故防止）。並びは公開日降順を維持する。
    絞り込みは Notion 側で行う（「表示対象」✓ かつ 公開日が直近
    NEWS_WINDOW_DAYS 日以内）。以前は先頭 60 件を取ってから絞っていたため、
    非表示の記事が多い時期に表示対象の記事が押し出されていた。
    """
    dsid = get_data_source_id(NEWS_DB_ID, token)
    sorts = [{"property": "公開日", "direction": "descending"}]
    since = (datetime.now(JST).date() - timedelta(days=NEWS_WINDOW_DAYS)).isoformat()
    filter_ = {
        "and": [
            {"property": "表示対象", "checkbox": {"equals": True}},
            {"property": "公開日", "date": {"on_or_after": since}},
        ]
    }
    pages = query_data_source(dsid, token, sorts, NEWS_MAX, filter_)
    items = [parse_news(p) for p in pages]
    return [item for item in items if item.get("show")]


def fetch_page_title(page_id: str, token: str) -> str:
    """ページのタイトル（type=title のプロパティ）を取得する。失敗時は空文字。

    会場ページがインテグレーションに共有されていない場合は404になるため、
    例外はすべて握りつぶして空文字を返す（イベント表示自体は止めない）。
    """
    try:
        page = http_request(f"/pages/{page_id}", token)
    except Exception:
        return ""
    for val in (page.get("properties") or {}).values():
        if isinstance(val, dict) and val.get("type") == "title":
            return "".join(t.get("plain_text", "") for t in val.get("title", []))
    return ""


def resolve_place_names(items: list[dict[str, Any]], token: str) -> None:
    """「開催場所」relation のリンク先ページ名を place に解決する。

    同じ会場を多数のイベントが参照するため、ページIDでキャッシュして
    APIコールを会場数ぶんに抑える。_place_ids はここで取り除く。
    """
    cache: dict[str, str] = {}
    for item in items:
        ids = item.pop("_place_ids", [])
        names: list[str] = []
        for pid in ids:
            if pid not in cache:
                cache[pid] = fetch_page_title(pid, token)
            if cache[pid]:
                names.append(cache[pid])
        if names:
            item["place"] = " / ".join(names)


def fetch_events(database_id: str, token: str) -> list[dict[str, Any]]:
    dsid = get_data_source_id(database_id, token)
    sorts = [{"property": "開催日時（開始）", "direction": "descending"}]
    # filter_events と同じ範囲を Notion 側で先に絞る（開始が直近 RECENT_WINDOW_DAYS 日以降、
    # または終了が今日以降＝長期開催中）。開始日・終了日とも空の行はここで外れる
    # （日付が無いと実施前/終了を判定できず「今後の予定」に出続けるため掲載しない）。
    today = datetime.now(JST).date()
    since = (today - timedelta(days=RECENT_WINDOW_DAYS)).isoformat()
    filter_ = {
        "or": [
            {"property": "開催日時（開始）", "date": {"on_or_after": since}},
            {"property": "開催日時（終了）", "date": {"on_or_after": today.isoformat()}},
        ]
    }
    pages = query_data_source(dsid, token, sorts, EVENT_MAX, filter_)
    items = [parse_event(p) for p in pages]
    items = filter_events(items)
    # 絞り込み後に会場名を解決する（対象件数を減らしてAPIコールを節約）
    resolve_place_names(items, token)
    return items


def parse_experience(page: dict[str, Any]) -> dict[str, Any]:
    """体験・滞在DBの1ページを表示用dictへ変換する。

    ステータスは手動運用（募集中／通年／準備中／終了）。イベントと違い
    通年・随時募集や求人があり日付から一意に決まらないため、日付計算では
    なくNotionのセレクト値をそのまま使う。空なら「募集中」とみなす。
    """
    properties = page.get("properties", {})
    return {
        "id": page.get("id", ""),
        "title": get_title(properties, "タイトル"),
        "category": get_select(properties, "種別"),
        "org": get_rich_text(properties, "団体・主催"),
        "summary": strip_html(get_rich_text(properties, "概要")),
        "start": get_date_start(properties, "募集開始日"),
        "end": get_date_start(properties, "募集終了日"),
        "place": get_rich_text(properties, "場所"),
        "reward": get_rich_text(properties, "費用・報酬"),
        "target": get_rich_text(properties, "対象・条件"),
        "url": get_url(properties, "応募・詳細URL"),
        "status": get_select(properties, "ステータス") or "募集中",
        "image": get_files_url(properties, "画像"),
        "show": get_checkbox(properties, "表示対象"),
    }


def fetch_experiences(database_id: str, token: str) -> list[dict[str, Any]]:
    """体験・滞在DBを取得し、「表示対象」チェック済みの項目のみ返す。

    並びは募集開始日の降順。日付未設定（通年・随時）の項目も取りこぼさ
    ないよう、ソートはNotion側に任せつつ全件（EXPERIENCE_MAX上限）取る。
    """
    dsid = get_data_source_id(database_id, token)
    sorts = [{"property": "募集開始日", "direction": "descending"}]
    pages = query_data_source(dsid, token, sorts, EXPERIENCE_MAX)
    items = [parse_experience(p) for p in pages]
    return [item for item in items if item.get("show")]


def parse_shop(page: dict[str, Any]) -> dict[str, Any]:
    """お店の営業カレンダーDBの1ページを表示用dictへ変換する。

    「今月のカレンダー」はNotionネイティブアップロード（files）で、Notion側の
    署名付きURLは短時間で失効するため、取得直後に save_images で assets/thumbs
    へローカル保存する（events/newsのimage/thumbnailと同じ流儀）。「市町村」
    列は存在しても参照しない（削除予定のため）。
    """
    properties = page.get("properties", {})
    image = get_files_url(properties, "今月のカレンダー")
    shop = {
        "id": page.get("id", ""),
        "name": get_title(properties, "店名"),
        "genres": get_multi_select(properties, "ジャンル"),
        "image": image,
        # 画像の差し替え判定用の鍵と、ページの更新日時（save_shop_images が使い、
        # edited は updated=画像を差し替えた日 に直してから書き出す）。
        "imageKey": image_source_key(image),
        "edited": page.get("last_edited_time", ""),
        "month": get_rich_text(properties, "更新月"),
        "instagram": get_url(properties, "Instagram"),
        "x": get_url(properties, "X"),
        "facebook": get_url(properties, "Facebook"),
        "threads": get_url(properties, "Threads"),
        "hp": get_url(properties, "HP"),
        "sourcePost": get_url(properties, "元投稿URL"),
        "map": get_url(properties, "GoogleマップURL"),
        "address": get_rich_text(properties, "住所"),
        "note": get_rich_text(properties, "備考"),
        "show": get_checkbox(properties, "表示対象"),
    }
    # 来月版（届いたお店だけ）。今月分とは別の列に入り、表示側が「来月」タブに出す。
    # 月替わりに今月分の列へ移すのは konpie-bot（src/utils/shop_calendar.py）
    next_image = get_files_url(properties, "来月のカレンダー")
    if next_image:
        shop["next"] = {
            "image": next_image,
            "imageKey": image_source_key(next_image),
            "month": get_rich_text(properties, "来月の更新月"),
            "sourcePost": get_url(properties, "来月の元投稿URL"),
        }
    return shop


def fetch_shops(token: str) -> list[dict[str, Any]]:
    """お店DBを取得し、「表示対象」チェック済み かつ 画像ありの項目のみ返す。

    並びは店名の昇順（Notion側ソート）。画像が無い店は営業カレンダーとして
    掲載する意味が無いためここで弾く（表示対象チェックだけでは防げない）。
    """
    dsid = get_data_source_id(SHOP_DB_ID, token)
    sorts = [{"property": "店名", "direction": "ascending"}]
    pages = query_data_source(dsid, token, sorts, SHOP_MAX)
    items = [parse_shop(p) for p in pages]
    return [
        item
        for item in items
        if item.get("show") and (item.get("image") or item.get("next"))
    ]


# ===== 団体（registry.json/data.jsからNotion 2DBへ移行。2026-09-05） =====
# 団体DB「琴平町関連団体」→ parse_org。投稿DB「関連団体の投稿」→ fetch_org_posts。
# 出力は表示側（index.htmlのorgsListHTML/orgDetailHTML）が読むD.orgsと同じ形にする
# （id/name/summary/links/items[]/instagram[]/x[]）。表示側の改修を最小化するため。

# 投稿URLのドメイン→媒体キー（表示側のSNS配列・CSSクラス名と同じキー）。
# note.comは「関連団体の投稿」に個別記事URLとして混在することがあるが、noteは別途
# RSS自動取得（fetch_note_rss）の方が題名・サムネ付きで情報が豊富なため、items生成には
# 使わず、instagram/x配列（埋め込み用）にのみ投稿DBを使う。ここでの判定はmedia内訳の
# 集計・報告のためにnote.com等も含めて汎用的に行う。
MEDIA_DOMAIN_MAP = [
    ("instagram.com", "instagram"),
    ("x.com", "x"),
    ("twitter.com", "x"),
    ("note.com", "note"),
    ("youtube.com", "youtube"),
    ("youtu.be", "youtube"),
    ("ameblo.jp", "ameblo"),
]


def fetch_places(token: str) -> list[dict[str, Any]]:
    """場所の台帳から、地図に置ける場所（位置があり、閉店していないもの）を返す。

    同じ建物・境内にある場所（親の場所あり・自分の位置なし）は親の位置を使い、at に親の名前を入れる。
    出すのは名前・別名・種別・位置だけ（住所や電話などは出さない。地図の点に要るものに絞る）。
    """
    dsid = get_data_source_id(PLACE_DB_ID, token)
    pages = query_data_source(dsid, token, [], PLACE_MAX)
    rows: dict[str, dict[str, Any]] = {}
    for page in pages:
        props = page.get("properties", {})

        def num(key: str) -> float | None:
            v = (_prop(props, key) or {}).get("number")
            return float(v) if isinstance(v, (int, float)) else None

        rows[page["id"]] = {
            "name": get_title(props, "会場名").strip(),
            "aliases": [a.strip() for a in get_rich_text(props, "別名").split("｜") if a.strip()],
            "kinds": get_multi_select(props, "種別"),
            "state": get_select(props, "状態"),
            "lat": num("公開用の緯度"),  # 公開に使うのは「公開用」の列だけ（出どころを台帳の「位置の出どころ」に記録してある）
            "lng": num("公開用の経度"),
            "parent": (get_relation_ids(props, "親の場所") or [""])[0],
        }
    items: list[dict[str, Any]] = []
    for row in rows.values():
        lat, lng, at = row["lat"], row["lng"], ""
        parent = rows.get(row["parent"])
        if (lat is None or lng is None) and parent and parent["lat"] is not None and parent["lng"] is not None:
            lat, lng, at = parent["lat"], parent["lng"], parent["name"]
        if lat is None or lng is None or not row["name"] or row["state"] == "閉店・閉館":
            continue
        item: dict[str, Any] = {"name": row["name"], "kinds": row["kinds"], "lat": lat, "lng": lng}
        if row["aliases"]:
            item["aliases"] = row["aliases"]
        if at:
            item["at"] = at
        if row["state"] not in ("", "営業中"):  # 不明・休止・開店前。地図に点を出すかどうかを画面側で決める
            item["state"] = row["state"]
        items.append(item)
    items.sort(key=lambda x: x["name"])
    return items


def detect_media(url: str) -> str:
    """投稿URLのホスト名から媒体キーを判定する。判定できなければ空文字。"""
    host = urllib.parse.urlparse(url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    for domain, key in MEDIA_DOMAIN_MAP:
        if host == domain or host.endswith("." + domain):
            return key
    return ""


def parse_org(page: dict[str, Any]) -> dict[str, Any]:
    properties = page.get("properties", {})
    return {
        "id": page.get("id", ""),
        "name": get_title(properties, "団体名"),
        "summary": strip_html(get_rich_text(properties, "説明")),
        "show": get_checkbox(properties, "表示対象"),
        "links": {
            "note": get_url(properties, "note"),
            "instagram": get_url(properties, "Instagram"),
            "x": get_url(properties, "X"),
            "website": get_url(properties, "HP"),
            "youtube": "",
            "ameblo": "",
            # threads/facebookは団体DBにはあるが、表示側のSNS配列（linkBadges）が
            # まだ対応していないため現状バッジには出ない。データとしては保持しておく
            # （表示側を拡張する時にlinkBadges/SNS/.lk CSSへキーを足すだけで出せる）。
            "threads": get_url(properties, "Threads"),
            "facebook": get_url(properties, "Facebook"),
        },
    }


def fetch_org_posts(token: str) -> tuple[list[dict[str, Any]], dict[str, int], int]:
    """投稿DBを取得し、団体別の投稿リストと媒体判定の内訳を返す。

    表示対象列が無いため全行を対象とする。並びは投稿日(降順)。投稿日が
    空の行はcreated_time（Notion行自体の作成日時）を代替に使う。
    戻り値: (posts, media別件数の内訳dict, 判定不能でスキップした件数)
    """
    dsid = get_data_source_id(ORG_POST_DB_ID, token)
    sorts = [{"property": "投稿日", "direction": "descending"}]
    pages = query_data_source(dsid, token, sorts, ORG_POST_MAX)
    posts: list[dict[str, Any]] = []
    media_counts: dict[str, int] = {}
    skipped = 0
    for page in pages:
        properties = page.get("properties", {})
        url = get_url(properties, "投稿URL")
        org_ids = get_relation_ids(properties, "団体")
        if not url or not org_ids:
            continue
        media = detect_media(url)
        if not media:
            skipped += 1
            continue
        media_counts[media] = media_counts.get(media, 0) + 1
        date = get_date_start(properties, "投稿日") or (page.get("created_time") or "")[:10]
        posts.append({"org_id": org_ids[0], "media": media, "url": url, "date": date})
    # Notion側の並び順（投稿日降順）でも投稿日が空の行の位置は保証されないため、
    # created_timeフォールバックを反映した実効日付でPython側から確定させる。
    posts.sort(key=lambda p: p["date"], reverse=True)
    return posts, media_counts, skipped


def note_profile_to_rss(note_url: str) -> str:
    """noteプロフィールURL（https://note.com/xxx）をRSS URLへ変換する。

    note.com以外のホストが渡された場合は空文字（RSS取得先をnote.comのみに
    限定するガード。他ホストへは絶対に飛ばさない）。
    """
    if not note_url:
        return ""
    parsed = urllib.parse.urlparse(note_url)
    host = parsed.netloc.lower()
    if host != "note.com" and not host.endswith(".note.com"):
        return ""
    path = parsed.path.rstrip("/")
    if not path or path == "":
        return ""
    return f"https://note.com{path}/rss"


def rss_pubdate_to_ymd(pub_date: str) -> str:
    """RSS 2.0のpubDate（RFC822形式）を 'YYYY-MM-DD'（JST換算）に変換する。"""
    if not pub_date:
        return ""
    try:
        dt = parsedate_to_datetime(pub_date)
    except (TypeError, ValueError):
        return ""
    if dt.tzinfo is not None:
        dt = dt.astimezone(JST)
    return dt.strftime("%Y-%m-%d")


def fetch_note_rss(note_profile_url: str, max_items: int = 10) -> list[dict[str, Any]] | None:
    """noteプロフィールURLから自動導出したRSSを取得し、テキスト系媒体items形式へ変換する。

    標準ライブラリのみ（urllib + xml.etree、feedparser等のpip依存なし）。
    サムネイルはmedia:thumbnail（RSS 2.0のmedia名前空間）があれば使う。
    idにはNotionページIDが無いため記事URLのハッシュ値を代替に使い、
    save_images（file_id="id".replace("-","")）とcontentSlug（it.id優先）の
    両方が既存の仕組みのまま動くようにする。

    Ameblo等の他テキスト媒体は現DBに該当団体が無いため未実装。導入する場合は
    ここと同じ要領で「https://ameblo.jp/xxx」→ Ameblo公式のRSS URL規則（要確認）
    への変換関数を追加し、fetch_orgs側でsource="ameblo"のitemsとして混ぜ込めばよい。

    取得・パースに失敗した時は None を返す（記事が0件の [] と区別する。
    呼び出し側は None の時に前回の記事を残す）。
    """
    rss_url = note_profile_to_rss(note_profile_url)
    if not rss_url:
        return []
    req = urllib.request.Request(rss_url)
    req.add_header("User-Agent", DOWNLOAD_USER_AGENT)
    try:
        with urllib.request.urlopen(req, timeout=DOWNLOAD_TIMEOUT) as res:
            raw = res.read()
    except Exception as e:
        print(f"[警告] note RSSの取得に失敗しました（{rss_url}）: {type(e).__name__}")
        return None
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        print(f"[警告] note RSSのパースに失敗しました（{rss_url}）: {e}")
        return None

    ns = {"media": "http://search.yahoo.com/mrss/"}
    items: list[dict[str, Any]] = []
    for item in root.findall("./channel/item")[:max_items]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        # note.comの<media:thumbnail>はMediaRSSの標準（url属性）ではなく、
        # 要素のテキスト内容としてURLを持つ（noteの独自実装。属性ではないので
        # thumb_el.get("url")では拾えない）
        thumb_el = item.find("media:thumbnail", ns)
        thumbnail = (thumb_el.text or "").strip() if thumb_el is not None else ""
        items.append(
            {
                "id": "note-" + hashlib.sha1(link.encode("utf-8")).hexdigest()[:24],
                "source": "note",
                "title": html.unescape(title),
                "url": link,
                "date": rss_pubdate_to_ymd((item.findtext("pubDate") or "").strip()),
                "thumbnail": thumbnail,
            }
        )
    return items


def fetch_orgs(token: str) -> list[dict[str, Any]]:
    """団体2DBを取得し、表示側のD.orgsと同じ形の配列を返す。

    団体DBの「表示対象」チェック済みのみを対象とする（旧data.jsに無い団体が
    新DBに無いのは意図的に許容する＝サイトから消えてよい）。投稿DBは全行対象
    （表示対象列が無いため）。noteのテキスト記事はDBの個別URLではなく、
    団体DBのnoteプロフィールURLから自動導出したRSSで取得する。
    """
    dsid = get_data_source_id(ORG_DB_ID, token)
    sorts = [{"property": "団体名", "direction": "ascending"}]
    pages = query_data_source(dsid, token, sorts, ORG_MAX)
    orgs = [parse_org(p) for p in pages]
    orgs = [o for o in orgs if o.get("show")]

    posts, media_counts, skipped = fetch_org_posts(token)
    print(
        "関連団体の投稿: 媒体判定内訳 "
        + (", ".join(f"{k}={v}件" for k, v in media_counts.items()) or "該当なし")
        + (f" / 判定不能でスキップ={skipped}件" if skipped else "")
    )
    posts_by_org: dict[str, list[dict[str, Any]]] = {}
    for p in posts:
        posts_by_org.setdefault(p["org_id"], []).append(p)

    # note の取得に失敗した団体は、前回の notion-data.js にある記事を残す（失敗で投稿が消えないように）
    previous_items = {
        o.get("id"): o.get("items", []) for o in load_existing_data().get("orgs", [])
    }
    note_total = 0
    for o in orgs:
        org_posts = posts_by_org.get(o["id"], [])
        # 投稿DBの並び順（投稿日降順、fetch_org_postsで確定済み）をそのまま使う。
        # 表示側（orgEmbedSectionHTML）は先頭から ORG_POSTS_MAX 件を取るだけで再ソートしない。
        o["instagram"] = [p["url"] for p in org_posts if p["media"] == "instagram"]
        o["x"] = [p["url"] for p in org_posts if p["media"] == "x"]

        items: list[dict[str, Any]] = []
        note_url = o["links"].get("note", "")
        if note_url:
            rss_items = fetch_note_rss(note_url)
            if rss_items is None:
                rss_items = [
                    i for i in previous_items.get(o["id"], []) if i.get("source") == "note"
                ]
                print(f"note RSS: 取得失敗のため前回の記事を残します（{o.get('name', '')}・{len(rss_items)}件）")
            items.extend(rss_items)
            note_total += len(rss_items)
        save_images(items, "thumbnail")
        o["items"] = items

    print(f"note RSS: {note_total}件の記事を取得しました")
    return orgs


def load_existing_data() -> dict[str, Any]:
    """既存の notion-data.js があれば window.NOTION_DATA の中身を返す。

    ファイルが無い、またはパースに失敗した場合は空辞書を返す。
    """
    if not os.path.exists(OUTPUT_PATH):
        return {}
    try:
        with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
            content = f.read()
        start = content.index("{")
        json_str = content[start:].rstrip()
        if json_str.endswith(";"):
            json_str = json_str[:-1]
        return json.loads(json_str)
    except Exception:
        return {}


def describe_http_error(key: str, error: urllib.error.HTTPError) -> None:
    if error.code == 404:
        print(
            f"[警告] {key}DBの取得に失敗しました（HTTP 404）: "
            f"このDBにインテグレーションがコネクトされていない可能性があります。"
            f"Notion側でDBを開き「...」メニュー→「コネクト」から追加してください。"
        )
    else:
        print(f"[警告] {key}DBの取得に失敗しました（HTTP {error.code}）")


def main() -> None:
    token = get_token()
    if not token:
        print_setup_guide()
        sys.exit(1)

    existing = load_existing_data()
    overrides = load_image_overrides()
    if overrides:
        print(f"画像オーバーライド: {len(overrides)}件のマッピングを読み込みました")
    result: dict[str, list[dict[str, Any]]] = {}
    errors: dict[str, str] = {}
    image_total = 0
    image_success = 0
    override_total = 0

    tasks: list[tuple[str, str | None, Callable[[], list[dict[str, Any]]]]] = [
        ("news", "thumbnail", lambda: fetch_news(token)),
        ("events", "image", lambda: fetch_events(EVENT_DB_ID, token)),
        ("campaigns", "image", lambda: fetch_events(CAMPAIGN_DB_ID, token)),
        ("shops", "image", lambda: fetch_shops(token)),
        # 団体はitems（note RSS）内のthumbnailをfetch_orgs内部で個別に保存済みのため、
        # image_field=None にしてこのループ内の共通apply_image_overrides/save_images
        # （団体オブジェクト自体にはthumbnailフィールドが無い）をスキップする。
        ("orgs", None, lambda: fetch_orgs(token)),
        # 場所の台帳（地図タブの位置）。画像は持たない。
        # 2026-12-01: 公開を再開。地図を Google マップ（Maps JavaScript API）に替えたので、
        # Googleマップ由来の位置を Google の地図の上に置く形になった（11-30 に止めた理由が無くなった）。
        # Google 以外の地図に載せ替える時は、台帳の「位置の出どころ」を見て、Google 由来の行を除くこと。
        ("places", None, lambda: fetch_places(token)),
    ]
    # 体験・滞在DBは EXPERIENCE_NOTION_DB_ID が設定されている場合のみ取得する。
    if EXPERIENCE_DB_ID:
        tasks.append(
            ("experiences", "image", lambda: fetch_experiences(EXPERIENCE_DB_ID, token))
        )

    for key, image_field, fn in tasks:
        print(f"{key}を取得中...")
        try:
            items = fn()
            if image_field:
                # ローカル画像オーバーライドを最優先で適用（Notionを画像に使わない）
                applied = apply_image_overrides(items, image_field, overrides)
                override_total += applied
                if applied:
                    print(f"{key}: ローカル画像を{applied}件適用（Notion非経由）")
                if key == "shops":
                    t, s = save_shop_images(items, existing.get("shops", []))
                else:
                    t, s = save_images(items, image_field)
                image_total += t
                image_success += s
                if key == "news":
                    generic = mark_generic_thumbnails(items)
                    if generic:
                        print(f"news: ロゴ等の汎用サムネを{generic}件判定しました")
            result[key] = items
            print(f"{key}: {len(items)}件取得しました")
        except urllib.error.HTTPError as e:
            describe_http_error(key, e)
            errors[key] = f"HTTP {e.code}"
        except Exception as e:
            print(f"[警告] {key}DBの取得に失敗しました（{type(e).__name__}）")
            errors[key] = type(e).__name__

    # 失敗したDBは、既存 notion-data.js に該当キーがあれば温存する
    result_keys = ["news", "events", "campaigns", "shops", "orgs", "places"]
    if EXPERIENCE_DB_ID:
        result_keys.append("experiences")
    for key in result_keys:
        if key not in result:
            if key in existing:
                result[key] = existing[key]
                print(
                    f"{key}: 取得失敗のため既存データを温存します"
                    f"（{len(existing[key])}件）"
                )
            else:
                result[key] = []

    if errors and not any(result.values()):
        print(
            "すべてのDB取得に失敗し、温存できる既存データもありません。"
            "notion-data.js は更新しません。"
        )
        sys.exit(1)

    data = {
        "fetched": datetime.now(JST).strftime("%Y-%m-%d %H:%M"),
        "news": result.get("news", []),
        "events": result.get("events", []),
        "campaigns": result.get("campaigns", []),
        "shops": result.get("shops", []),
        "orgs": result.get("orgs", []),
        "places": result.get("places", []),
    }
    # 体験・滞在は、DB設定済みか既存データがある場合のみ書き出す（未設定時は
    # キー自体を省略し、既存の体験データがあれば温存する）。
    if EXPERIENCE_DB_ID or "experiences" in existing:
        data["experiences"] = result.get(
            "experiences", existing.get("experiences", [])
        )

    # 内容が前回と同じで日付も同じなら fetched を据え置き、差分を出さない
    # （毎時実行でも中身が変わった時だけ commit→デプロイされるようにするため）。
    # サイトの「更新」表示は日付のみなので、日が変わった最初の実行では更新する。
    prev_fetched = str(existing.get("fetched", ""))
    # 既存側はJSONから読んだ値なので、こちらもJSON往復で型をそろえて比較する
    content = json.loads(
        json.dumps({k: v for k, v in data.items() if k != "fetched"}, ensure_ascii=False)
    )
    prev_content = {k: v for k, v in existing.items() if k != "fetched"}
    if content == prev_content and prev_fetched[:10] == data["fetched"][:10]:
        data["fetched"] = prev_fetched
        print("内容に変化なし（同日）: fetched を据え置きます")

    if override_total:
        print(f"画像: ローカル手動画像を{override_total}件適用（Notion非経由）")
    if image_total:
        image_failed = image_total - image_success
        print(
            f"画像: {image_total}件中 {image_success}件保存, "
            f"{image_failed}件失敗（Notion由来）"
        )

    js = "/* 自動生成: scripts/fetch_notion.py が再生成します。手編集しないでください */\n"
    js += "window.NOTION_DATA = " + json.dumps(data, ensure_ascii=False, indent=2)
    js += ";\n"

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write(js)

    print(f"notion-data.js を書き出しました: {OUTPUT_PATH}")
    if errors:
        print(f"[注意] 取得に失敗したDB: {', '.join(errors.keys())}")


if __name__ == "__main__":
    main()
