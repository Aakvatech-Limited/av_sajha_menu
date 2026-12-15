from collections import defaultdict
from pathlib import Path
from urllib.parse import quote, unquote

import frappe
from frappe import _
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

    def walk(parent, depth, titles):
        for node in visible_children(parent, depth):
            if depth == len(LEVELS) - 1:
                if node.item:
                    yield titles, {
                        "title": node.node_title,
                        "image": public_image(node.image),
                    }
            else:
                yield from walk(node.name, depth + 1, (*titles, node.node_title))

    sections = []
    for root in children[""]:
        if root.level != "Company":
            continue
        for category in visible_children(root.name, 1):
            groups = {}
            for titles, item in walk(category.name, 2, ()):
                groups.setdefault(titles, []).append(item)
            if groups:
                sections.append(
                    {
                        "title": category.node_title,
                        "groups": [
                            {"title": " / ".join(titles), "items": items}
                            for titles, items in groups.items()
                        ],
                    }
                )
    return sections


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
        ],
        order_by="sort_order asc, node_title asc, name asc",
    )
    return {
        "title": frappe.conf.get("av_sajha_menu_public_title") or company,
        "sections": build_sections(nodes),
    }
