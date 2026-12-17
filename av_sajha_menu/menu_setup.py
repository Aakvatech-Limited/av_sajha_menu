from pathlib import Path

import frappe

MENU_SETUP_PATH = "menu-setup"
MENU_SETUP_TITLE = "Menu Setup"


def menu_setup_asset(filename):
    return Path(
        frappe.get_app_path("av_sajha_menu", "public", MENU_SETUP_PATH, filename)
    ).read_text(encoding="utf-8")


def ensure_menu_setup_web_page():
    """Create the Menu Setup Web Page once; later Desk edits are preserved."""
    if frappe.db.exists("Web Page", {"route": MENU_SETUP_PATH}):
        return
    frappe.get_doc(
        {
            "doctype": "Web Page",
            "route": MENU_SETUP_PATH,
            "title": MENU_SETUP_TITLE,
            "meta_title": MENU_SETUP_TITLE,
            "content_type": "HTML",
            "main_section_html": menu_setup_asset("menu-setup.html"),
            "insert_style": 1,
            "css": menu_setup_asset("menu-setup.css"),
            "javascript": menu_setup_asset("menu-setup.js"),
            "full_width": 1,
            "show_title": 0,
            "show_sidebar": 0,
            "text_align": "Left",
            "published": 1,
        }
    ).insert(ignore_permissions=True)
