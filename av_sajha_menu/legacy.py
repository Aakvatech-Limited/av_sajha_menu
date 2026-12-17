from collections import defaultdict
from hashlib import sha256
from json import dumps
from uuid import uuid4

import frappe
from frappe import _
from frappe.utils import cint

from av_sajha_menu.av_sajha_menu.doctype.menu_hierarchy_node.menu_hierarchy_node import (
    DISPLAY_FIELDS,
    LEVELS,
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
    company,
    *,
    sources=None,
    excluded=(),
    audit_orphans=True,
    edges=None,
    lock=False,
    orphan_warnings=None,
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
        report = issues if orphan_warnings is None else orphan_warnings
        report.extend(
            _("Unreferenced {0}: {1}.").format(doctype, name)
            for name in names
            if (doctype, name) not in seen
        )
    return entries, issues, unscoped


PARENT = "parent_menu_hierarchy_node"
IMPORT_FIELDS = (
    "legacy_doctype",
    "legacy_master",
    "legacy_path",
    "legacy_row",
    "legacy_category_type",
    "node_title",
    "item",
    "sort_order",
    *DISPLAY_FIELDS,
)


def fingerprint(value):
    return sha256(dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def match_imported_paths(rows, entries):
    """Keep the local node ID when a legacy placement moves."""
    remaining = {row.name: row for row in rows if row.legacy_path}
    matches = {}
    by_path = {row.legacy_path: row for row in remaining.values()}
    for entry in entries:
        key = entry["legacy_path"]
        row = by_path.get(key)
        if row and row.name in remaining:
            matches[key] = remaining.pop(row.name)

    for field in ("legacy_row", "legacy_master"):
        local, legacy = defaultdict(list), defaultdict(list)
        for row in remaining.values():
            if row.get(field):
                local[(row.legacy_doctype, row.get(field))].append(row)
        for entry in entries:
            if entry[field] and entry["legacy_path"] not in matches:
                legacy[(entry["legacy_doctype"], entry[field])].append(entry)
        for identity, old in local.items():
            new = legacy.get(identity, [])
            if len(old) == len(new) == 1:
                matches[new[0]["legacy_path"]] = remaining.pop(old[0].name)
    return matches, list(remaining.values())


def plan_import(company, root, rows, entries):
    matches, removals = match_imported_paths(rows, entries)
    removal_names = {row.name for row in removals}
    local_siblings = {
        (row.get(PARENT), sibling_key(company, row.get(PARENT), row.node_title)): row
        for row in rows
        if not row.legacy_path and row.level != "Company"
    }
    issues = []
    for row in local_siblings.values():
        if row.get(PARENT) in removal_names:
            issues.append(
                _("Move or remove local-only node {0} before importing.").format(
                    row.node_title
                )
            )
    paths = [row.legacy_path for row in rows if row.legacy_path]
    if len(paths) != len(set(paths)):
        issues.append(_("Multiple tree nodes claim the same legacy path."))

    creates, updates, notes = [], [], []
    for entry in entries:
        key = entry["legacy_path"]
        parent_key = entry["parent_key"]
        linked_parent = matches.get(parent_key)
        parent = (
            linked_parent.name if linked_parent else (root if not parent_key else None)
        )
        existing = matches.get(key)
        title = entry["node_title"]
        if parent and (parent, sibling_key(company, parent, title)) in local_siblings:
            issues.append(
                _("A local-only sibling already uses the name {0}.").format(title)
            )
        if not existing:
            creates.append(key)
            notes.append(_("Create {0}.").format(title))
            continue
        if existing.level != entry["legacy_doctype"]:
            issues.append(
                _("Legacy level differs for node {0}.").format(existing.node_title)
            )
        changed = [
            field
            for field in IMPORT_FIELDS
            if (existing.get(field) or "") != (entry.get(field) or "")
        ]
        moved = (existing.get(PARENT) or "") != (parent or "")
        if moved:
            changed.append("parent")
        if changed:
            updates.append((key, moved or "node_title" in changed))
            notes.append(_("Update {0}: {1}.").format(title, ", ".join(changed)))

    removals.sort(key=lambda row: LEVELS.index(row.level), reverse=True)
    notes.extend(
        _("Remove menu placement {0}.").format(row.node_title) for row in removals
    )
    return matches, creates, updates, removals, notes, issues


def load_import_rows(company, lock):
    fields = ["name", "level", PARENT, *IMPORT_FIELDS]
    if not lock:
        return frappe.get_list(
            NODE, filters={"company": company}, fields=fields, limit_page_length=0
        )
    rows = frappe.db.get_values(
        NODE, {"company": company}, fields, as_dict=True, for_update=True
    )
    for row in rows:
        frappe.has_permission(NODE, "read", doc=row.name, throw=True)
    return rows


def retired_categories(company, state, lock):
    retired = []
    for name in state.get("retired", []):
        if not frappe.db.get_value(
            "Category", {"name": name, "company": company}, "name", for_update=lock
        ):
            continue
        category = frappe.get_doc("Category", name, for_update=lock)
        category.check_permission("read")
        if not (
            category.get("todisplay")
            or category.get("mobile_display")
            or category.get("sub_category")
        ):
            retired.append(name)
    return retired


def apply_import(company, root, entries, matches, updates, removals):
    root = root or create_root(company)
    update_keys = {key for key, _structural in updates}
    # Free sibling names before renamed or moved placements take their final slots.
    temporary = [matches[key] for key, structural in updates if structural] + removals
    for row in temporary:
        doc = frappe.get_doc(NODE, row.name, for_update=True)
        doc.node_title = uuid4().hex
        doc.save()

    names = {}
    for entry in entries:
        key = entry["legacy_path"]
        existing = matches.get(key)
        parent = names[entry["parent_key"]] if entry["parent_key"] else root
        values = {field: entry[field] for field in IMPORT_FIELDS}
        values[PARENT] = parent
        if not existing:
            doc = frappe.get_doc({"doctype": NODE, "company": company, **values})
            doc.flags.legacy_import = True
            doc.insert()
            names[key] = doc.name
            continue
        names[key] = existing.name
        if key in update_keys:
            doc = frappe.get_doc(NODE, existing.name, for_update=True)
            doc.flags.legacy_import = True
            doc.update(values)
            doc.save()

    for row in removals:
        frappe.delete_doc(NODE, row.name)
    return root


@frappe.whitelist(methods=["POST"])
def import_hierarchy(company, apply=0, preview_token=None, review_tree_changes=0):
    frappe.only_for("System Manager")
    check_company(company)
    frappe.has_permission(NODE, "read", throw=True)
    apply = bool(cint(apply))
    review = bool(cint(review_tree_changes))
    if apply:
        lock_tree()
    edges = verify_legacy_schema()
    root_state = frappe.db.get_value(
        NODE,
        {"company": company, "level": "Company"},
        "legacy_sync_state",
        for_update=apply,
    )
    state = frappe.parse_json(root_state) if root_state else {}
    retired = retired_categories(company, state, apply)
    warnings = []
    entries, issues, unscoped = collect(
        company, excluded=retired, edges=edges, lock=apply, orphan_warnings=warnings
    )
    rows = sorted(load_import_rows(company, apply), key=lambda row: row.name)
    root = next((row.name for row in rows if row.level == "Company"), None)
    matches, creates, updates, removals, changes, conflicts = plan_import(
        company, root, rows, entries
    )
    issues = [*issues, *conflicts]
    if (updates or removals) and not review:
        issues.append(
            _(
                "Review updates and removals before replacing tree placements from Sajha Menu."
            )
        )
    token = fingerprint([company, entries, rows, retired, state, review])
    result = {
        "preview_token": token,
        "pending": len(creates),
        "update_count": len(updates),
        "remove_count": len(removals),
        "issues": issues,
        "warnings": warnings,
        "changes": changes,
        "unscoped_masters": unscoped,
        "applied": False,
    }
    if not apply or issues:
        return result
    if token != preview_token:
        frappe.throw(_("The hierarchy changed. Preview it again before importing."))
    if creates or updates or removals:
        root = apply_import(company, root, entries, matches, updates, removals)
    if root:
        frappe.has_permission(NODE, "write", doc=root, throw=True)
        frappe.db.set_value(
            NODE,
            root,
            "legacy_sync_state",
            frappe.as_json(
                {"snapshot": fingerprint(entries), "retired": sorted(retired)}
            ),
            update_modified=False,
        )
    result["applied"] = True
    return result
