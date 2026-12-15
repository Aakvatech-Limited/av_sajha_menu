from hashlib import sha256

import frappe
from frappe import _
from frappe.utils import cint
from frappe.utils.nestedset import NestedSet

NODE = "Menu Hierarchy Node"
LEVELS = (
    "Company",
    "Category",
    "Sub Category",
    "Super Sub Category",
    "Item Category",
    "Item",
)
DISPLAY_FIELDS = ("image", "show_on_menu", "show_on_mobile")


def lock_tree():
    # Frappe NestedSet shifts coordinates across all roots in this DocType.
    frappe.db.get_value("DocType", NODE, "name", for_update=True)


def check_company(company):
    if not company:
        frappe.throw(_("Select a company."))
    frappe.get_doc("Company", company).check_permission("read")


def sibling_key(company, parent, label):
    return sha256(
        frappe.as_json([company, parent or "", label.strip().casefold()]).encode()
    ).hexdigest()


class MenuHierarchyNode(NestedSet):
    nsm_parent_field = "parent_menu_hierarchy_node"
    allow_root_deletion = False

    def check_if_latest(self):
        lock_tree()
        super().check_if_latest()

    def before_validate(self):
        check_company(self.company)
        self.node_title = (self.node_title or "").strip()
        if not self.node_title:
            frappe.throw(_("Enter a display name."))

        previous = None
        if not self.is_new():
            previous = self.get_doc_before_save()
            self.lft, self.rgt, self.old_parent = (
                previous.lft,
                previous.rgt,
                previous.old_parent,
            )
            if previous.company != self.company:
                frappe.throw(_("The company cannot change."))
        else:
            self.lft, self.rgt, self.old_parent = 0, 0, None

        level_index = 0
        if self.parent_menu_hierarchy_node:
            parent = frappe.get_doc(
                NODE, self.parent_menu_hierarchy_node, for_update=True
            )
            parent.check_permission("read")
            if parent.company != self.company:
                frappe.throw(_("Select a parent in the same company."))
            if not parent.is_group:
                frappe.throw(_("Products cannot have children."))
            level_index = LEVELS.index(parent.level) + 1
            if previous and previous.lft <= parent.lft <= previous.rgt:
                frappe.throw(_("A node cannot move into its own subtree."))
        else:
            self.node_title = self.company

        level = LEVELS[level_index]
        if previous and previous.level != level:
            frappe.throw(
                _(
                    "Move this node under a parent at the same level as its current parent."
                )
            )
        self.level, self.is_group = level, int(level != "Item")
        self.sort_order = cint(self.sort_order)
        if self.sort_order < 0:
            frappe.throw(_("Sort order must be zero or greater."))
        if not self.is_group:
            if not self.item:
                frappe.throw(_("Select an ERPNext Item."))
            frappe.get_doc("Item", self.item).check_permission("read")
        elif self.item:
            frappe.throw(_("Only product nodes can link an Item."))

        if previous:
            self.legacy_sync_state = previous.legacy_sync_state
        if previous and not self.flags.legacy_import:
            self.legacy_doctype = previous.legacy_doctype
            self.legacy_master = previous.legacy_master
            self.legacy_path = previous.legacy_path
            self.legacy_row = previous.legacy_row
        elif not self.flags.legacy_import:
            self.legacy_sync_state = None
            self.legacy_doctype = None
            self.legacy_master = None
            self.legacy_path = None
            self.legacy_row = None

        label = self.company if not level_index else self.node_title
        self.sibling_key = sibling_key(
            self.company, self.parent_menu_hierarchy_node, label
        )
        existing = frappe.db.get_value(
            NODE, {"sibling_key": self.sibling_key}, "name", for_update=True
        )
        if existing and existing != self.name:
            frappe.throw(
                _(
                    "A node with this display name already exists under the selected parent."
                )
            )

    def on_trash(self):
        lock_tree()
        check_company(self.company)
        current = frappe.get_doc(NODE, self.name, for_update=True)
        if frappe.db.get_value(
            NODE, {self.nsm_parent_field: self.name}, "name", for_update=True
        ):
            frappe.throw(_("Remove or move this node's children first."))
        self.lft, self.rgt, self.old_parent = (
            current.lft,
            current.rgt,
            current.old_parent,
        )
        self.set(self.nsm_parent_field, current.get(self.nsm_parent_field))
        super().on_trash()
