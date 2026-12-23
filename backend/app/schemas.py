from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

CategoryType = Literal["normal", "combo"]
ItemType = Literal["single", "combo"]
ItemStatus = Literal["available", "sold_out", "discontinued"]
SlideSlot = Literal["left", "center", "right", "any"]
MediaUsage = Literal["item", "slide", "general"]
ApiKeyRole = Literal["owner", "cli", "ai_agent"]


def ok_response(data, meta: dict | None = None) -> dict:
    body = {"ok": True, "data": data}
    if meta is not None:
        body["meta"] = meta
    return body


# ---------- Auth ----------
class LoginRequest(BaseModel):
    password: str = Field(min_length=1)


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    role: ApiKeyRole = "ai_agent"


# ---------- Categories ----------
class CategoryCreate(BaseModel):
    screen_id: int | None = None
    name: str = Field(min_length=1, max_length=64)
    emoji: str = Field(default="", max_length=16)
    category_type: CategoryType = "normal"
    featured_count: int = Field(default=0, ge=0, le=6)
    featured_product_ids: list[int] = Field(default_factory=list)
    sort_order: int = 0
    is_active: bool = True


class CategoryUpdate(BaseModel):
    screen_id: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=64)
    emoji: str | None = Field(default=None, max_length=16)
    category_type: CategoryType | None = None
    featured_count: int | None = Field(default=None, ge=0, le=6)
    featured_product_ids: list[int] | None = None
    sort_order: int | None = None
    is_active: bool | None = None


# ---------- Variants & Products & Combos ----------
class VariantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    price: float | None = None
    price_cents: int | None = None
    media_id: int | None = None
    status: ItemStatus = "available"
    auto_reset_daily: bool = True
    sort_order: int = 0


class VariantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    price: float | None = None
    price_cents: int | None = None
    media_id: int | None = None
    status: ItemStatus | None = None
    auto_reset_daily: bool | None = None
    sort_order: int | None = None


class ComboItemInput(BaseModel):
    component_product_id: int
    component_variant_id: int | None = None
    quantity: int = Field(default=1, ge=1, le=99)


class ProductCreate(BaseModel):
    category_id: int
    media_id: int | None = None
    name: str = Field(min_length=1, max_length=80)
    item_type: ItemType = "single"
    price: float | None = None
    price_cents: int | None = None
    badge: str = ""
    description: str = ""
    status: ItemStatus = "available"
    auto_reset_daily: bool = True
    sort_order: int = 0
    variants: list[VariantCreate] = Field(default_factory=list)
    combo_items: list[ComboItemInput] = Field(default_factory=list)


class ProductUpdate(BaseModel):
    category_id: int | None = None
    media_id: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=80)
    item_type: ItemType | None = None
    price: float | None = None
    price_cents: int | None = None
    badge: str | None = None
    description: str | None = None
    status: ItemStatus | None = None
    auto_reset_daily: bool | None = None
    sort_order: int | None = None


class StatusPatch(BaseModel):
    status: ItemStatus


class ComboItemsReplace(BaseModel):
    items: list[ComboItemInput]


# ---------- Media ----------
class MediaUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    usage_type: MediaUsage | None = None


# ---------- Slides ----------
class SlideCreate(BaseModel):
    screen_id: int | None = None
    slot: SlideSlot = "left"
    media_id: int | None = None
    linked_product_id: int | None = None
    tag_text: str = ""
    title_text: str = ""
    subtitle_text: str = ""
    sort_order: int = 0
    is_active: bool = True
    start_at: str | None = None
    end_at: str | None = None


class SlideUpdate(BaseModel):
    screen_id: int | None = None
    slot: SlideSlot | None = None
    media_id: int | None = None
    linked_product_id: int | None = None
    tag_text: str | None = None
    title_text: str | None = None
    subtitle_text: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None
    start_at: str | None = None
    end_at: str | None = None


class SlideMediaPatch(BaseModel):
    media_id: int | None = None


class SlideTextsPatch(BaseModel):
    tag_text: str | None = None
    title_text: str | None = None
    subtitle_text: str | None = None


# ---------- Screen & Wi-Fi ----------
class ScreenUpdate(BaseModel):
    name: str | None = None
    brand_title: str | None = None
    theme: Literal["espresso-dark", "oat-light"] | None = None
    menu_columns: int | None = Field(default=None, ge=1, le=8)
    show_item_photos: bool | None = None
    carousel_interval_sec: int | None = Field(default=None, ge=2, le=120)
    wifi_ssid: str | None = Field(default=None, min_length=0, max_length=64)
    wifi_password: str | None = Field(default=None, min_length=0, max_length=64)
    daily_reset_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
