from collections import defaultdict

import frappe
from frappe import _
from frappe.model import default_fields
from frappe.utils import cint

from av_sajha_menu.av_sajha_menu.doctype.menu_hierarchy_node.menu_hierarchy_node import (
    DISPLAY_FIELDS,
    LEVELS,
    NODE,
    check_company,
    lock_tree,
)
from av_sajha_menu.legacy import (
    TITLE_FIELDS,
    collect,
    display,
    fingerprint,
    path_key,
    verify_legacy_schema,
)

LEGACY_DISPLAY = dict(
    zip(DISPLAY_FIELDS, ("image", "todisplay", "mobile_display"), strict=True)
)
NODE_FIELDS = (
    "name",
    "level",
    "parent_menu_hierarchy_node",
    "node_title",
    "item",
    "legacy_doctype",
    "legacy_master",
    "legacy_path",
    "legacy_row",
    "legacy_category_type",
    *DISPLAY_FIELDS,
)


def sync_nodes(company, lock):
    rows = frappe.db.get_values(
        NODE,
        {"company": company},
        [*NODE_FIELDS, "legacy_sync_state"],
        order_by="sort_order asc, node_title asc, name asc",
        for_update=lock,
        as_dict=True,
    )
    for row in rows:
        frappe.has_permission(NODE, "write", doc=row.name, throw=True)
    root = next((row for row in rows if row.level == "Company"), None)
    if not root:
        frappe.throw(
            _(
                "Add the company root and import its existing Sajha Menu hierarchy first."
            )
        )
    return root, [row for row in rows if row.name != root.name]


def node_ref(node):
    if node.level == "Item":
        return "Item", node.item
    return node.level, node.legacy_master or None


def examine(rows, current, state, review_legacy_changes):
    """Compare current source ownership and the selected company tree before writes."""
    paths = {row.legacy_path for row in rows if row.legacy_path}
    current_paths = {entry["legacy_path"] for entry in current}
    issues = []
    if len(paths) != sum(bool(row.legacy_path) for row in rows):
        issues.append(_("Multiple tree nodes claim the same legacy row."))
    if not state.get("snapshot") and current_paths - paths:
        issues.append(_("Import all existing legacy paths before the first publish."))
    current_digest = fingerprint(current)
    drift = bool(state.get("snapshot") and state["snapshot"] != current_digest)
    if drift and not review_legacy_changes:
        issues.append(
            _(
                "The legacy hierarchy changed since the last publish. Review the differences before publishing."
            )
        )
    return {
        "issues": issues,
        "drift": drift,
        "legacy_snapshot": current_digest,
        "token": fingerprint([current, rows, state, bool(review_legacy_changes)]),
    }


def has_outside_references(doc, active_rows, edge, lock):
    """A legacy child table belongs to its master, even if several paths expose it."""
    _owner, _table_field, link_field, _target, child_type = edge
    refs = frappe.db.get_values(
        child_type,
        {link_field: doc.name},
        ["name", "parenttype", "parentfield", "parent"],
        for_update=lock,
        as_dict=True,
    )
    return any(
        (row.parenttype, row.parentfield, row.parent, row.name) not in active_rows
        for row in refs
    )


def check_group_write(doc, active_rows, edge, lock):
    if has_outside_references(doc, active_rows, edge, lock):
        frappe.throw(
            _(
                "Legacy master {0} is also referenced outside this company hierarchy. Duplicate it before changing it."
            ).format(doc.name)
        )


def row_values(child, target_field, target_name, values):
    data = {}
    if child:
        excluded = {*default_fields, "doctype", "parent", "parenttype", "parentfield"}
        data.update(
            {
                key: value
                for key, value in child.as_dict().items()
                if key not in excluded and not key.startswith("_")
            }
        )
    data.update(values)
    data[target_field] = target_name
    return data


