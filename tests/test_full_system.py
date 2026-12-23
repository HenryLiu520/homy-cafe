from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import config
from backend.app.db import _run_migrations, db_session, init_db
from backend.app.main import app
from backend.app.routers.ai_assistant import TOOL_SCHEMAS, execute_tool
from backend.app.seed import seed_db


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    upload_dir = data_dir / "uploads"
    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(config, "DB_PATH", data_dir / "homy_cafe.db")
    monkeypatch.setattr(config, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(config, "RAW_DIR", upload_dir / "raw")
    monkeypatch.setattr(config, "WEBP_DIR", upload_dir / "webp")
    monkeypatch.setattr(config, "THUMB_DIR", upload_dir / "thumbs")
    config.ensure_directories()
    init_db()
    seed_db()
    with TestClient(app) as c:
        yield c


def _auth_headers() -> dict[str, str]:
    return {"X-API-Key": config.HOMY_API_KEY}


def test_triple_carousel_slots_and_separated_updates(client: TestClient):
    h = _auth_headers()
    # Create a center slot slide
    r = client.post(
        "/api/v1/slides",
        headers=h,
        json={
            "slot": "center",
            "tag_text": "招牌特惠",
            "title_text": "冬季限定热饮",
            "subtitle_text": "每日现做",
            "is_active": True,
        },
    )
    assert r.status_code == 201
    sid = r.json()["data"]["id"]

    # Update only texts, verify slot remains center
    r2 = client.patch(
        f"/api/v1/slides/{sid}/texts",
        headers=h,
        json={"title_text": "金汤辽参小米粥"},
    )
    assert r2.status_code == 200
    assert r2.json()["data"]["title_text"] == "金汤辽参小米粥"
    assert r2.json()["data"]["slot"] == "center"

    # Public display exposes left, center, right, all
    pub = client.get("/api/v1/public/display/homy-main-24").json()["data"]
    assert "left" in pub["slides"]
    assert "center" in pub["slides"]
    assert "right" in pub["slides"]
    assert any(s["id"] == sid for s in pub["slides"]["center"])
    assert pub["ui_version"].startswith("2026")


def test_category_emoji_and_featured_big_cards(client: TestClient):
    h = _auth_headers()
    cats = client.get("/api/v1/categories", headers=h).json()["data"]
    cat_id = cats[0]["id"]
    prods = client.get(f"/api/v1/products?category_id={cat_id}", headers=h).json()["data"]
    p1, p2 = prods[0]["id"], prods[1]["id"]

    r = client.patch(
        f"/api/v1/categories/{cat_id}",
        headers=h,
        json={
            "emoji": "☕",
            "featured_count": 2,
            "featured_product_ids": [p1, p2],
        },
    )
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["emoji"] == "☕"
    assert d["featured_count"] == 2
    assert d["featured_product_ids"] == [p1, p2]

    pub = client.get("/api/v1/public/display/homy-main-24").json()["data"]
    pub_cat = next(c for c in pub["categories"] if c["id"] == cat_id)
    assert pub_cat["emoji"] == "☕"
    assert pub_cat["featured_count"] == 2
    assert pub_cat["featured_product_ids"] == [p1, p2]


def test_no_cache_headers_and_strict_menu_host_isolation(client: TestClient):
    # Display HTML/CSS/JS must return Cache-Control: no-store
    r_html = client.get("/", headers={"Host": "menu.local"})
    assert r_html.status_code == 200
    assert "no-store" in r_html.headers.get("cache-control", "")

    # Public menu host MUST block AI chat, admin, docs, and private APIs with 403
    for method, path in [
        ("POST", "/api/v1/ai/chat"),
        ("GET", "/api/v1/ai/status"),
        ("GET", "/admin/"),
        ("GET", "/docs"),
        ("GET", "/api/v1/products"),
    ]:
        resp = client.request(method, path, headers={"Host": "menu.local"})
        assert resp.status_code == 403, f"Expected 403 for {method} {path}, got {resp.status_code}"

    # Manage host serves admin SPA with no-store
    r_adm = client.get("/", headers={"Host": "manage.local"})
    assert r_adm.status_code == 200
    assert "no-store" in r_adm.headers.get("cache-control", "")


def test_sqlite_lossless_migration_from_legacy_schema(tmp_path: Path):
    db_file = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_file))
    conn.row_factory = sqlite3.Row
    # Simulate old v1 schema (no emoji/featured_count/featured_product_ids, slides without 'center')
    conn.executescript(
        """
        CREATE TABLE screens (id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE);
        CREATE TABLE media_assets (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT);
        CREATE TABLE categories (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          screen_id INTEGER,
          name TEXT NOT NULL,
          category_type TEXT NOT NULL DEFAULT 'normal',
          sort_order INTEGER NOT NULL DEFAULT 0,
          is_active INTEGER NOT NULL DEFAULT 1,
          created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE products (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT);
        CREATE TABLE slides (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          screen_id INTEGER,
          slot TEXT NOT NULL DEFAULT 'left' CHECK (slot IN ('left', 'right', 'any')),
          media_id INTEGER,
          linked_product_id INTEGER,
          tag_text TEXT NOT NULL DEFAULT '',
          title_text TEXT NOT NULL DEFAULT '',
          subtitle_text TEXT NOT NULL DEFAULT '',
          sort_order INTEGER NOT NULL DEFAULT 0,
          is_active INTEGER NOT NULL DEFAULT 1,
          start_at DATETIME,
          end_at DATETIME,
          created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO categories (name) VALUES ('经典咖啡');
        INSERT INTO slides (slot, title_text) VALUES ('left', '旧活动');
        """
    )
    _run_migrations(conn)
    conn.commit()

    # Verify new columns exist & existing row preserved
    cat = conn.execute("SELECT * FROM categories WHERE name = '经典咖啡'").fetchone()
    assert cat["emoji"] == ""
    assert cat["featured_count"] == 0
    assert cat["featured_product_ids"] == "[]"

    # Verify 'center' slot now accepted & old slide preserved
    conn.execute("INSERT INTO slides (slot, title_text) VALUES ('center', '新中间屏')")
    slides = conn.execute("SELECT slot, title_text FROM slides ORDER BY id").fetchall()
    assert [(s["slot"], s["title_text"]) for s in slides] == [("left", "旧活动"), ("center", "新中间屏")]
    conn.close()


