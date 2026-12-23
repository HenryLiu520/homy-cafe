from __future__ import annotations

import io
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _make_png(color=(120, 80, 50), size=(320, 240)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=color).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path: Path):
    data_dir = tmp_path / "data"
    os.environ["DATA_DIR"] = str(data_dir)
    os.environ["DB_PATH"] = str(data_dir / "test.db")
    os.environ["UPLOAD_DIR"] = str(data_dir / "uploads")
    os.environ["ADMIN_PASSWORD"] = "testpass"
    os.environ["HOMY_API_KEY"] = "test-api-key"

    # Re-point config module paths cleanly for test isolation
    from backend.app import config, main

    config.DATA_DIR = data_dir
    config.DB_PATH = data_dir / "test.db"
    config.UPLOAD_DIR = data_dir / "uploads"
    config.RAW_DIR = config.UPLOAD_DIR / "raw"
    config.WEBP_DIR = config.UPLOAD_DIR / "webp"
    config.THUMB_DIR = config.UPLOAD_DIR / "thumbs"
    config.ADMIN_PASSWORD = "testpass"
    config.HOMY_API_KEY = "test-api-key"

    with TestClient(main.app) as c:
        yield c


AUTH_HEADERS = {"X-API-Key": "test-api-key"}


def test_auth_and_login(client: TestClient):
    # Write endpoint requires auth
    r = client.get("/api/v1/categories")
    assert r.status_code == 401
    assert r.json()["ok"] is False

    # Wrong password
    r = client.post("/api/v1/auth/login", json={"password": "wrong"})
    assert r.status_code == 401

    # Valid login issues bearer token
    r = client.post("/api/v1/auth/login", json={"password": "testpass"})
    assert r.status_code == 200
    token = r.json()["data"]["token"]

    r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["data"]["auth_type"] == "session"

    # API key auth works too
    r = client.get("/api/v1/auth/me", headers=AUTH_HEADERS)
    assert r.status_code == 200
    assert r.json()["data"]["auth_type"] == "env_key"


