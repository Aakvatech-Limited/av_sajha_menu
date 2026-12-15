from collections import defaultdict
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from re import IGNORECASE, sub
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


PAGE_TITLE = "Restaurant Menu"
CAFE_RASTA_SITE = "erp.caferasta.tz"
CAFE_RASTA_COMPANY = "CAFE RASTA LIMITED"
REVISION_META = '<meta name="av-menu-revision" content="default">'
STYLE_LINK = (
    '<link rel="stylesheet" href="/assets/av_sajha_menu/restaurant-menu/menu.css">'
)
LAYOUT_IDS = {
    "restaurant-title",
    "status",
    "sync-menu",
    "hero-photo",
    "menu-nav",
    "menu-options",
    "show-breadcrumbs",
    "menu-list",
}


class MenuLayout(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.ids = []
        self.menu_attributes = {}
        self.menu_tag = None
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        element_id = attributes.get("id")
        if element_id in LAYOUT_IDS:
            self.ids.append(element_id)
        if element_id == "menu-list":
            self.menu_attributes = attributes
            self.menu_tag = (tag, *self.getpos())

    def is_complete(self):
        return len(self.ids) == len(LAYOUT_IDS) and set(self.ids) == LAYOUT_IDS


def template_asset(filename):
    return Path(
        frappe.get_app_path("av_sajha_menu", "public", MENU_PATH, filename)
    ).read_text(encoding="utf-8")


def default_cafe_rasta_company(markup):
    if frappe.local.site != CAFE_RASTA_SITE:
        return markup
    layout = MenuLayout(markup)
    if not layout.is_complete() or "data-menu-company" in layout.menu_attributes:
        return markup
    if not frappe.db.exists("Company", CAFE_RASTA_COMPANY):
        return markup
    tag, line, column = layout.menu_tag
    lines = markup.splitlines(keepends=True)
    position = sum(map(len, lines[: line - 1])) + column + len(tag) + 1
    return (
        markup[:position]
        + f' data-menu-company="{CAFE_RASTA_COMPANY}"'
        + markup[position:]
    )


def ensure_menu_web_page():
    existing = frappe.db.exists("Web Page", {"route": MENU_PATH})
    if existing:
        if frappe.local.site == CAFE_RASTA_SITE:
            page = frappe.get_doc("Web Page", existing)
            markup = page.main_section_html or ""
            configured = default_cafe_rasta_company(markup)
            if page.content_type == "HTML" and configured != markup:
                page.main_section_html = configured
                page.save(ignore_permissions=True)
        return
    html = template_asset("index.html").split("<body>", 1)[1].rsplit("</body>", 1)[0]
    html = default_cafe_rasta_company(html)
    frappe.get_doc(
        {
            "doctype": "Web Page",
            "route": MENU_PATH,
            "title": PAGE_TITLE,
            "content_type": "HTML",
            "main_section_html": html.strip(),
            "insert_style": 1,
            "css": template_asset("menu.css"),
            "published": 1,
        }
    ).insert(ignore_permissions=True)


def validate_menu_web_page(doc, method=None):
    if doc.route != MENU_PATH or not doc.published:
        return
    if (
        doc.content_type != "HTML"
        or not MenuLayout(doc.main_section_html or "").is_complete()
    ):
        frappe.throw(
            _(
                "The restaurant menu requires HTML content and must keep each menu control ID exactly once."
            )
        )


def get_published_menu_page():
    return frappe.db.get_value(
        "Web Page",
        {"route": MENU_PATH, "published": 1, "content_type": "HTML"},
        ["title", "main_section_html", "insert_style", "css"],
        as_dict=True,
    )


def render_menu_document(page):
    body = page.main_section_html or ""
    if not MenuLayout(body).is_complete():
        return None, None
    css = (page.css or "") if page.insert_style else ""
    header, body_and_footer = template_asset("index.html").split("<body>", 1)
    _, footer = body_and_footer.rsplit("</body>", 1)
    if css.strip():
        # Keep any literal closing tag inside the administrator's CSS text.
        safe_css = sub(r"</style", lambda _: r"<\/style", css, flags=IGNORECASE)
        header = header.replace(STYLE_LINK, f"<style>{safe_css}</style>")
    revision = sha256(f"{header}<body>{body}</body>{footer}".encode()).hexdigest()
    header = header.replace(REVISION_META, REVISION_META.replace("default", revision))
    return f"{header}<body>{body}</body>{footer}", revision


class RestaurantMenuPage(BaseRenderer):
    def can_render(self):
        return self.path in {MENU_PATH, WORKER_PATH}

    def render(self):
        if self.path == WORKER_PATH:
            return Response(
                template_asset("worker.js"),
                content_type="application/javascript; charset=utf-8",
                headers={
                    "Cache-Control": "no-cache",
                    "X-Content-Type-Options": "nosniff",
                    "Service-Worker-Allowed": f"/{MENU_PATH}",
                },
            )
        page = get_published_menu_page()
        html, revision = render_menu_document(page) if page else (None, None)
        if not html:
            return Response("The restaurant menu is not published.", status=404)
        return Response(
            html,
            content_type="text/html; charset=utf-8",
            headers={
                "Cache-Control": "no-cache",
                "X-Content-Type-Options": "nosniff",
                "X-AV-Menu-Revision": revision,
            },
        )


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
    # Read the saved Web Page. Guest requests cannot select a catalog or price list.
    page = get_published_menu_page()
    layout = MenuLayout(page.main_section_html or "") if page else None
    company = (
        (layout.menu_attributes.get("data-menu-company") or "").strip()
        if layout and layout.is_complete()
        else ""
    )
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
        layout.menu_attributes.get("data-menu-price-list") or ""
    ).strip() or "Standard Selling"
    add_prices(sections, price_list)
    return {
        "title": page.title if page.title != PAGE_TITLE else company,
        "sections": sections,
    }
