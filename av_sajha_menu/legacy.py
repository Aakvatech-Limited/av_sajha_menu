from hashlib import sha256
from json import dumps

import frappe
from frappe import _
from frappe.utils import cint

from av_sajha_menu.av_sajha_menu.doctype.menu_hierarchy_node.menu_hierarchy_node import (
    DISPLAY_FIELDS,
    NODE,
    check_company,
    lock_tree,
    sibling_key,
)
from av_sajha_menu.hierarchy import create_root

EDGES = (
    ("Category", "sub_category", "sub_category", "Sub Category"),
    ("Sub Category", "ssc", "ssc_name", "Super Sub Category"),
    ("Super Sub Category", "item_category", "item_category", "Item Category"),
    ("Item Category", "items", "item_code", "Item"),
)
TITLE_FIELDS = (
    "category_name",
    "sub_category_name",
    "ssc_name",
    "item_category_name",
    "item_name",
)


def verify_legacy_schema():
    if "sajha_menu" not in frappe.get_installed_apps():
        frappe.throw(_("Install Sajha Menu before previewing its hierarchy."))
    company = frappe.get_meta("Category").get_field("company")
    if not company or company.fieldtype != "Link" or company.options != "Company":
        frappe.throw(_("Legacy Category must have a Company link."))
    return legacy_edges()


def legacy_edges():
    resolved = []
    for doctype, table_field, link_field, target in EDGES:
        table = frappe.get_meta(doctype).get_field(table_field)
        child = (
            frappe.get_meta(table.options)
            if table and table.fieldtype == "Table"
            else None
        )
        aliases = {
            ("Sub Category", "ssc_name"): "ssc",
            ("Item Category", "item_code"): "items",
        }
        fields = [
            field
            for name in (link_field, aliases.get((doctype, link_field)))
            if child
            and name
            and (field := child.get_field(name))
            and field.fieldtype == "Link"
            and field.options == target
        ]
        if len(fields) != 1:
            frappe.throw(
                _("Expected one legacy Link in {0}.{1} to {2}.").format(
                    doctype, table_field, target
                )
            )
        resolved.append(
            (doctype, table_field, fields[0].fieldname, target, table.options)
        )
    return resolved


def path_key(parent, row):
    return sha256(frappe.as_json([parent or "", row]).encode()).hexdigest()


def display(row, master):
    result = {}
    for local_field, source_field, default in (
        ("image", "image", None),
        ("show_on_menu", "todisplay", 1),
        ("show_on_mobile", "mobile_display", 1),
    ):
        value = row.get(source_field) if row else None
        if value is None:
            value = master.get(source_field)
        result[local_field] = (
            default
            if value is None
            else (value if local_field == "image" else cint(value))
        )
    return result


def collect(
    company, *, sources=None, excluded=(), audit_orphans=True, edges=None, lock=False
):
    entries, issues, seen, sibling_keys = [], [], set(), set()
    edges = edges or legacy_edges()

    def visit(doctype, name, parent_key, row, order, depth, description):
        if not name or not frappe.db.get_value(doctype, name, "name", for_update=lock):
            issues.append(_("Missing {0} at {1}.").format(doctype, description))
            return
        master = frappe.get_doc(doctype, name, for_update=lock)
        master.check_permission("read")
        if master.get("company") and master.company != company:
            issues.append(_("Company mismatch at {0}.").format(description))
            return
        seen.add((doctype, name))
        title = (
            (row.get("item_name") if row and doctype == "Item" else None)
            or master.get(TITLE_FIELDS[depth])
            or master.get_title()
            or name
        ).strip()
        identity = sibling_key(company, parent_key, title)
        if identity in sibling_keys:
            issues.append(
                _("Duplicate sibling display name at {0}.").format(description)
            )
            return
        sibling_keys.add(identity)
        key = path_key(parent_key, row.name if row else name)
        if sources is not None:
            sources[key] = (master, row)
        entries.append(
            {
                "legacy_doctype": doctype,
                "legacy_path": key,
                "legacy_row": row.name if row else None,
                "parent_key": parent_key,
                "legacy_master": name,
                "legacy_category_type": master.get("type")
                if doctype == "Category"
                else None,
                "node_title": title,
                "item": name if doctype == "Item" else None,
                "sort_order": order,
                **display(row, master),
            }
        )
        if depth < len(edges):
            _source, table_field, link_field, target, _child = edges[depth]
            for child_order, child in enumerate(master.get(table_field) or [], 1):
                visit(
                    target,
                    child.get(link_field),
                    key,
                    child,
                    child_order,
                    depth + 1,
                    f"{description} / {child.get(link_field) or child.name}",
                )

    order_by = "idx asc, name asc"
    list_categories = frappe.db.get_values if lock else frappe.get_list
    options = {"for_update": True} if lock else {"limit_page_length": 0}
    categories = list_categories(
        "Category",
        filters={"company": company},
        pluck="name",
        order_by=order_by,
        **options,
    )
    for order, name in enumerate(
        (name for name in categories if name not in excluded), 1
    ):
        visit("Category", name, None, None, order, 0, name)

    unscoped = []
    for doctype, *_edge in EDGES[1:] if audit_orphans else ():
        if not frappe.get_meta(doctype).has_field("company"):
            unscoped.append(doctype)
            continue
        names = frappe.get_list(
            doctype, filters={"company": company}, pluck="name", limit_page_length=0
        )
        issues.extend(
            _("Unreferenced {0}: {1}.").format(doctype, name)
            for name in names
            if (doctype, name) not in seen
        )
    return entries, issues, unscoped