def test_categories_products_variants_combos_and_statuses(client: TestClient):
    # 1. Create normal & combo categories
    cat_res = client.post("/api/v1/categories", json={"name": "测试咖啡", "category_type": "normal"}, headers=AUTH_HEADERS)
    assert cat_res.status_code == 201
    cat_id = cat_res.json()["data"]["id"]

    combo_cat_res = client.post("/api/v1/categories", json={"name": "测试套餐", "category_type": "combo"}, headers=AUTH_HEADERS)
    assert combo_cat_res.status_code == 201
    combo_cat_id = combo_cat_res.json()["data"]["id"]

    # Update category
    upd = client.patch(f"/api/v1/categories/{cat_id}", json={"name": "测试精品咖啡"}, headers=AUTH_HEADERS)
    assert upd.status_code == 200
    assert upd.json()["data"]["name"] == "测试精品咖啡"

    # 2. Create coffee with same-product multi-price variants (小杯/大杯)
    prod_res = client.post(
        "/api/v1/products",
        json={
            "category_id": cat_id,
            "name": "测试拿铁",
            "price": 28,
            "variants": [
                {"name": "小杯", "price": 28},
                {"name": "大杯", "price": 32},
                {"name": "停售杯型", "price": 40, "status": "discontinued"},
            ],
        },
        headers=AUTH_HEADERS,
    )
    assert prod_res.status_code == 201
    prod = prod_res.json()["data"]
    prod_id = prod["id"]
    assert prod["price_cents"] == 2800
    assert len(prod["variants"]) == 3

    # 3. Create sold_out and discontinued products
    p_sold = client.post(
        "/api/v1/products",
        json={"category_id": cat_id, "name": "临时售罄豆", "price": 42, "status": "sold_out"},
        headers=AUTH_HEADERS,
    ).json()["data"]

    p_stop = client.post(
        "/api/v1/products",
        json={"category_id": cat_id, "name": "已停售旧款", "price": 30, "status": "discontinued"},
        headers=AUTH_HEADERS,
    ).json()["data"]

    # 4. Create combo product inside combo category with sub-variants and combo_items
    combo = client.post(
        "/api/v1/products",
        json={
            "category_id": combo_cat_id,
            "name": "测试双人套餐",
            "item_type": "combo",
            "price": 56,
            "variants": [
                {"name": "拿铁+美式", "price": 56},
                {"name": "双杯拿铁", "price": 60, "status": "sold_out"},
            ],
            "combo_items": [{"component_product_id": prod_id, "quantity": 2}],
        },
        headers=AUTH_HEADERS,
    ).json()["data"]
    assert combo["item_type"] == "combo"
    assert len(combo["combo_items"]) == 1
    assert len(combo["variants"]) == 2

    # 5. Public display hides discontinued products & variants, but SHOWS sold_out
    pub = client.get("/api/v1/public/display/homy-main-24").json()["data"]
    test_cat = next(c for c in pub["categories"] if c["id"] == cat_id)
    visible_names = [p["name"] for p in test_cat["products"]]
    assert "测试拿铁" in visible_names
    assert "临时售罄豆" in visible_names
    assert "已停售旧款" not in visible_names

    pub_latte = next(p for p in test_cat["products"] if p["id"] == prod_id)
    pub_variant_names = [v["name"] for v in pub_latte["variants"]]
    assert "小杯" in pub_variant_names
    assert "大杯" in pub_variant_names
    assert "停售杯型" not in pub_variant_names

    # 6. Daily reset restores sold_out -> available, leaves discontinued untouched
    reset = client.post("/api/v1/system/daily-reset", headers=AUTH_HEADERS).json()["data"]
    assert reset["reset_products"] >= 1
    assert reset["reset_variants"] >= 1

    assert client.get(f"/api/v1/products/{p_sold['id']}", headers=AUTH_HEADERS).json()["data"]["status"] == "available"
    assert client.get(f"/api/v1/products/{p_stop['id']}", headers=AUTH_HEADERS).json()["data"]["status"] == "discontinued"
    combo_after = client.get(f"/api/v1/products/{combo['id']}", headers=AUTH_HEADERS).json()["data"]
    assert all(v["status"] == "available" for v in combo_after["variants"])


def test_media_crud_and_slide_separated_updates(client: TestClient):
    from backend.app import config

    # Upload media
    up = client.post(
        "/api/v1/media",
        files={"file": ("latte.png", _make_png((180, 120, 80)), "image/png")},
        data={"title": "拿铁主图", "usage_type": "slide"},
        headers=AUTH_HEADERS,
    )
    assert up.status_code == 201
    m = up.json()["data"]
    mid = m["id"]
    assert m["title"] == "拿铁主图"
    assert m["width"] == 320 and m["height"] == 240

    # Verify disk files exist
    webp_rel = m["webp_url"].split("?")[0].removeprefix("/uploads/")
    thumb_rel = m["thumb_url"].split("?")[0].removeprefix("/uploads/")
    assert (config.UPLOAD_DIR / webp_rel).is_file()
    assert (config.UPLOAD_DIR / thumb_rel).is_file()

    # Create slide with initial photo + 3 texts
    sl = client.post(
        "/api/v1/slides",
        json={
            "slot": "left",
            "media_id": mid,
            "tag_text": "活动标签",
            "title_text": "原始标题",
            "subtitle_text": "原始副标题",
        },
        headers=AUTH_HEADERS,
    ).json()["data"]
    sid = sl["id"]

    # Update ONLY one text field -> photo and other 2 texts must stay intact
    sl_t = client.patch(f"/api/v1/slides/{sid}/texts", json={"title_text": "新标题"}, headers=AUTH_HEADERS).json()["data"]
    assert sl_t["media_id"] == mid
    assert sl_t["tag_text"] == "活动标签"
    assert sl_t["title_text"] == "新标题"
    assert sl_t["subtitle_text"] == "原始副标题"

    # Clear ONLY photo -> all 3 texts must stay intact
    sl_m = client.put(f"/api/v1/slides/{sid}/media", json={"media_id": None}, headers=AUTH_HEADERS).json()["data"]
    assert sl_m["media_id"] is None
    assert sl_m["tag_text"] == "活动标签"
    assert sl_m["title_text"] == "新标题"
    assert sl_m["subtitle_text"] == "原始副标题"

    # Replace media file in place
    rep = client.put(
        f"/api/v1/media/{mid}/file",
        files={"file": ("latte_v2.png", _make_png((40, 90, 130), size=(400, 300)), "image/png")},
        headers=AUTH_HEADERS,
    )
    assert rep.status_code == 200
    assert rep.json()["data"]["width"] == 400

    # Delete media cleans up disk files
    new_webp_rel = rep.json()["data"]["webp_url"].split("?")[0].removeprefix("/uploads/")
    d = client.delete(f"/api/v1/media/{mid}", headers=AUTH_HEADERS)
    assert d.status_code == 200
    assert not (config.UPLOAD_DIR / new_webp_rel).exists()


