#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any


def _default_url() -> str:
    return os.getenv("HOMY_URL", "http://127.0.0.1:8000").rstrip("/")


def _default_api_key() -> str:
    return os.getenv("HOMY_API_KEY", "homy-dev-key-change-me")


def _api_request(
    base_url: str,
    api_key: str,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    query: dict[str, Any] | None = None,
) -> dict[str, Any]:
    url = base_url.rstrip("/") + path
    if query:
        filtered = {k: v for k, v in query.items() if v is not None and v != ""}
        if filtered:
            url += "?" + urllib.parse.urlencode(filtered)
    headers = {"X-API-Key": api_key}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    return _send(req)


def _api_upload(
    base_url: str,
    api_key: str,
    method: str,
    path: str,
    file_path: str,
    fields: dict[str, str] | None = None,
) -> dict[str, Any]:
    fp = Path(file_path)
    if not fp.is_file():
        print(f"错误：找不到文件 {file_path}", file=sys.stderr)
        sys.exit(2)
    boundary = f"----HomyBoundary{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for k, v in (fields or {}).items():
        if v is None:
            continue
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8")
        )
    ctype = mimetypes.guess_type(fp.name)[0] or "application/octet-stream"
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{fp.name}\"\r\nContent-Type: {ctype}\r\n\r\n".encode("utf-8")
    )
    parts.append(fp.read_bytes())
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    payload = b"".join(parts)

    url = base_url.rstrip("/") + path
    headers = {
        "X-API-Key": api_key,
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Content-Length": str(len(payload)),
    }
    req = urllib.request.Request(url, data=payload, headers=headers, method=method)
    return _send(req)