@frappe.whitelist(methods=["POST"])
def import_hierarchy(company, apply=0, preview_token=None):
    # A full reconciliation requires an operator who can inspect all legacy rows in the company.
    frappe.only_for("System Manager")
    check_company(company)
    frappe.has_permission(NODE, "read", throw=True)
    if cint(apply):
        frappe.has_permission(NODE, "create", throw=True)
        lock_tree()
    edges = verify_legacy_schema()
    root_state = frappe.db.get_value(
        NODE,
        {"company": company, "level": "Company"},
        "legacy_sync_state",
        for_update=bool(cint(apply)),
    )
    state = frappe.parse_json(root_state) if root_state else {}
    if cint(apply) and state.get("snapshot"):
        frappe.throw(
            _(
                "This company has started publishing. Use Legacy Sync to reconcile changes."
            )
        )
    entries, issues, unscoped = collect(
        company, excluded=state.get("retired", []), edges=edges, lock=bool(cint(apply))
    )
    rows = frappe.get_list(
        NODE,
        filters={"company": company},
        limit_page_length=0,
        fields=[
            "name",
            "level",
            "parent_menu_hierarchy_node",
            "sibling_key",
            "legacy_path",
            "legacy_doctype",
            "legacy_master",
            "node_title",
            "item",
            "sort_order",
            *DISPLAY_FIELDS,
        ],
    )
    roots = [row.name for row in rows if row.level == "Company"]
    root = roots[0] if roots else None
    by_key, by_sibling = {}, {row.sibling_key: row for row in rows}
    for row in rows:
        if row.legacy_path:
            if row.legacy_path in by_key:
                issues.append(
                    _("Duplicate imported path for node {0}.").format(row.name)
                )
            by_key[row.legacy_path] = row
    proposed_keys = {entry["legacy_path"] for entry in entries}
    issues.extend(
        _("Legacy path no longer exists for node {0}.").format(row.name)
        for key, row in by_key.items()
        if key not in proposed_keys
    )

    pending = []
    for entry in entries:
        key = entry["legacy_path"]
        parent_key = entry["parent_key"]
        parent_row = by_key.get(parent_key)
        parent_name = (
            parent_row.name if parent_row else (root if not parent_key else None)
        )
        existing = by_key.get(key)
        if existing:
            changed = [
                field
                for field in (
                    "legacy_doctype",
                    "legacy_master",
                    "node_title",
                    "item",
                    "sort_order",
                    *DISPLAY_FIELDS,
                )
                if (existing.get(field) or "") != (entry.get(field) or "")
            ]
            if parent_name != existing.parent_menu_hierarchy_node:
                changed.append("parent")
            if changed:
                issues.append(
                    _("Review drift on node {0} ({1}).").format(
                        existing.name, ", ".join(changed)
                    )
                )
        elif (
            parent_name
            and sibling_key(company, parent_name, entry["node_title"]) in by_sibling
        ):
            issues.append(
                _("Existing local sibling matches {0}.").format(entry["node_title"])
            )
        else:
            pending.append(entry)
    token = sha256(dumps([company, entries], sort_keys=True).encode()).hexdigest()
    result = {
        "preview_token": token,
        "matched": len(entries) - len(pending),
        "pending": len(pending),
        "issues": issues,
        "unscoped_masters": unscoped,
        "created": 0,
    }
    if not cint(apply) or issues or not pending:
        return result
    if token != preview_token:
        frappe.throw(
            _("The legacy hierarchy changed. Preview it again before importing.")
        )

    root = root or create_root(company)
    names = {key: row.name for key, row in by_key.items()}
    for entry in pending:
        data = dict(entry)
        parent_key = data.pop("parent_key")
        node = frappe.get_doc(
            {
                **data,
                "doctype": NODE,
                "company": company,
                "parent_menu_hierarchy_node": names[parent_key] if parent_key else root,
            }
        )
        node.flags.legacy_import = True
        node.insert()
        names[node.legacy_path] = node.name
    result["created"] = len(pending)
    return result
