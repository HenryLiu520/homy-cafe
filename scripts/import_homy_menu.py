#!/usr/bin/env python3
"""Import the exact Homy cafe menu transcribed from Downloads photos into the Homy backend via REST API."""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from typing import Any


def req(base_url: str, api_key: str, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    url = base_url.rstrip("/") + path
    headers = {"X-API-Key": api_key}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    r = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        print(f"ERROR {method} {path} -> HTTP {exc.code}: {raw}", file=sys.stderr)
        sys.exit(1)


MENU_DATA = [
    {
        "name": "经典咖啡",
        "category_type": "normal",
        "sort_order": 10,
        "items": [
            {"name": "Dirty", "price": 32},
            {"name": "黄油 Dirty", "price": 34},
            {"name": "冰川美式", "price": 26},
            {"name": "招牌美式 (冷/热)", "price": 22},
            {"name": "苹果美式", "price": 26},
            {"name": "橙C美式", "price": 26},
            {"name": "拿铁", "price": 32},
            {"name": "玫瑰花香拿铁", "price": 32},
            {"name": "厚椰拿铁", "price": 32},
            {"name": "燕麦拿铁", "price": 32},
            {"name": "抹茶拿铁 (无咖啡)", "price": 32},
            {"name": "黑芝麻燕麦拿铁", "price": 34},
            {"name": "摩卡", "price": 36},
            {"name": "黄油牛乳拿铁", "price": 36},
            {"name": "巧克力拿铁卡美罗", "price": 36, "badge": "推荐"},
        ],
    },
    {
        "name": "一豆两喝",
        "category_type": "combo",
        "sort_order": 20,
        "items": [
            {
                "name": "一豆两喝 (任选其一)",
                "item_type": "combo",
                "price": 28,
                "badge": "特惠",
                "variants": [
                    {"name": "美式+拿铁", "price": 28},
                    {"name": "美式+燕麦拿铁", "price": 28},
                    {"name": "美式+厚椰拿铁", "price": 28},
                ],
            }
        ],
    },
    {
        "name": "无咖啡因",
        "category_type": "normal",
        "sort_order": 30,
        "items": [
            {"name": "多肉葡萄", "price": 26},
            {"name": "蜂蜜柚子茶", "price": 24},
            {"name": "椰椰芒芒", "price": 24},
            {"name": "芭乐柠檬茶", "price": 26},
            {"name": "小麦苗柠檬茶", "price": 24},
            {"name": "菠萝百香气泡", "price": 24},
            {"name": "荔枝番石榴气泡", "price": 26},
            {"name": "朝日热牛奶", "price": 18},
        ],
    },
    {
        "name": "现榨果汁",
        "category_type": "normal",
        "sort_order": 40,
        "items": [
            {"name": "鲜橙汁", "price": 24},
            {"name": "冰激凌蜜瓜汁", "price": 26},
            {"name": "鲜梨汁", "price": 24},
            {"name": "葡萄汁 (待核对)", "price": 24, "description": "原菜单贴纸下方手写，请后台核对名称"},
        ],
    },
    {
        "name": "清心茶饮",
        "category_type": "normal",
        "sort_order": 50,
        "items": [
            {"name": "醇品熟普", "price": 68, "description": "/泡"},
            {"name": "经典生普", "price": 68, "description": "/泡"},
            {"name": "野放老枞佛手", "price": 98, "description": "/泡"},
            {"name": "果橙红茶 (果茶)", "price": 68, "badge": "推荐", "description": "/壶"},
        ],
    },
    {
        "name": "手工私厨甜品",
        "category_type": "normal",
        "sort_order": 60,
        "items": [
            {"name": "日式生吐司", "price": 28},
            {"name": "肉松吐司", "price": 32},
            {"name": "贝果", "price": 16},
            {"name": "原味巴斯克", "price": 32},
            {"name": "开心果巴斯克", "price": 38},
            {"name": "焦糖杏仁乳酪", "price": 24},
            {"name": "芒果/原味奶卷", "price": 20},
        ],
    },
    {
        "name": "轻食沙拉",
        "category_type": "normal",
        "sort_order": 70,
        "items": [
            {"name": "田园蔬菜沙拉", "price": 26},
            {"name": "凯撒沙拉", "price": 30},
            {"name": "鲜虾果蔬沙拉", "price": 32},
        ],
    },
    {
        "name": "滋补炖汤",
        "category_type": "normal",
        "sort_order": 80,
        "items": [
            {"name": "金汤辽参小米粥", "price": 29, "description": "原价25手写改为29"},
            {"name": "金汤佛跳墙", "price": 38},
            {"name": "菌菇鲜鸡汤", "price": 30},
            {"name": "人参乌鸡汤", "price": 32},
            {"name": "海带黄豆炖排骨", "price": 32},
        ],
    },
    {
        "name": "养颜下午茶",
        "category_type": "normal",
        "sort_order": 90,
        "items": [
            {"name": "桂花牛奶炖桃胶", "price": 28},
            {"name": "红枣牛奶炖桃胶", "price": 28},
            {"name": "香蕉牛奶炖桃胶", "price": 28},
            {"name": "陈皮莲子红豆沙", "price": 24},
            {"name": "醇香黑芝麻糊", "price": 22},
            {"name": "蜂蜜柚子酸奶", "price": 24},
        ],
    },
    {
        "name": "轻食简餐",
        "category_type": "normal",
        "sort_order": 100,
        "items": [
            {"name": "金枪鱼烤肠煎蛋三明治", "price": 28, "badge": "推荐"},
            {"name": "芝士火腿肉松三明治", "price": 25},
            {"name": "双蛋蔬菜三明治", "price": 22},
            {"name": "牛肉煎蛋三明治", "price": 26, "status": "discontinued", "description": "菜单手写标注停售"},
            {"name": "番茄肉酱意面", "price": 32, "badge": "推荐"},
            {"name": "黑椒肉酱意面", "price": 32, "badge": "推荐"},
            {"name": "意式鲜虾意面", "price": 34, "badge": "推荐"},
            {"name": "六重菌菇全麦披萨", "price": 30, "badge": "推荐"},
            {"name": "贝果三明治 (花生酱+烤肠)", "price": 26},
            {"name": "黄油蔓越莓贝果", "price": 24},
        ],
    },
]

SLIDES_DATA = [
    {"slot": "left", "tag_text": "门店活动", "title_text": "一豆两喝 · 仅 ¥28", "subtitle_text": "美式+拿铁 / 燕麦拿铁 / 厚椰拿铁 任选其一", "sort_order": 10},
    {"slot": "left", "tag_text": "手工私厨", "title_text": "每日现拌轻食沙拉", "subtitle_text": "田园蔬菜 ¥26 · 凯撒 ¥30 · 鲜虾果蔬 ¥32", "sort_order": 20},
    {"slot": "right", "tag_text": "店长推荐", "title_text": "巧克力拿铁卡美罗", "subtitle_text": "☆ 招牌特调咖啡 · 醇厚香甜", "sort_order": 10},
    {"slot": "right", "tag_text": "现烤轻食", "title_text": "六重菌菇全麦披萨", "subtitle_text": "☆ 搭配咖啡更佳 · 仅 ¥30", "sort_order": 20},
]


def import_all(base_url: str, api_key: str) -> None:
    print(f"Importing Homy menu into {base_url} ...")

    # Clear existing slides, combo items first, then products, then categories
    for s in req(base_url, api_key, "GET", "/api/v1/slides")["data"]:
        req(base_url, api_key, "DELETE", f"/api/v1/slides/{s['id']}")

    prods = req(base_url, api_key, "GET", "/api/v1/products")["data"]
    # Delete combos first so combo_items foreign keys referencing regular products are removed
    for p in sorted(prods, key=lambda x: 0 if x.get("item_type") == "combo" else 1):
        req(base_url, api_key, "DELETE", f"/api/v1/products/{p['id']}")

    for c in req(base_url, api_key, "GET", "/api/v1/categories")["data"]:
        req(base_url, api_key, "DELETE", f"/api/v1/categories/{c['id']}")

    total_items = 0
    for cat in MENU_DATA:
        c_res = req(
            base_url,
            api_key,
            "POST",
            "/api/v1/categories",
            {"name": cat["name"], "category_type": cat["category_type"], "sort_order": cat["sort_order"]},
        )["data"]
        cat_id = c_res["id"]

        for idx, item in enumerate(cat["items"], 1):
            payload = {
                "category_id": cat_id,
                "name": item["name"],
                "item_type": item.get("item_type", "single"),
                "price": item["price"],
                "badge": item.get("badge", ""),
                "description": item.get("description", ""),
                "status": item.get("status", "available"),
                "sort_order": idx * 10,
                "variants": item.get("variants", []),
            }
            req(base_url, api_key, "POST", "/api/v1/products", payload)
            total_items += 1

    for sl in SLIDES_DATA:
        req(base_url, api_key, "POST", "/api/v1/slides", sl)

    print(f"SUCCESS: Imported {len(MENU_DATA)} categories, {total_items} products/combos, {len(SLIDES_DATA)} slides.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--api-key", default="homy-dev-key-change-me")
    args = parser.parse_args()
    import_all(args.url, args.api_key)


if __name__ == "__main__":
    main()
