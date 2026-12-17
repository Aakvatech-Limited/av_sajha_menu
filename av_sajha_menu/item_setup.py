from pathlib import Path

import frappe

ITEM_SETUP_PATH = "item-setup"
ITEM_SETUP_TITLE = "Menu Item Setup"


def item_setup_asset(filename):
    return Path(
        frappe.get_app_path("av_sajha_menu", "public", ITEM_SETUP_PATH, filename)
    ).read_text(encoding="utf-8")


def ensure_item_setup_web_page():
    """Create the Menu Item Setup Web Page once; later Desk edits are preserved."""
    if frappe.db.exists("Web Page", {"route": ITEM_SETUP_PATH}):
        return
    frappe.get_doc(
        {
            "doctype": "Web Page",
            "route": ITEM_SETUP_PATH,
            "title": ITEM_SETUP_TITLE,
            "meta_title": ITEM_SETUP_TITLE,
            "content_type": "HTML",
            "main_section_html": item_setup_asset("item-setup.html"),
            "insert_style": 1,
            "css": item_setup_asset("item-setup.css"),
            "javascript": item_setup_asset("item-setup.js"),
            "full_width": 1,
            "show_title": 0,
            "show_sidebar": 0,
            "text_align": "Left",
            "published": 1,
        }
    ).insert(ignore_permissions=True)
