from collections import defaultdict
from pathlib import Path
from urllib.parse import quote, unquote

import frappe
from frappe import _
from frappe.utils import cint, today
from frappe.website.page_renderers.base_renderer import BaseRenderer
from werkzeug.wrappers import Response

from av_sajha_menu.av_sajha_menu.doctype.menu_hierarchy_node.menu_hierarchy_node import (
    LEVELS,
    NODE,
)

MENU_PATH = "restaurant-menu"
WORKER_PATH = "restaurant-menu-worker"
IMAGE_EXTENSIONS = {".avif", ".gif", ".jpeg", ".jpg", ".png", ".webp"}


class RestaurantMenuPage(BaseRenderer):
    def can_render(self):
        return self.path in {MENU_PATH, WORKER_PATH}

    def render(self):
        worker = self.path == WORKER_PATH
        filename = "worker.js" if worker else "index.html"
        path = frappe.get_app_path("av_sajha_menu", "public", MENU_PATH, filename)
        response = Response(
            Path(path).read_bytes(),
            content_type=(
                "application/javascript; charset=utf-8"
                if worker
                else "text/html; charset=utf-8"
            ),
        )
        response.headers["Cache-Control"] = "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
        if worker:
            response.headers["Service-Worker-Allowed"] = f"/{MENU_PATH}"
        return response


def public_image(value):
    if not isinstance(value, str) or not value.startswith("/files/"):
        return None
    path = unquote(value.split("?", 1)[0].split("#", 1)[0])
    if "\\" in path or any(part in {"", ".", ".."} for part in path[1:].split("/")):
        return None
    if (
        any(ord(char) < 32 for char in path)
        or Path(path).suffix.lower() not in IMAGE_EXTENSIONS
    ):
        return None
    return quote(path, safe="/")


def build_sections(nodes):
    children = defaultdict(list)
    for node in nodes:
        children[node.parent_menu_hierarchy_node or ""].append(node)

    def visible_children(parent, level):
        return (
            node
            for node in children[parent]
            if node.level == LEVELS[level] and node.show_on_menu
        )

    def walk(parent, depth, titles, category_image=None):
        for node in visible_children(parent, depth):
            if node.level == "Item":
                if node.item:
                    yield {
                        "title": node.node_title,
                        "description": node.menu_description or "",
                        "breadcrumb": " / ".join(titles),
                        "image": public_image(node.image),
                        "fallback_image": category_image,
                        "item_code": node.item,
                        "price_uom": node.menu_price_uom,
                    }
            else:
                if node.level == "Item Category":
                    yield from walk(
                        node.name,
                        depth + 1,
                        (*titles, node.node_title),
                        public_image(node.image),
                    )
                else:
                    yield from walk(node.name, depth + 1, (*titles, node.node_title))

    sections = []
    for root in children[""]:
        if root.level != "Company":
            continue
        for category in visible_children(root.name, 1):
            items = list(walk(category.name, 2, ()))
            if items:
                sections.append({"title": category.node_title, "items": items})
    return sections


def add_prices(sections, price_list):
    items = [item for section in sections for item in section["items"]]
    codes = sorted({item["item_code"] for item in items})
    candidates = defaultdict(dict)
    if codes:
        date = today()
        for price in frappe.get_all(
            "Item Price",
            filters={
                "price_list": price_list,
                "item_code": ["in", codes],
                "selling": 1,
            },
            fields=[
                "item_code",
                "uom",
                "currency",
                "price_list_rate",
                "customer",
                "supplier",
                "batch_no",
                "packing_unit",
                "valid_from",
                "valid_upto",
            ],
            order_by="valid_from desc, modified desc, name asc",
        ):
            if (
                price.customer
                or price.supplier
                or price.batch_no
                or cint(price.packing_unit) > 1
            ):
                continue
            if (price.valid_from and str(price.valid_from) > date) or (
                price.valid_upto and str(price.valid_upto) < date
            ):
                continue
            candidates[price.item_code].setdefault(price.uom or "", price)
    for item in items:
        prices = candidates.get(item.pop("item_code"), {})
        uom = item.pop("price_uom")
        price = prices.get(uom) if uom else prices.get("")
        if not uom and not price and len(prices) == 1:
            price = next(iter(prices.values()))
        if price:
            item["price"] = float(price.price_list_rate)
            item["currency"] = price.currency


@frappe.whitelist(allow_guest=True, methods=["GET"])
def get_menu():
    # Site configuration selects the public catalog. The request cannot
    # select a different company or expose a draft from another hierarchy.
    company = frappe.conf.get("av_sajha_menu_public_company")
    if not company:
        frappe.throw(
            _("The restaurant menu is not published."), frappe.DoesNotExistError
        )
    nodes = frappe.get_all(
        NODE,
        filters={"company": company},
        fields=[
            "name",
            "parent_menu_hierarchy_node",
            "node_title",
            "level",
            "image",
            "show_on_menu",
            "item",
            "menu_description",
            "menu_price_uom",
        ],
        order_by="sort_order asc, node_title asc, name asc",
    )
    sections = build_sections(nodes)
    price_list = (
        frappe.conf.get("av_sajha_menu_public_price_list") or "Standard Selling"
    )
    add_prices(sections, price_list)
    return {
        "title": frappe.conf.get("av_sajha_menu_public_title") or company,
        "sections": sections,
    }
