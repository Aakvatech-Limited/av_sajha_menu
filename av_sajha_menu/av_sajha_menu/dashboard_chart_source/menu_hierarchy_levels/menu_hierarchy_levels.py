import frappe
from frappe import _
from frappe.utils import cint

from av_sajha_menu.av_sajha_menu.doctype.menu_hierarchy_node.menu_hierarchy_node import (
    LEVELS,
    NODE,
    check_company,
)


@frappe.whitelist()
def get(filters=None, **kwargs):
    frappe.has_permission(NODE, "read", throw=True)
    company = (frappe.parse_json(filters) or {}).get("company")
    conditions = {"level": ["!=", "Company"]}
    if company:
        check_company(company)
        conditions["company"] = company
    # Frappe v15's standard chart cache is keyed by chart name across users.
    # Compute live so a cached result never crosses company permission boundaries.
    rows = frappe.get_list(
        NODE,
        fields=["level", "count(name) as total"],
        filters=conditions,
        group_by="level",
        order_by=None,
        limit_page_length=0,
    )
    totals = {row.level: cint(row.total) for row in rows}
    return {
        "labels": [_(level) for level in LEVELS[1:]],
        "datasets": [
            {
                "name": _("Nodes"),
                "values": [totals.get(level, 0) for level in LEVELS[1:]],
            }
        ],
    }