def _send(req: urllib.request.Request) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            err_json = json.loads(raw)
            msg = err_json.get("error", {}).get("message") or raw
        except Exception:
            msg = raw
        print(f"HTTP {exc.code}: {msg}", file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as exc:
        print(f"连接失败：{exc.reason}", file=sys.stderr)
        sys.exit(1)


def _print_output(resp: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(resp, ensure_ascii=False, indent=2))
        return
    data = resp.get("data")
    print(json.dumps(data, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="homy", description="Homy Cafe 后端 CLI 控制工具（支持人类与 AI Agent）")
    parser.add_argument("--url", default=_default_url(), help="后端地址，默认 $HOMY_URL 或 http://127.0.0.1:8000")
    parser.add_argument("--api-key", default=_default_api_key(), help="API Key，默认 $HOMY_API_KEY")
    parser.add_argument("--json", action="store_true", help="输出完整 JSON 响应信封")

    sub = parser.add_subparsers(dest="resource", required=True)

    # status / reset-daily / ai-tools
    sub.add_parser("status", help="查看后端运行状态与统计")
    sub.add_parser("reset-daily", help="手动执行每日状态刷新（sold_out -> available，保留 discontinued）")
    sub.add_parser("ai-tools", help="输出 AI Function Calling 工具定义")

    # category
    cat = sub.add_parser("category", help="分类增删改查")
    cat_sub = cat.add_subparsers(dest="action", required=True)
    cat_sub.add_parser("list")
    p = cat_sub.add_parser("add")
    p.add_argument("name")
    p.add_argument("--type", dest="category_type", choices=["normal", "combo"], default="normal")
    p.add_argument("--sort", type=int, default=0)
    p = cat_sub.add_parser("update")
    p.add_argument("id", type=int)
    p.add_argument("--name")
    p.add_argument("--type", dest="category_type", choices=["normal", "combo"])
    p.add_argument("--sort", type=int)
    p = cat_sub.add_parser("delete")
    p.add_argument("id", type=int)

    # product
    prod = sub.add_parser("product", help="菜品与套餐增删改查")
    prod_sub = prod.add_subparsers(dest="action", required=True)
    p = prod_sub.add_parser("list")
    p.add_argument("--q")
    p.add_argument("--category-id", type=int)
    p.add_argument("--status", choices=["available", "sold_out", "discontinued"])
    p.add_argument("--type", dest="item_type", choices=["single", "combo"])
    p = prod_sub.add_parser("get")
    p.add_argument("id", type=int)
    p = prod_sub.add_parser("add")
    p.add_argument("--category-id", type=int, required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--price", type=float, required=True)
    p.add_argument("--type", dest="item_type", choices=["single", "combo"], default="single")
    p.add_argument("--badge", default="")
    p.add_argument("--desc", default="")
    p.add_argument("--status", choices=["available", "sold_out", "discontinued"], default="available")
    p.add_argument("--media-id", type=int)
    p = prod_sub.add_parser("update")
    p.add_argument("id", type=int)
    p.add_argument("--name")
    p.add_argument("--price", type=float)
    p.add_argument("--category-id", type=int)
    p.add_argument("--badge")
    p.add_argument("--desc")
    p.add_argument("--media-id", type=int)
    p = prod_sub.add_parser("status")
    p.add_argument("id", type=int)
    p.add_argument("status", choices=["available", "sold_out", "discontinued"])
    p = prod_sub.add_parser("delete")
    p.add_argument("id", type=int)

    # variant
    var = sub.add_parser("variant", help="同品不同价子规格 / 套餐子类")
    var_sub = var.add_subparsers(dest="action", required=True)
    p = var_sub.add_parser("list")
    p.add_argument("product_id", type=int)
    p = var_sub.add_parser("add")
    p.add_argument("product_id", type=int)
    p.add_argument("--name", required=True)
    p.add_argument("--price", type=float, required=True)
    p.add_argument("--status", choices=["available", "sold_out", "discontinued"], default="available")
    p = var_sub.add_parser("update")
    p.add_argument("product_id", type=int)
    p.add_argument("variant_id", type=int)
    p.add_argument("--name")
    p.add_argument("--price", type=float)
    p = var_sub.add_parser("status")
    p.add_argument("product_id", type=int)
    p.add_argument("variant_id", type=int)
    p.add_argument("status", choices=["available", "sold_out", "discontinued"])
    p = var_sub.add_parser("delete")
    p.add_argument("product_id", type=int)
    p.add_argument("variant_id", type=int)

    # slide
    sl = sub.add_parser("slide", help="顶部滚动页（照片与三种文字分开管理）")
    sl_sub = sl.add_subparsers(dest="action", required=True)
    sl_sub.add_parser("list")
    p = sl_sub.add_parser("add")
    p.add_argument("--slot", choices=["left", "right", "any"], default="left")
    p.add_argument("--tag", default="")
    p.add_argument("--title", required=True)
    p.add_argument("--subtitle", default="")
    p.add_argument("--media-id", type=int)
    p = sl_sub.add_parser("set-media")
    p.add_argument("id", type=int)
    p.add_argument("--media-id", type=int)
    p.add_argument("--clear", action="store_true")
    p = sl_sub.add_parser("set-texts")
    p.add_argument("id", type=int)
    p.add_argument("--tag")
    p.add_argument("--title")
    p.add_argument("--subtitle")
    p = sl_sub.add_parser("delete")
    p.add_argument("id", type=int)

    # media
    md = sub.add_parser("media", help="照片媒体库增删改查")
    md_sub = md.add_subparsers(dest="action", required=True)
    md_sub.add_parser("list")
    p = md_sub.add_parser("upload")
    p.add_argument("file")
    p.add_argument("--title", default="")
    p.add_argument("--usage", choices=["item", "slide", "general"], default="general")
    p = md_sub.add_parser("update")
    p.add_argument("id", type=int)
    p.add_argument("--title")
    p.add_argument("--usage", choices=["item", "slide", "general"])
    p = md_sub.add_parser("replace")
    p.add_argument("id", type=int)
    p.add_argument("file")
    p = md_sub.add_parser("delete")
    p.add_argument("id", type=int)

    # wifi
    wf = sub.add_parser("wifi", help="查看/修改门店 Wi-Fi 名称与密码")
    wf_sub = wf.add_subparsers(dest="action", required=True)
    wf_sub.add_parser("get")
    p = wf_sub.add_parser("set")
    p.add_argument("--ssid")
    p.add_argument("--password")
    p.add_argument("--code", default="homy-main-24")

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    url, key, as_json = args.url, args.api_key, args.json

    if args.resource == "status":
        res = _api_request(url, key, "GET", "/api/v1/system/status")
    elif args.resource == "reset-daily":
        res = _api_request(url, key, "POST", "/api/v1/system/daily-reset")
    elif args.resource == "ai-tools":
        res = _api_request(url, key, "GET", "/api/v1/ai/tools")

    elif args.resource == "category":
        if args.action == "list":
            res = _api_request(url, key, "GET", "/api/v1/categories")
        elif args.action == "add":
            res = _api_request(url, key, "POST", "/api/v1/categories", {"name": args.name, "category_type": args.category_type, "sort_order": args.sort})
        elif args.action == "update":
            body = {k: v for k, v in {"name": args.name, "category_type": args.category_type, "sort_order": args.sort}.items() if v is not None}
            res = _api_request(url, key, "PATCH", f"/api/v1/categories/{args.id}", body)
        else:
            res = _api_request(url, key, "DELETE", f"/api/v1/categories/{args.id}")

    elif args.resource == "product":
        if args.action == "list":
            res = _api_request(url, key, "GET", "/api/v1/products", query={"q": args.q, "category_id": args.category_id, "status": args.status, "item_type": args.item_type})
        elif args.action == "get":
            res = _api_request(url, key, "GET", f"/api/v1/products/{args.id}")
        elif args.action == "add":
            res = _api_request(url, key, "POST", "/api/v1/products", {
                "category_id": args.category_id,
                "name": args.name,
                "price": args.price,
                "item_type": args.item_type,
                "badge": args.badge,
                "description": args.desc,
                "status": args.status,
                "media_id": args.media_id,
            })
        elif args.action == "update":
            body = {k: v for k, v in {
                "name": args.name, "price": args.price, "category_id": args.category_id,
                "badge": args.badge, "description": args.desc, "media_id": args.media_id,
            }.items() if v is not None}
            res = _api_request(url, key, "PATCH", f"/api/v1/products/{args.id}", body)
        elif args.action == "status":
            res = _api_request(url, key, "PATCH", f"/api/v1/products/{args.id}/status", {"status": args.status})
        else:
            res = _api_request(url, key, "DELETE", f"/api/v1/products/{args.id}")

    elif args.resource == "variant":
        if args.action == "list":
            res = _api_request(url, key, "GET", f"/api/v1/products/{args.product_id}/variants")
        elif args.action == "add":
            res = _api_request(url, key, "POST", f"/api/v1/products/{args.product_id}/variants", {"name": args.name, "price": args.price, "status": args.status})
        elif args.action == "update":
            body = {k: v for k, v in {"name": args.name, "price": args.price}.items() if v is not None}
            res = _api_request(url, key, "PATCH", f"/api/v1/products/{args.product_id}/variants/{args.variant_id}", body)
        elif args.action == "status":
            res = _api_request(url, key, "PATCH", f"/api/v1/products/{args.product_id}/variants/{args.variant_id}/status", {"status": args.status})
        else:
            res = _api_request(url, key, "DELETE", f"/api/v1/products/{args.product_id}/variants/{args.variant_id}")

    elif args.resource == "slide":
        if args.action == "list":
            res = _api_request(url, key, "GET", "/api/v1/slides")
        elif args.action == "add":
            res = _api_request(url, key, "POST", "/api/v1/slides", {
                "slot": args.slot, "tag_text": args.tag, "title_text": args.title,
                "subtitle_text": args.subtitle, "media_id": args.media_id,
            })
        elif args.action == "set-media":
            res = _api_request(url, key, "PUT", f"/api/v1/slides/{args.id}/media", {"media_id": None if args.clear else args.media_id})
        elif args.action == "set-texts":
            body = {}
            if args.tag is not None:
                body["tag_text"] = args.tag
            if args.title is not None:
                body["title_text"] = args.title
            if args.subtitle is not None:
                body["subtitle_text"] = args.subtitle
            res = _api_request(url, key, "PATCH", f"/api/v1/slides/{args.id}/texts", body)
        else:
            res = _api_request(url, key, "DELETE", f"/api/v1/slides/{args.id}")

    elif args.resource == "media":
        if args.action == "list":
            res = _api_request(url, key, "GET", "/api/v1/media")
        elif args.action == "upload":
            res = _api_upload(url, key, "POST", "/api/v1/media", args.file, {"title": args.title, "usage_type": args.usage})
        elif args.action == "update":
            body = {k: v for k, v in {"title": args.title, "usage_type": args.usage}.items() if v is not None}
            res = _api_request(url, key, "PATCH", f"/api/v1/media/{args.id}", body)
        elif args.action == "replace":
            res = _api_upload(url, key, "PUT", f"/api/v1/media/{args.id}/file", args.file)
        else:
            res = _api_request(url, key, "DELETE", f"/api/v1/media/{args.id}")

    elif args.resource == "wifi":
        if args.action == "get":
            res = _api_request(url, key, "GET", "/api/v1/screens/homy-main-24")
            if not as_json:
                d = res["data"]
                print(f"Wi-Fi: {d['wifi_ssid']}  密码: {d['wifi_password']}")
                return
        else:
            body = {}
            if args.ssid is not None:
                body["wifi_ssid"] = args.ssid
            if args.password is not None:
                body["wifi_password"] = args.password
            res = _api_request(url, key, "PATCH", f"/api/v1/screens/{args.code}", body)
    else:
        parser.print_help()
        return

    _print_output(res, as_json)


if __name__ == "__main__":
    main()