def projection_matches(entries, paths):
    if list(paths) != [entry["legacy_path"] for entry in entries]:
        return False
    for entry in entries:
        node = paths[entry["legacy_path"]]
        fields = ("node_title", *DISPLAY_FIELDS)
        if any((entry[field] or "") != (node.get(field) or "") for field in fields):
            return False
        if node.level == "Category" and node.legacy_category_type:
            if entry["legacy_category_type"] != node.legacy_category_type:
                return False
    return True


class Publisher:
    def __init__(self, company, rows, current, sources, edges, state, *, lock):
        self.company = company
        self.rows = rows
        self.sources = sources
        self.edges = edges
        self.state = state
        self.lock = lock
        self.docs = {(doc.doctype, doc.name): doc for doc, _child in sources.values()}
        self.incoming = {rule[3]: rule for rule in edges}
        self.source_rows = {
            (row.doctype, row.name): row for _doc, row in sources.values() if row
        }
        self.outgoing = {rule[0]: rule for rule in edges}
        self.active_rows = {
            (child.parenttype, child.parentfield, child.parent, child.name)
            for _master, child in sources.values()
            if child
        }
        self.current = {entry["legacy_path"]: entry for entry in current}
        self.category_types = frappe.get_meta("Category").get_field("type")
        self.target_labels = {}
        self.by_parent = defaultdict(list)
        self.notes = []
        for node in rows:
            self.by_parent[node.parent_menu_hierarchy_node].append(node)

    def existing(self, node):
        doctype, name = node_ref(node)
        if name and (doctype, name) not in self.docs:
            master = frappe.get_doc(doctype, name, for_update=self.lock)
            master.check_permission("read")
            self.docs[doctype, name] = master
        return self.docs.get((doctype, name))

    def old_row(self, node):
        source = self.sources.get(node.legacy_path)
        if source:
            return source[1]
        incoming = self.incoming.get(node.level)
        return (
            self.source_rows.get((incoming[4], node.legacy_row)) if incoming else None
        )

    def desired_display(self, node, master, child_meta):
        master_values, row_changes = {}, {}
        source = self.sources.get(node.legacy_path)
        previous = (
            display(self.old_row(node), source[0])
            if source
            else display(self.old_row(node), master)
            if master
            else {
                "show_on_menu": 1,
                "show_on_mobile": 1,
                "image": None,
            }
        )
        for key, field in LEGACY_DISPLAY.items():
            target = child_meta.get_field(field) if child_meta else None
            master_field = frappe.get_meta(node.level).get_field(field)
            if (previous[key] or "") == (node.get(key) or "") and master:
                continue
            if target:
                row_changes[field] = node.get(key)
            elif node.level != "Item" and master_field:
                master_values[field] = node.get(key)
            elif (previous[key] or "") != (node.get(key) or ""):
                frappe.throw(
                    _("The legacy schema cannot store {0} for {1}.").format(
                        field, node.node_title
                    )
                )
        return master_values, row_changes

    def desired_children(self, parent, placements, link):
        children = []
        for child in self.by_parent[parent]:
            target, changes = placements[child.name]
            old_row = self.old_row(child)
            children.append(
                (child, old_row, row_values(old_row, link, target, changes))
            )
        return children

    def create_master(self, node, master_values, placements):
        meta = frappe.get_meta(node.level)
        title_field = TITLE_FIELDS[LEVELS.index(node.level) - 1]
        if not meta.has_field(title_field):
            frappe.throw(
                _("Missing legacy title field {0}.{1}.").format(node.level, title_field)
            )
        values = {"doctype": node.level, title_field: node.node_title, **master_values}
        if meta.has_field("company"):
            values["company"] = self.company
        if node.level == "Category" and self.category_types:
            if node.legacy_category_type:
                values["type"] = node.legacy_category_type
            elif self.category_types.reqd and not self.category_types.default:
                frappe.throw(
                    _("Set Sajha Menu Category Type for {0} before publishing.").format(
                        node.node_title
                    )
                )
        _owner, table, link, _target, _child_type = self.outgoing[node.level]
        values[table] = [
            data
            for _child, _row, data in self.desired_children(node.name, placements, link)
        ]
        if not self.lock:
            # Stable preview reference. No draft masters are saved during a preview.
            return frappe._dict(values, name=node.name)
        return frappe.get_doc(values).insert()

    def remove_moved_rows_from_detached_parents(self, placements, desired_groups):
        obsolete = defaultdict(set)
        for node in self.rows:
            old = self.old_row(node)
            if not old or old.parenttype not in self.incoming:
                continue
            key = (old.parenttype, old.parent)
            target = placements.get(node.parent_menu_hierarchy_node)
            if target and target[0] != old.parent and key not in desired_groups:
                obsolete[key].add(old.name)

        for (doctype, name), names in obsolete.items():
            master = self.docs[doctype, name]
            if has_outside_references(
                master, self.active_rows, self.incoming[doctype], self.lock
            ):
                continue
            master.check_permission("write")
            self.notes.append(
                _("Remove moved links from detached legacy master {0}.").format(name)
            )
            table = self.outgoing[doctype][1]
            if self.lock:
                master.set(
                    table, [row for row in master.get(table) if row.name not in names]
                )
                master.save()
                if any(row.name in names for row in master.get(table)):
                    frappe.throw(
                        _("The legacy controller kept obsolete links on {0}.").format(
                            name
                        )
                    )

    def run(self, root):
        desired_groups = {}
        placements, created = {}, set()
        for node in sorted(
            self.rows, key=lambda item: LEVELS.index(item.level), reverse=True
        ):
            master = self.existing(node)
            incoming = self.incoming.get(node.level)
            child_meta = frappe.get_meta(incoming[4]) if incoming else None
            master_values, row_changes = self.desired_display(node, master, child_meta)
            if master and master.get("company") and master.company != self.company:
                frappe.throw(
                    _("Legacy master {0} belongs to another company.").format(
                        master.name
                    )
                )
            if master and node.level != "Item":
                title = TITLE_FIELDS[LEVELS.index(node.level) - 1]
                if node.node_title != (master.get(title) or master.get_title()):
                    if not frappe.get_meta(node.level).has_field(title):
                        frappe.throw(
                            _("Missing legacy title field {0}.{1}.").format(
                                node.level, title
                            )
                        )
                    master_values[title] = node.node_title
                if (
                    node.level == "Category"
                    and node.legacy_category_type
                    and node.legacy_category_type != master.get("type")
                ):
                    if not self.category_types:
                        frappe.throw(_("This legacy Category has no type field."))
                    master_values["type"] = node.legacy_category_type
            if node.level == "Category":
                position = self.by_parent[root.name].index(node) + 1
                if not master or cint(master.get("idx")) != position:
                    master_values["idx"] = position
            if not master:
                master = self.create_master(node, master_values, placements)
                created.add((node.level, master.name))
                master_values = {}
                self.notes.append(
                    _("Create {0} {1}").format(node.level, node.node_title)
                )
            if node.level == "Item":
                old_row = self.old_row(node)
                previous_label = (
                    (old_row.get("item_name") if old_row else None)
                    or master.item_name
                    or master.name
                )
                if node.node_title != previous_label:
                    title_field = child_meta.get_field("item_name")
                    if not title_field or title_field.fieldtype != "Data":
                        frappe.throw(
                            _(
                                "The legacy product row cannot store a display name for {0}."
                            ).format(node.node_title)
                        )
                    row_changes["item_name"] = node.node_title
            placements[node.name] = (master.name, row_changes)
            self.target_labels[master.name] = node.node_title
            if node.level == "Item":
                continue
            desired_groups.setdefault((node.level, master.name), []).append(
                (node, master, master_values)
            )

        children_by_node = {}
        for (doctype, master_name), locations in desired_groups.items():
            rule = self.outgoing[doctype]
            _owner, table, link, _target, _child = rule
            projections = []
            for node, master, fields in locations:
                projections.append(
                    (
                        node,
                        master,
                        fields,
                        self.desired_children(node.name, placements, link),
                    )
                )
            representative, master, fields, children = projections[0]
            signature = [
                (data, old.name if old else None) for _node, old, data in children
            ]
            for _node, _master, other_fields, other_children in projections[1:]:
                if (
                    other_fields != fields
                    or [
                        (data, old.name if old else None)
                        for _child, old, data in other_children
                    ]
                    != signature
                ):
                    frappe.throw(
                        _(
                            "Shared legacy master {0} has different proposed content. Duplicate it before publishing."
                        ).format(master_name)
                    )
            old_rows = master.get(table) or []
            changed_table = False
            if (doctype, master_name) not in created:
                current = [
                    (row_values(row, link, row.get(link), {}), row.name)
                    for row in old_rows
                ]
                changed_table = current != signature
            if changed_table or fields:
                if doctype in self.incoming and (doctype, master_name) in self.docs:
                    check_group_write(
                        master, self.active_rows, self.incoming[doctype], self.lock
                    )
                if (doctype, master_name) in self.docs:
                    master.check_permission("write")
                if changed_table:
                    old_labels = ", ".join(row.get(link) for row in old_rows)
                    new_labels = ", ".join(
                        self.target_labels.get(data[link], data[link])
                        for _child, _row, data in children
                    )
                    self.notes.append(
                        _("Update {0} {1} links ({2}) → ({3})").format(
                            doctype, representative.node_title, old_labels, new_labels
                        )
                    )
                for field, value in fields.items():
                    self.notes.append(
                        _("Update {0} {1}.{2}: {3} → {4}").format(
                            doctype,
                            representative.node_title,
                            field,
                            master.get(field),
                            value,
                        )
                    )
                for child, old_row, values in children:
                    for field, value in placements[child.name][1].items():
                        self.notes.append(
                            _("Update placement {0}.{1}: {2} → {3}").format(
                                child.node_title,
                                field,
                                old_row.get(field) if old_row else None,
                                values[field],
                            )
                        )
                if self.lock:
                    master.update(fields)
                    if changed_table:
                        master.set(table, [])
                        for position, (_node, old, data) in enumerate(children, 1):
                            if (
                                old
                                and old.parent == master.name
                                and old.parentfield == table
                            ):
                                old.update(data)
                                saved_row = master.append(table, old)
                            else:
                                saved_row = master.append(table, data)
                            saved_row.idx = position
                    master.save()
            if self.lock:
                expected = [data[link] for _node, _row, data in children]
                if [row.get(link) for row in master.get(table)] != expected:
                    frappe.throw(
                        _(
                            "The legacy controller changed the requested child rows for {0}."
                        ).format(master_name)
                    )
                for parent, _doc, _fields, items in projections:
                    children_by_node[parent.name] = {
                        child.name: row.name
                        for (child, _old, _data), row in zip(
                            items, master.get(table), strict=True
                        )
                    }

        self.remove_moved_rows_from_detached_parents(placements, desired_groups)
        retired = set(self.state.get("retired", []))
        for entry in self.current.values():
            if (
                not entry["parent_key"]
                and ("Category", entry["legacy_master"]) not in desired_groups
            ):
                category = self.docs["Category", entry["legacy_master"]]
                category.check_permission("write")
                flags = [
                    frappe.get_meta("Category").get_field(field)
                    for field in ("todisplay", "mobile_display")
                ]
                if not all(field and field.fieldtype == "Check" for field in flags):
                    frappe.throw(
                        _(
                            "Category {0} cannot be retired without both legacy display flags."
                        ).format(category.name)
                    )
                retired.add(category.name)
                self.notes.append(
                    _("Hide Category {0} and remove its hierarchy links").format(
                        category.name
                    )
                )
                if self.lock:
                    category.update(
                        {"todisplay": 0, "mobile_display": 0, "sub_category": []}
                    )
                    category.save()
                    if (
                        category.get("todisplay")
                        or category.get("mobile_display")
                        or category.get("sub_category")
                    ):
                        frappe.throw(
                            _(
                                "The legacy controller prevented retirement of Category {0}."
                            ).format(category.name)
                        )
        if self.lock:
            paths = {}

            def save_links(parent, parent_key=None):
                for child in self.by_parent[parent]:
                    master_name = placements[child.name][0]
                    row_id = (
                        children_by_node[parent][child.name]
                        if parent_key
                        else master_name
                    )
                    key = path_key(parent_key, row_id)
                    frappe.db.set_value(
                        NODE,
                        child.name,
                        {
                            "legacy_path": key,
                            "legacy_row": row_id if parent_key else None,
                            "legacy_doctype": child.level,
                            "legacy_master": master_name,
                        },
                        update_modified=False,
                    )
                    paths[key] = child
                    save_links(child.name, key)

            save_links(root.name)
            entries, issues, _unscoped = collect(
                self.company,
                excluded=retired,
                edges=self.edges,
                audit_orphans=False,
                lock=True,
            )
            if issues or not projection_matches(entries, paths):
                frappe.throw(
                    _(
                        "Legacy controllers changed the resulting hierarchy. Publish was rolled back."
                    )
                )
            frappe.db.set_value(
                NODE,
                root.name,
                "legacy_sync_state",
                frappe.as_json(
                    {
                        "snapshot": fingerprint(entries),
                        "retired": sorted(retired),
                    }
                ),
                update_modified=False,
            )
        return self.notes


