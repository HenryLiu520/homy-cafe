from __future__ import annotations

from . import config
from .auth import hash_api_key
from .db import db_session, utc_now_iso


def seed_db() -> None:
    now = utc_now_iso()
    with db_session() as conn:
        # 1. Default Screen: homy-main-24
        conn.execute(
            """
            INSERT OR IGNORE INTO screens
              (code, name, brand_title, theme, menu_columns, show_item_photos,
               carousel_interval_sec, wifi_ssid, wifi_password, daily_reset_time, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                config.DEFAULT_SCREEN_CODE,
                "Homy 主菜单屏 (27寸)",
                "Homy",
                "espresso-dark",
                4,
                1,
                7,
                "Homy_Cafe",
                "homy8888",
                "04:00",
                now,
            ),
        )
        screen = conn.execute(
            "SELECT id FROM screens WHERE code = ?", (config.DEFAULT_SCREEN_CODE,)
        ).fetchone()
        screen_id = screen["id"]

        # 2. Seed default API key record from HOMY_API_KEY
        dev_hash = hash_api_key(config.HOMY_API_KEY)
        conn.execute(
            """
            INSERT OR IGNORE INTO api_keys (name, key_prefix, key_hash, role, is_active, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            ("默认环境密钥", config.HOMY_API_KEY[:8], dev_hash, "owner", now),
        )

        # Only seed sample menu data when categories table is completely empty
        cat_count = conn.execute("SELECT COUNT(*) AS c FROM categories").fetchone()["c"]
        if cat_count > 0:
            return

        # 3. Categories (normal + combo)
        categories_seed = [
            ("意式经典", "normal", 10),
            ("门店特调", "normal", 20),
            ("手冲单品", "normal", 30),
            ("手工烘焙", "normal", 40),
            ("超值套餐", "combo", 50),
        ]
        cat_ids: dict[str, int] = {}
        for name, ctype, order in categories_seed:
            cur = conn.execute(
                """
                INSERT INTO categories (screen_id, name, category_type, sort_order, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, 1, ?, ?)
                """,
                (screen_id, name, ctype, order, now, now),
            )
            cat_ids[name] = cur.lastrowid

        # 4. Products (single + variants + combo + combo sub-variants)
        def add_product(cat_name: str, name: str, price_cents: int, *, item_type: str = "single", badge: str = "", desc: str = "", status: str = "available", order: int = 0) -> int:
            cur = conn.execute(
                """
                INSERT INTO products
                  (category_id, name, item_type, price_cents, badge, description, status, auto_reset_daily, sort_order, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (cat_ids[cat_name], name, item_type, price_cents, badge, desc, status, order, now, now),
            )
            return cur.lastrowid

        def add_variant(product_id: int, name: str, price_cents: int, *, status: str = "available", order: int = 0) -> int:
            cur = conn.execute(
                """
                INSERT INTO product_variants
                  (product_id, name, price_cents, status, auto_reset_daily, sort_order, created_at, updated_at)
                VALUES (?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (product_id, name, price_cents, status, order, now, now),
            )
            return cur.lastrowid

        americano_id = add_product("意式经典", "美式咖啡", 2400, order=10)
        add_variant(americano_id, "小杯", 2400, order=1)
        add_variant(americano_id, "大杯", 2800, order=2)

        latte_id = add_product("意式经典", "经典拿铁", 2800, badge="推荐", order=20)
        add_variant(latte_id, "小杯", 2800, order=1)
        add_variant(latte_id, "大杯", 3200, order=2)

        add_product("意式经典", "澳白 Flat White", 3000, order=30)

        coconut_id = add_product("门店特调", "生椰拿铁", 3200, badge="热销", order=10)
        add_variant(coconut_id, "小杯", 3200, order=1)
        add_variant(coconut_id, "大杯", 3600, order=2)

        add_product("门店特调", "桂花酒酿 Dirty", 3600, badge="限定", order=20)
        add_product("手冲单品", "巴拿马花蝴蝶", 4200, badge="本周豆单", order=10)

        croissant_id = add_product("手工烘焙", "海盐黄油可颂", 2200, status="sold_out", order=10)
        basque_id = add_product("手工烘焙", "原味巴斯克", 3400, badge="热销", order=20)

        # Combo inside combo category with sub-variants (combo options)
        morning_combo_id = add_product("超值套餐", "工作日早餐套餐", 3800, item_type="combo", badge="立减8元", desc="08:00-10:30", order=10)
        add_variant(morning_combo_id, "美式+可颂", 3800, order=1)
        add_variant(morning_combo_id, "拿铁+可颂", 4200, order=2)
        conn.execute(
            "INSERT INTO combo_items (combo_product_id, component_product_id, quantity) VALUES (?, ?, 1)",
            (morning_combo_id, americano_id),
        )
        conn.execute(
            "INSERT INTO combo_items (combo_product_id, component_product_id, quantity) VALUES (?, ?, 1)",
            (morning_combo_id, croissant_id),
        )

        tea_combo_id = add_product("超值套餐", "下午茶双人套", 5800, item_type="combo", badge="立减12元", desc="14:00-17:30", order=20)
        add_variant(tea_combo_id, "巴斯克+拿铁", 5000, order=1)
        add_variant(tea_combo_id, "巴斯克+双杯拿铁", 7200, order=2)
        conn.execute(
            "INSERT INTO combo_items (combo_product_id, component_product_id, quantity) VALUES (?, ?, 1)",
            (tea_combo_id, basque_id),
        )
        conn.execute(
            "INSERT INTO combo_items (combo_product_id, component_product_id, quantity) VALUES (?, ?, 1)",
            (tea_combo_id, latte_id),
        )

        # 5. Slides (left=activity, right=featured) with separated 3 text fields
        slides_seed = [
            (screen_id, "left", None, morning_combo_id, "门店活动", "工作日早餐组合 · 立减 ¥8", "08:00–10:30 任意意式搭配现烤可颂", 10),
            (screen_id, "left", None, tea_combo_id, "下午茶优惠", "巴斯克 + 拿铁套餐 · 立减 ¥12", "14:00–17:30 每日限量供应", 20),
            (screen_id, "right", None, None, "推荐单品", "桂花酒酿 Dirty", "秋季限定 · 双份精萃配手工糖桂花", 10),
            (screen_id, "right", None, None, "本周手冲", "巴拿马 · 花蝴蝶", "波奎特水洗 · 白花柑橘与蜂蜜回甘", 20),
        ]
        for s in slides_seed:
            conn.execute(
                """
                INSERT INTO slides
                  (screen_id, slot, media_id, linked_product_id, tag_text, title_text, subtitle_text, sort_order, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (*s, now, now),
            )