def test_ai_tool_executor_full_lifecycle_and_guardrails(client: TestClient):
    assert len(TOOL_SCHEMAS) == 22

    # 1. Overview
    ok, ov, _ = execute_tool("get_menu_overview", {})
    assert ok and len(ov["categories"]) >= 1

    # 2. Create category -> Create product -> Update price -> Set sold_out -> Daily reset -> Delete
    ok, c_res, _ = execute_tool("create_category", {"name": "测试分类", "emoji": "🧪"})
    assert ok
    cid = c_res["id"]

    ok, p_res, _ = execute_tool(
        "create_product",
        {"category_id": cid, "name": "AI测试拿铁", "price": 33, "badge": "新品"},
    )
    assert ok
    pid = p_res["id"]

    # Non-empty category delete must fail safely
    ok_del_fail, _, _ = execute_tool("delete_category", {"category_id": cid})
    assert not ok_del_fail

    ok, _, _ = execute_tool("set_product_status", {"product_id": pid, "status": "sold_out"})
    assert ok

    ok, reset_res, _ = execute_tool("trigger_daily_reset", {})
    assert ok and reset_res["reset_products"] >= 1

    ok, _, _ = execute_tool("update_screen_settings", {"brand_title": "HOMY 後素", "wifi_ssid": "HomyTest"})
    assert ok

    ok, _, _ = execute_tool("delete_product", {"product_id": pid})
    assert ok
    ok, _, _ = execute_tool("delete_category", {"category_id": cid})
    assert ok

    # Unknown tool rejected cleanly
    ok_bad, _, _ = execute_tool("run_shell_command", {"cmd": "rm -rf /"})
    assert not ok_bad

    # Verify audit logs recorded ai:deepseek
    with db_session() as conn:
        cnt = conn.execute("SELECT COUNT(*) AS c FROM audit_logs WHERE actor = 'ai:deepseek'").fetchone()["c"]
        assert cnt >= 5


def test_media_preset_auto_crop_ratios(client: TestClient):
    import io
    from PIL import Image
    from backend.app.media_service import crop_media_to_preset

    # Upload an extreme 9:16 portrait image (540x960)
    buf = io.BytesIO()
    Image.new("RGB", (540, 960), (140, 80, 45)).save(buf, format="JPEG")
    buf.seek(0)
    r = client.post(
        "/api/v1/media",
        headers=_auth_headers(),
        files={"file": ("tall_phone.jpg", buf.getvalue(), "image/jpeg")},
        data={"title": "竖图测试", "usage_type": "general"},
    )
    assert r.status_code == 201
    mid = r.json()["data"]["id"]

    # Crop via AI tool to slide (1200x750), featured (960x640), item (600x600)
    for preset, expected in [("slide", (1200, 750)), ("featured", (960, 640)), ("item", (600, 600))]:
        ok, info, _ = execute_tool("crop_media_for_slot", {"media_id": mid, "preset": preset, "focus_y": "top"})
        assert ok
        assert (info["width"], info["height"]) == expected
        with db_session() as conn:
            row = conn.execute("SELECT webp_path FROM media_assets WHERE id = ?", (mid,)).fetchone()
        with Image.open(config.UPLOAD_DIR / row["webp_path"]) as cropped:
            assert cropped.size == expected

