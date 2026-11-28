#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""早明浦ダムの貯水率を香川県「かがわの水」のページから取得し、dam-data.js を生成するスクリプト。

- 標準ライブラリのみで動く（pip依存なし。fetch_notion.py と同じ流儀）。
- アクセス先は www.pref.kagawa.lg.jp のみに限定する（guard_url。他ドメインへは一切アクセスしない）。
- 取得は GitHub Actions で1日1回（.github/workflows/update-dam-data.yml）。県のページは平日に
  「○月○日（0時現在）」の値へ更新される。表示側は必ず「○月○日 0時時点」を併記し、
  今この瞬間の値であるかのような誤解を避ける。

## 取得元（2026-11-29 切り替え・本人裁定）
`https://www.pref.kagawa.lg.jp/mizusigen/mizu/kfvn.html`（香川県 水資源対策課「かがわの水 KAGAwater」）

    <h2>早明浦ダム2026年11月27日（0時現在）</h2>
    <table class="datatable">
      <tr><th>利水容量（100％）</th><th>現在貯水率</th><th>平年貯水率</th></tr>
      <tr><td>140百万立方メートル</td><td>63.2%</td><td>91.4%</td></tr>
    </table>

- 見出しの日付と時刻を observedAt に、表の「現在貯水率」を rate に、「平年貯水率」
  （同じ日の平均。県の注記では昭和50年〜前年）を normalRate に、「利水容量」を capacity に入れる。
- 表の列は見出し（th）の文言で対応づける。列の順番が変わっても読めるが、見出しの文言や
  「早明浦ダム○年○月○日（○時現在）」の形が変わったら失敗として既存ファイルを残す。
- 県の値は利水容量に対する貯水率で、新聞などで報じられる「早明浦ダムの貯水率」と同じ定義。
  2026-11-03 まで使っていた取得元の「貯水率」ともつながる。
- 貯水量・流入量・放流量は県のページに無いので出力しない（表示側は値のある行だけ出す）。

## これまでの取得元と、使わない理由
- 国交省 水文水質データベース（www1.river.go.jp の DspDamData.exe）: 2026-09〜11-03 に使用。
  2026-11-04 ごろのサイト刷新で旧CGIがすべて 404 になった（廃止）。新サイトは robots.txt で
  API（/water-inf-app/）と検索画面を巡回禁止にし、APIは機械アクセスに 403 を返す。
- 国交省 川の防災情報（www.river.go.jp）: 値は公開JSONにあるが、「取り扱い上の注意」に
  「ツール等による定期的なデータ収集は…お控えいただきますようお願いいたします」とある。
  人が最新値を見る先としてリンクするだけにする（site-widgets-data.js の dam.currentUrl）。

使い方:
    python scripts/fetch_dam.py

失敗時（ネットワークエラー・想定外のページ構造）は既存の dam-data.js を上書きせず、非0で終了する。
県のページがまだ更新されていない（前回と同じ日付・同じ値）ときは何も書かずに正常終了する
（取得時刻だけが変わるコミットを作らない）。
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urljoin, urlparse

JST = timezone(timedelta(hours=9))

DAM_NAME = "早明浦ダム"
ALLOWED_HOST = "www.pref.kagawa.lg.jp"
SOURCE_URL = f"https://{ALLOWED_HOST}/mizusigen/mizu/kfvn.html"
SOURCE_NAME = "香川県「かがわの水」"
RATE_LABEL = "貯水率"
# 貯水率として受け入れる範囲（%）。洪水期の前後などに 100 を少し超えることはあり得る。
RATE_MIN, RATE_MAX = 0.0, 150.0

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
OUTPUT_PATH = os.path.join(REPO_ROOT, "dam-data.js")


def guard_url(url: str) -> str:
    """www.pref.kagawa.lg.jp 以外へのアクセスを拒否する。相対URLは絶対URLへ解決してから検証する。"""
    absolute = urljoin(SOURCE_URL, url)
    host = urlparse(absolute).hostname or ""
    if host != ALLOWED_HOST:
        raise SystemExit(f"許可されていないドメインです: {host}（{ALLOWED_HOST} のみ許可）")
    return absolute


def fetch_bytes(url: str) -> bytes:
    url = guard_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "kotohira-news-dam-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def cell_text(fragment: str) -> str:
    """セルの中身からタグを除き、空白を詰めた文字列にする。"""
    return re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]+>", " ", fragment)))


def parse_percent(text: str) -> float | None:
    m = re.match(r"^(\d+(?:\.\d+)?)[%％]", text)
    if not m:
        return None
    value = float(m.group(1))
    return value if RATE_MIN <= value <= RATE_MAX else None


HEADING_RE = re.compile(
    r"<h2[^>]*>\s*早明浦ダム\s*(\d{4})年(\d{1,2})月(\d{1,2})日\s*[（(]\s*(\d{1,2})時現在\s*[）)]\s*</h2>"
    r"(.*?)</table>",
    re.S,
)


