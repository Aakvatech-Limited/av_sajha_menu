from pathlib import Path

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

PAGES = {
    "restaurant-setup": "Restaurant Setup",
    "restaurant-stock": "Restaurant Stock",
}

OUTLET_FIELD = {
    "fieldname": "av_outlet",
    "label": "Restaurant",
    "fieldtype": "Link",
    "options": "Restaurant names",
    "insert_after": "company",
    "read_only": 1,
    "no_copy": 1,
}

CUSTOM_FIELDS = {
    "Restaurant names": [
        {
            "fieldname": "av_setup_section",
            "label": "Quick Setup",
            "fieldtype": "Section Break",
            "insert_after": "estimate_port",
        },
        {
            "fieldname": "av_store_warehouse",
            "label": "Store Room",
            "fieldtype": "Link",
            "options": "Warehouse",
            "insert_after": "av_setup_section",
            "description": "Purchases, losses and counts from the stock page use this warehouse",
        },
        {
            "fieldname": "av_pos_profile",
            "label": "Default POS Profile",
            "fieldtype": "Link",
            "options": "POS Profile",
            "insert_after": "av_store_warehouse",
        },
        {
            "fieldname": "av_table_prefix",
            "label": "Table Prefix",
            "fieldtype": "Data",
            "insert_after": "av_pos_profile",
        },
        {
            "fieldname": "av_setup_column",
            "fieldtype": "Column Break",
            "insert_after": "av_table_prefix",
        },
        {
            "fieldname": "av_stock_approval_limit",
            "label": "Stock Approval Limit",
            "fieldtype": "Currency",
            "insert_after": "av_setup_column",
            "description": (
                "Stock entries above this value stay in draft until a manager "
                "submits them. 0 means no limit"
            ),
        },
        {
            "fieldname": "av_default_image",
            "label": "Default Menu Image",
            "fieldtype": "Attach Image",
            "insert_after": "av_stock_approval_limit",
        },
    ],
    "Purchase Invoice": [OUTLET_FIELD],
    "Stock Entry": [
        OUTLET_FIELD,
        {
            "fieldname": "av_stock_reason",
            "label": "Stock Reason",
            "fieldtype": "Data",
            "insert_after": "av_outlet",
            "read_only": 1,
            "no_copy": 1,
        },
    ],
    "Stock Reconciliation": [OUTLET_FIELD],
}


def page_asset(route, extension):
    return Path(
        frappe.get_app_path("av_sajha_menu", "public", route, f"{route}.{extension}")
    ).read_text(encoding="utf-8")


def ensure_restaurant_pages():
    """Create the custom fields and Web Pages once; later Desk edits are preserved."""
    create_custom_fields(CUSTOM_FIELDS, update=False)
    for route, title in PAGES.items():
        if frappe.db.exists("Web Page", {"route": route}):
            continue
        frappe.get_doc(
            {
                "doctype": "Web Page",
                "route": route,
                "title": title,
                "meta_title": title,
                "content_type": "HTML",
                "main_section_html": page_asset(route, "html"),
                "insert_style": 1,
                "css": page_asset(route, "css"),
                "javascript": page_asset(route, "js"),
                "full_width": 1,
                "show_title": 0,
                "show_sidebar": 0,
                "text_align": "Left",
                "published": 1,
            }
        ).insert(ignore_permissions=True)
