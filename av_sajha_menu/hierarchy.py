import frappe
from frappe import _
from frappe.utils import flt, cint

from av_sajha_menu.av_sajha_menu.doctype.menu_hierarchy_node.menu_hierarchy_node import (
    DISPLAY_FIELDS,
    NODE,
    check_company,
    lock_tree,
)


@frappe.whitelist()
def children(doctype=NODE, parent=None, company=None, **kwargs):
    frappe.has_permission(NODE, "read", throw=True)
    if parent and parent != "Companies":
        doc = frappe.get_doc(NODE, parent)
        doc.check_permission("read")
        check_company(doc.company)
        if company and doc.company != company:
            frappe.throw(_("Select a node in the selected company."))
        filters = {"parent_menu_hierarchy_node": parent}
    else:
        filters = {"level": "Company"}

    if company:
        check_company(company)
        filters["company"] = company
    return [
        {
            "value": row.name,
            "title": row.node_title,
            "expandable": row.is_group,
            "company": row.company,
            "level": row.level,
        }
        for row in frappe.get_list(
            NODE,
            filters=filters,
            fields=["name", "node_title", "is_group", "company", "level"],
            order_by="sort_order asc, node_title asc, name asc",
            limit_page_length=0,
        )
    ]


@frappe.whitelist(methods=["POST"])
def create_root(company):
    check_company(company)
    lock_tree()
    frappe.has_permission(NODE, "create", throw=True)
    root = frappe.db.get_value(
        NODE, {"company": company, "level": "Company"}, "name", for_update=True
    )
    if root:
        frappe.get_doc(NODE, root).check_permission("read")
        return root
    return (
        frappe.get_doc({"doctype": NODE, "company": company, "node_title": company})
        .insert()
        .name
    )


@frappe.whitelist(methods=["POST"])
def add_tree_node(
    parent=None, company=None, node_title=None, item=None, is_root=False, **kwargs
):
    if is_root in (True, 1, "1", "true") or not parent or parent == "Companies":
        return create_root(company)
    parent_node = frappe.get_doc(NODE, parent)
    parent_node.check_permission("read")
    return (
        frappe.get_doc(
            {
                "doctype": NODE,
                "company": parent_node.company,
                "parent_menu_hierarchy_node": parent_node.name,
                "node_title": node_title,
                "item": item,
            }
        )
        .insert()
        .name
    )


@frappe.whitelist(methods=["POST"])
def duplicate(source, parent, title=None):
    lock_tree()
    original = frappe.get_doc(NODE, source)
    target = frappe.get_doc(NODE, parent)
    original.check_permission("read")
    target.check_permission("read")
    check_company(target.company)
    if original.company != target.company:
        frappe.throw(_("Select a parent in the same company."))
    if not original.parent_menu_hierarchy_node:
        frappe.throw(_("A company root cannot be duplicated."))
    if target.level != frappe.db.get_value(
        NODE, original.parent_menu_hierarchy_node, "level"
    ):
        frappe.throw(
            _("Select a parent whose children are at the source node's level.")
        )
    return (
        frappe.get_doc(
            {
                "doctype": NODE,
                "company": target.company,
                "parent_menu_hierarchy_node": target.name,
                "node_title": title or original.node_title,
                "item": original.item,
                **{field: original.get(field) for field in DISPLAY_FIELDS},
            }
        )
        .insert()
        .name
    )


@frappe.whitelist(methods=["POST"])
def reorder(node, direction):
    if direction not in ("up", "down"):
        frappe.throw(_("Choose up or down."))
    lock_tree()
    doc = frappe.get_doc(NODE, node)
    doc.check_permission("write")
    check_company(doc.company)
    if not doc.parent_menu_hierarchy_node:
        frappe.throw(_("Company roots are sorted by name."))
    rows = frappe.get_list(
        NODE,
        filters={"parent_menu_hierarchy_node": doc.parent_menu_hierarchy_node},
        pluck="name",
        order_by="sort_order asc, node_title asc, name asc",
        limit_page_length=0,
    )
    index = rows.index(node)
    target = index + (-1 if direction == "up" else 1)
    if not 0 <= target < len(rows):
        return
    rows[index], rows[target] = rows[target], rows[index]
    siblings = [frappe.get_doc(NODE, name) for name in rows]
    for sibling in siblings:
        sibling.check_permission("write")
    for order, sibling in enumerate(siblings, 1):
        if sibling.sort_order != order:
            sibling.sort_order = order
            sibling.save()


@frappe.whitelist(methods=["POST"])
def create_product(
    parent,
    item_code,
    title,
    item_group,
    stock_uom,
    warehouse=None,
    tax_template=None,
    price_list=None,
    rate=None,
    is_stock_item=1,
):
    lock_tree()
    target = frappe.get_doc(NODE, parent)
    target.check_permission("read")
    check_company(target.company)
    frappe.has_permission(NODE, "create", throw=True)
    if target.level != "Item Category":
        frappe.throw(_("Choose an Item Category as the parent."))
    if warehouse:
        warehouse_doc = frappe.get_doc("Warehouse", warehouse)
        warehouse_doc.check_permission("read")
        if warehouse_doc.company != target.company or warehouse_doc.is_group:
            frappe.throw(_("Choose a leaf warehouse in this company."))
    if tax_template:
        tax_doc = frappe.get_doc("Item Tax Template", tax_template)
        tax_doc.check_permission("read")
        if tax_doc.company != target.company:
            frappe.throw(_("Choose an Item Tax Template in this company."))
    if bool(price_list) != (rate is not None and rate != ""):
        frappe.throw(
            _("Enter both the selling price list and the rate, or leave both blank.")
        )
    if price_list:
        price_list_doc = frappe.get_doc("Price List", price_list)
        price_list_doc.check_permission("read")
        if not price_list_doc.enabled or not price_list_doc.selling or flt(rate) < 0:
            frappe.throw(
                _("Use an enabled selling price list and a non-negative rate.")
            )

    item = frappe.get_doc(
        {
            "doctype": "Item",
            "item_code": item_code,
            "item_name": title,
            "item_group": item_group,
            "stock_uom": stock_uom,
            "is_stock_item": cint(is_stock_item),
        }
    )
    if warehouse:
        item.append(
            "item_defaults", {"company": target.company, "default_warehouse": warehouse}
        )
    if tax_template:
        item.append("taxes", {"item_tax_template": tax_template})
    item.insert()
    if price_list:
        frappe.get_doc(
            {
                "doctype": "Item Price",
                "item_code": item.name,
                "price_list": price_list,
                "uom": item.stock_uom,
                "price_list_rate": flt(rate),
            }
        ).insert()
    return (
        frappe.get_doc(
            {
                "doctype": NODE,
                "company": target.company,
                "parent_menu_hierarchy_node": parent,
                "node_title": title,
                "item": item.name,
            }
        )
        .insert()
        .name
    )