def guard_legacy_write(doc, method=None, *args, **kwargs):
    # Standard legacy mutations share the publisher lock. A competing row lock
    # can cause the database to abort one request; that request must be retried.
    if cint(frappe.conf.get("av_sajha_menu_legacy_writeback")):
        lock_tree()


@frappe.whitelist(methods=["POST"])
def publish_hierarchy(company, apply=0, preview_token=None, review_legacy_changes=0):
    frappe.only_for("System Manager")
    check_company(company)
    frappe.has_permission(NODE, "write", throw=True)
    apply = bool(cint(apply))
    if apply:
        if not cint(frappe.conf.get("av_sajha_menu_legacy_writeback")):
            frappe.throw(_("Legacy write-back is disabled on this site."))
        lock_tree()
    edges = verify_legacy_schema()
    root, rows = sync_nodes(company, apply)
    state = frappe.parse_json(root.legacy_sync_state) if root.legacy_sync_state else {}
    sources = {}
    current, issues, _unscoped = collect(
        company,
        sources=sources,
        excluded=state.get("retired", []),
        audit_orphans=False,
        edges=edges,
        lock=apply,
    )
    review = bool(cint(review_legacy_changes))
    result = examine(rows, current, state, review)
    result["issues"] += issues
    for category in state.get("retired", []):
        if not frappe.db.get_value("Category", category, "name", for_update=apply):
            continue
        doc = frappe.get_doc("Category", category, for_update=apply)
        doc.check_permission("read")
        if doc.get("todisplay") or doc.get("mobile_display") or doc.get("sub_category"):
            result["issues"].append(
                _(
                    "Retired legacy Category {0} was edited. Restore its hidden, empty state before publishing."
                ).format(category)
            )
    result["enabled"] = bool(cint(frappe.conf.get("av_sajha_menu_legacy_writeback")))
    if result["issues"]:
        return result
    if apply and preview_token != result["token"]:
        frappe.throw(_("The hierarchy changed since the preview. Preview it again."))
    result["changes"] = Publisher(
        company, rows, current, sources, edges, state, lock=apply
    ).run(root)
    result["applied"] = apply
    return result