def parse_page(page_html: str) -> dict[str, Any]:
    """県のページから早明浦ダムの見出しと直後の表を読む。読めなければ例外にする。"""
    m = HEADING_RE.search(page_html)
    if not m:
        raise RuntimeError("「早明浦ダム○年○月○日（○時現在）」の見出しと表が見つかりません")
    y, mo, d, h = (int(g) for g in m.groups()[:4])
    try:
        observed = datetime(y, mo, d) + timedelta(hours=h)
    except ValueError as e:
        raise RuntimeError(f"見出しの日付が不正です: {y}-{mo}-{d} {h}時") from e
    if observed > datetime.now(JST).replace(tzinfo=None) + timedelta(days=1):
        raise RuntimeError(f"見出しの日付が未来です: {observed:%Y-%m-%d %H:%M}")

    table = m.group(5)
    headers = [cell_text(c) for c in re.findall(r"<th[^>]*>(.*?)</th>", table, re.S)]
    cells = [cell_text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", table, re.S)]
    if not headers or len(headers) != len(cells):
        raise RuntimeError(f"表の見出しと値の数が合いません（見出し{len(headers)}・値{len(cells)}）")
    by_header = dict(zip(headers, cells))

    def find(keyword: str) -> str:
        return next((v for k, v in by_header.items() if keyword in k), "")

    rate = parse_percent(find("現在貯水率"))
    if rate is None:
        raise RuntimeError(f"現在貯水率を読めません: {find('現在貯水率')!r}")
    cap = re.match(r"^(\d+(?:\.\d+)?)百万立方メートル", find("利水容量"))
    return {
        "observedAt": observed.strftime("%Y-%m-%dT%H:%M"),
        "rate": rate,
        "normalRate": parse_percent(find("平年貯水率")),
        "capacity": float(cap.group(1)) if cap else None,
    }


def fetch_dam_observation() -> dict[str, Any]:
    return parse_page(fetch_bytes(SOURCE_URL).decode("utf-8"))


def load_existing() -> str | None:
    if not os.path.exists(OUTPUT_PATH):
        return None
    with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
        return f.read()


def parse_dam_js(text: str | None) -> dict[str, Any] | None:
    """dam-data.js（window.DAM_DATA = {...};）の中身を辞書で返す。読めなければ None。"""
    if not text:
        return None
    m = re.search(r"window\.DAM_DATA\s*=\s*(\{.*\})\s*;", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except ValueError:
        return None


# サイトの「直近7日の推移」グラフ用に、観測ごとの貯水率を dam-data.js 自体に貯めておく
# （ブラウザはgit履歴を読めないため）。最新の観測日から HISTORY_DAYS 日分だけ残す。
HISTORY_DAYS = 7


def merge_history(history: list[dict[str, Any]], observed_at: str, rate: float) -> list[dict[str, Any]]:
    points = {str(p["t"]): float(p["rate"]) for p in history if p.get("t") and p.get("rate") is not None}
    points[observed_at] = float(rate)
    ordered = sorted(points.items())
    last_day = datetime.fromisoformat(ordered[-1][0]).date()
    since = last_day - timedelta(days=HISTORY_DAYS - 1)
    return [
        {"t": t, "rate": r} for t, r in ordered
        if datetime.fromisoformat(t).date() >= since
    ]


def render_js(data: dict[str, Any]) -> str:
    js = "/* 自動生成: scripts/fetch_dam.py が1日1回（GitHub Actions）再生成します。手編集しないでください。\n"
    js += "   早明浦ダムの貯水率（香川県「かがわの水」より。平日に0時現在の値へ更新される）。観測日時を必ず併記して表示すること。\n"
    js += "   normalRate は同じ日の平年値、capacity は利水容量。history は直近7日の貯水率（サイトの推移グラフ用・古い順）。 */\n"
    js += "window.DAM_DATA = " + json.dumps(data, ensure_ascii=False, indent=2)
    js += ";\n"
    return js


# この項目がすべて前回と同じなら「県のページは未更新」とみなして書き換えない。
SAME_KEYS = ("observedAt", "rate", "normalRate", "capacity", "sourceUrl")


def main() -> None:
    try:
        obs = fetch_dam_observation()
    except Exception as e:
        print(f"[エラー] 早明浦ダムのデータ取得に失敗しました（{type(e).__name__}: {e}）")
        if load_existing() is not None:
            print("既存の dam-data.js は変更せず保持します。")
        sys.exit(1)

    data = {
        "name": DAM_NAME,
        "observedAt": obs["observedAt"],
        "rate": obs["rate"],
        "rateLabel": RATE_LABEL,
        "normalRate": obs["normalRate"],
        "capacity": obs["capacity"],
        "capacityUnit": "百万m³",
        "fetchedAt": datetime.now(JST).strftime("%Y-%m-%d %H:%M"),
        "sourceName": SOURCE_NAME,
        "sourceUrl": SOURCE_URL,
    }
    previous = parse_dam_js(load_existing()) or {}
    if all(previous.get(k) == data[k] for k in SAME_KEYS):
        print(f"県のページは前回と同じ内容です（{obs['observedAt']} {obs['rate']}%）。dam-data.js は書き換えません。")
        return
    data["history"] = merge_history(previous.get("history") or [], obs["observedAt"], obs["rate"])

    with open(OUTPUT_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(render_js(data))

    print(f"dam-data.js を書き出しました: {OUTPUT_PATH}")
    print(f"観測日時={obs['observedAt']} {RATE_LABEL}={obs['rate']} 平年={obs['normalRate']} 利水容量={obs['capacity']}")


if __name__ == "__main__":
    main()