def test_wifi_update_and_ai_tools(client: TestClient):
    r = client.patch(
        "/api/v1/screens/homy-main-24",
        json={"wifi_ssid": "Homy_5G", "wifi_password": "newpassword123"},
        headers=AUTH_HEADERS,
    )
    assert r.status_code == 200

    pub = client.get("/api/v1/public/display/homy-main-24").json()["data"]
    assert pub["screen"]["wifi_ssid"] == "Homy_5G"
    assert pub["screen"]["wifi_password"] == "newpassword123"

    tools = client.get("/api/v1/ai/tools").json()["data"]["tools"]
    names = {t["function"]["name"] for t in tools}
    assert {"list_products", "create_product", "set_product_status", "set_slide_texts", "set_slide_media", "update_wifi", "trigger_daily_reset"} <= names

    # OpenAPI schema accessible for AI/code-gen clients
    oa = client.get("/openapi.json")
    assert oa.status_code == 200
    assert oa.json()["info"]["title"] == "Homy Cafe Backend API"

    # Admin static UI served
    adm = client.get("/admin/")
    assert adm.status_code == 200
    assert "HOMY" in adm.text.upper()

    # 27-inch Display static UI & assets served
    disp = client.get("/display/")
    assert disp.status_code == 200
    assert "homy-screen" in disp.text
    assert client.get("/display/styles.css").status_code == 200
    assert client.get("/display/app.js").status_code == 200


def test_host_domain_isolation_and_sse_events(client: TestClient):
    from backend.app.events import event_bus

    menu_headers = {"Host": "menu.local"}
    manage_headers = {"Host": "manage.local"}

    # menu.local serves display at root and public API, blocks everything else
    r_root = client.get("/", headers=menu_headers)
    assert r_root.status_code == 200
    assert "homy-screen" in r_root.text
    assert client.get("/styles.css", headers=menu_headers).status_code == 200
    assert client.get("/app.js", headers=menu_headers).status_code == 200
    assert client.get("/api/v1/public/display/homy-main-24", headers=menu_headers).status_code == 200
    assert client.get("/health", headers=menu_headers).status_code == 200

    assert client.get("/admin/", headers=menu_headers).status_code == 403
    assert client.get("/api/v1/products", headers={**menu_headers, **AUTH_HEADERS}).status_code == 403
    assert client.get("/docs", headers=menu_headers).status_code == 403
    assert client.get("/openapi.json", headers=menu_headers).status_code == 403

    # manage.local serves admin at root and full API/docs
    m_root = client.get("/", headers=manage_headers)
    assert m_root.status_code == 200
    assert "login-form" in m_root.text
    assert client.get("/api/v1/products", headers={**manage_headers, **AUTH_HEADERS}).status_code == 200
    assert client.get("/docs", headers=manage_headers).status_code == 200

    # Verify SSE event bus emits screen.updated and menu.updated on mutations
    q = event_bus.subscribe()
    try:
        client.patch(
            "/api/v1/screens/homy-main-24",
            json={"wifi_ssid": "Homy_SSE_Test"},
            headers=AUTH_HEADERS,
        )
        msg = q.get_nowait()
        assert msg["type"] == "screen.updated"
    finally:
        event_bus.unsubscribe(q)
