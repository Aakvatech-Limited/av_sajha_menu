import json

import frappe
from frappe.core.doctype.user_permission.user_permission import get_user_permissions
from frappe.query_builder.functions import Coalesce, IfNull
from frappe.utils import flt
from pypika.functions import NullIf

from av_sajha_menu.restaurant_setup import get_payment_modes

STOCK_ROLES = {
    "System Manager",
    "Stock Manager",
    "Stock User",
    "Purchase Manager",
    "Purchase User",
    "Accounts Manager",
    "Accounts User",
    "Sajha Front",
}
APPROVER_ROLES = {"System Manager", "Stock Manager", "Accounts Manager"}


def get_access():
    """Who the user is on the stock page. `companies` is None when unrestricted."""
    user = frappe.session.user
    roles = set(frappe.get_roles())
    admin = user == "Administrator" or "System Manager" in roles
    if not admin and not roles & STOCK_ROLES:
        frappe.throw("You don't have a stock role.", frappe.PermissionError)
    companies = None
    if not admin:
        # User.company comes from CSF TZ, so it may not exist on this site.
        if frappe.get_meta("User").has_field("company"):
            home = frappe.db.get_value("User", user, "company")
            companies = [home] if home else None
        permitted = [d.doc for d in get_user_permissions(user).get("Company", [])]
        if permitted:
            companies = [c for c in permitted if companies is None or c in companies]
    return frappe._dict(
        companies=companies, approver=admin or bool(roles & APPROVER_ROLES)
    )


def check_company(access, company):
    if access.companies is not None and company not in access.companies:
        frappe.throw(
            "This restaurant belongs to another company.", frappe.PermissionError
        )


def get_recent(outlet):
    """The latest entries recorded for a restaurant, newest first."""
    rows = []
    for doctype, value in (
        ("Purchase Invoice", "grand_total"),
        ("Stock Entry", "value_difference"),
        ("Stock Reconciliation", "difference_amount"),
    ):
        fields = ["name", "docstatus", "creation", f"{value} as value"]
        if doctype == "Stock Entry":
            fields.append("purpose")
        for row in frappe.get_all(
            doctype,
            filters={"av_outlet": outlet, "docstatus": ["<", 2]},
            fields=fields,
            order_by="creation desc",
            limit=10,
        ):
            row.doctype = doctype
            if doctype == "Purchase Invoice":
                row.kind = "Bought"
            elif doctype == "Stock Reconciliation":
                row.kind = "Counted"
            else:
                issued = row.pop("purpose") == "Material Issue"
                row.kind = "Lost" if issued else "Found"
                row.value = abs(flt(row.value))
            rows.append(row)
    return sorted(rows, key=lambda row: row.creation, reverse=True)[:10]


def get_items(store, what, txt=None, group=None):
    """Stock items with their quantity and best known cost in the store room."""
    item = frappe.qb.DocType("Item")
    stock = frappe.qb.DocType("Bin")
    query = (
        frappe.qb.from_(item)
        .left_join(stock)
        .on((stock.item_code == item.name) & (stock.warehouse == store))
        .select(
            item.name.as_("code"),
            item.item_name,
            item.item_group,
            item.stock_uom.as_("uom"),
            IfNull(stock.actual_qty, 0).as_("qty"),
            Coalesce(
                NullIf(stock.valuation_rate, 0),
                NullIf(item.last_purchase_rate, 0),
                NullIf(item.valuation_rate, 0),
                0,
            ).as_("cost"),
        )
        .where((item.disabled == 0) & (item.is_stock_item == 1))
        .where((item.has_variants == 0) & (item.has_batch_no == 0))
        .where(item.has_serial_no == 0)
        .orderby(item.item_name)
    )
    if what == "count":
        if group:
            query = query.where(item.item_group == group)
        else:
            query = query.where(stock.name.isnotnull())
        return query.limit(500).run(as_dict=True)
    text = f"%{txt or ''}%"
    query = query.where(item.name.like(text) | item.item_name.like(text))
    return query.limit(15).run(as_dict=True)


@frappe.whitelist(methods=["GET"])
def lookup(what=None, outlet=None, txt=None, group=None):
    """Data for the /restaurant-stock page. Read only."""
    access = get_access()

    if what == "init":
        where = {"av_store_warehouse": ["is", "set"]}
        if access.companies is not None:
            where["company"] = ["in", access.companies]
        groups = frappe.get_all(
            "Item Group", filters={"is_group": 0}, pluck="name", order_by="name"
        )
        out = {
            "outlets": frappe.get_all(
                "Restaurant names",
                filters=where,
                fields=["name", "company", "av_store_warehouse as store"],
                order_by="name",
            ),
            "missing": frappe.db.count(
                "Restaurant names", {"av_store_warehouse": ["is", "not set"]}
            ),
            "suppliers": frappe.get_all(
                "Supplier",
                filters={"disabled": 0},
                pluck="name",
                order_by="name",
                limit=500,
            ),
            "uoms": frappe.get_all(
                "UOM", filters={"enabled": 1}, pluck="name", order_by="name"
            ),
            "groups": groups,
            "modes": get_payment_modes(),
        }
    else:
        outlet = frappe.get_doc("Restaurant names", outlet)
        check_company(access, outlet.company)
        store = outlet.av_store_warehouse
        if what == "recent":
            out = get_recent(outlet.name)
        else:
            out = get_items(store, what, txt, group)
            for r in out:
                r["uoms"] = frappe.get_all(
                    "UOM Conversion Detail",
                    filters={"parent": r.code, "parenttype": "Item"},
                    fields=["uom", "conversion_factor as f"],
                )
    return out


@frappe.whitelist(methods=["POST"])
def save_stock(payload):
    """Record stock bought, found, lost or counted for one restaurant.
    Documents are created with the user's own permissions; above the restaurant's limit they stay in draft for a manager.
    """
    access = get_access()

    p = json.loads(payload or "{}")
    action = p.get("action")
    outlet = frappe.get_doc("Restaurant names", p.get("outlet"))
    check_company(access, outlet.company)
    store = outlet.get("av_store_warehouse")
    if not store:
        frappe.throw(
            "Set the store room for " + outlet.name + " in restaurant setup first."
        )
    company = outlet.company
    rows = [r for r in (p.get("rows") or []) if (r.get("item") or "").strip()]
    if not rows:
        frappe.throw("Add at least one item.")
    names = [r.get("item").strip().lower() for r in rows]
    if action != "bought" and len(names) != len(set(names)):
        frappe.throw("The same item is listed twice.")

    def factor(item, uom):
        stock_uom = frappe.db.get_value("Item", item, "stock_uom")
        if not uom or uom == stock_uom:
            return 1
        f = frappe.db.get_value(
            "UOM Conversion Detail",
            {"parent": item, "parenttype": "Item", "uom": uom},
            "conversion_factor",
        )
        if not f:
            frappe.throw(
                item + " has no conversion from " + uom + " to " + stock_uom + "."
            )
        return flt(f)

    def bin_of(item):
        b = (
            frappe.db.get_value(
                "Bin",
                {"item_code": item, "warehouse": store},
                ["actual_qty", "valuation_rate"],
                as_dict=True,
            )
            or {}
        )
        i = frappe.db.get_value(
            "Item", item, ["last_purchase_rate", "valuation_rate"], as_dict=True
        )
        return {
            "qty": flt(b.get("actual_qty")),
            "cost": flt(b.get("valuation_rate"))
            or flt(i.last_purchase_rate)
            or flt(i.valuation_rate),
        }

    def find(row):
        name = frappe.db.exists("Item", row.get("item").strip())
        if not name:
            frappe.throw("Item " + row.get("item") + " was not found.")
        return name

    value = 0
    if action == "bought":
        supplier = (p.get("supplier") or "").strip()
        if not supplier:
            frappe.throw("Who did you buy from?")
        if not frappe.db.exists("Supplier", supplier):
            group = (
                frappe.db.get_single_value("Buying Settings", "supplier_group")
                or frappe.get_all(
                    "Supplier Group", filters={"is_group": 0}, pluck="name", limit=1
                )[0]
            )
            supplier = (
                frappe.get_doc(
                    {
                        "doctype": "Supplier",
                        "supplier_name": supplier,
                        "supplier_group": group,
                    }
                )
                .insert()
                .name
            )
        bill = (p.get("bill_no") or "").strip()
        if bill and frappe.db.exists(
            "Purchase Invoice",
            {
                "supplier": supplier,
                "bill_no": bill,
                "docstatus": ["<", 2],
                "company": company,
            },
        ):
            frappe.throw(
                "Invoice " + bill + " from " + supplier + " is already recorded."
            )
        items = []
        for r in rows:
            if flt(r.get("qty")) <= 0 or flt(r.get("rate")) <= 0:
                frappe.throw(r.get("item") + " needs a quantity and a cost.")
            code = frappe.db.exists("Item", r.get("item").strip())
            if not code:
                if not r.get("uom") or not p.get("raw_group"):
                    frappe.throw(
                        "New item " + r.get("item") + " needs a unit and an item group."
                    )
                code = (
                    frappe.get_doc(
                        {
                            "doctype": "Item",
                            "item_code": r.get("item").strip(),
                            "item_name": r.get("item").strip(),
                            "item_group": p.get("raw_group"),
                            "stock_uom": r.get("uom"),
                            "is_stock_item": 1,
                            "is_purchase_item": 1,
                            "is_sales_item": 0,
                            "item_defaults": [
                                {"company": company, "default_warehouse": store}
                            ],
                        }
                    )
                    .insert()
                    .name
                )
            uom = r.get("uom") or frappe.db.get_value("Item", code, "stock_uom")
            items.append(
                {
                    "item_code": code,
                    "qty": flt(r.get("qty")),
                    "uom": uom,
                    "conversion_factor": factor(code, uom),
                    "rate": flt(r.get("rate")),
                    "warehouse": store,
                }
            )
            value = value + flt(r.get("qty")) * flt(r.get("rate"))
        doc = frappe.get_doc(
            {
                "doctype": "Purchase Invoice",
                "supplier": supplier,
                "company": company,
                "update_stock": 1,
                "set_warehouse": store,
                "bill_no": bill or None,
                "bill_date": frappe.utils.nowdate() if bill else None,
                "ignore_pricing_rule": 1,
                "items": items,
            }
        )
        if p.get("mode"):
            account = frappe.db.get_value(
                "Mode of Payment Account",
                {"parent": p.get("mode"), "company": company},
                "default_account",
            )
            if not account:
                frappe.throw(p.get("mode") + " has no account for " + company + ".")
            doc.is_paid = 1
            doc.mode_of_payment = p.get("mode")
            doc.cash_bank_account = account
            # ERPNext rounds the invoice, so pay its total rather than our own sum.
            doc.set_missing_values()
            doc.calculate_taxes_and_totals()
            doc.paid_amount = doc.rounded_total or doc.grand_total
    elif action in ("found", "lost"):
        reason = (p.get("reason") or "").strip()
        if not reason:
            frappe.throw("Choose a reason.")
        items = []
        for r in rows:
            code = find(r)
            if flt(r.get("qty")) <= 0:
                frappe.throw(code + " needs a quantity.")
            k = factor(code, r.get("uom"))
            b = bin_of(code)
            qty = flt(r.get("qty")) * k
            if action == "lost" and qty > b["qty"]:
                frappe.throw(
                    "Only "
                    + str(b["qty"])
                    + " "
                    + frappe.db.get_value("Item", code, "stock_uom")
                    + " of "
                    + code
                    + " in stock. Count it first if that is wrong."
                )
            line = {
                "item_code": code,
                "qty": flt(r.get("qty")),
                "uom": r.get("uom") or frappe.db.get_value("Item", code, "stock_uom"),
                "conversion_factor": k,
            }
            if action == "found":
                # The cost typed is per chosen unit; stock is valued per stock unit.
                cost = flt(r.get("rate")) / k or b["cost"]
                if not cost:
                    frappe.throw(code + " has no known cost. Enter one.")
                line["t_warehouse"] = store
                line["basic_rate"] = cost
                line["set_basic_rate_manually"] = 1
                value = value + qty * cost
            else:
                line["s_warehouse"] = store
                value = value + qty * b["cost"]
            items.append(line)
        kind = "Material Receipt" if action == "found" else "Material Issue"
        doc = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": kind,
                "purpose": kind,
                "company": company,
                "av_stock_reason": reason,
                "remarks": reason + (": " + p.get("note") if p.get("note") else ""),
                "items": items,
            }
        )
    elif action == "counted":
        opening = p.get("opening")
        items = []
        for r in rows:
            if r.get("qty") in (None, ""):
                continue
            code = find(r)
            if flt(r.get("qty")) < 0:
                frappe.throw(code + " can't be below zero.")
            b = bin_of(code)
            qty = flt(r.get("qty")) * factor(code, r.get("uom"))
            cost = flt(r.get("rate")) or b["cost"]
            if opening and frappe.db.exists(
                "Stock Ledger Entry",
                {"item_code": code, "warehouse": store, "is_cancelled": 0},
            ):
                frappe.throw(
                    code
                    + " already has stock history in "
                    + store
                    + ". Use a normal count."
                )
            if qty == b["qty"] and (not flt(r.get("rate")) or cost == b["cost"]):
                continue
            if qty and not cost:
                frappe.throw(code + " has no known cost. Enter one.")
            items.append(
                {
                    "item_code": code,
                    "warehouse": store,
                    "qty": qty,
                    "valuation_rate": cost,
                }
            )
            value = value + abs(qty - b["qty"]) * cost
        if not items:
            frappe.throw(
                "Everything counted matches the system, so there is nothing to save."
            )
        account = None
        if opening:
            account = frappe.db.get_value(
                "Account",
                {"company": company, "account_type": "Temporary", "is_group": 0},
                "name",
            )
            if not account:
                frappe.throw(
                    "Company " + company + " has no Temporary Opening account."
                )
        else:
            account = frappe.db.get_value(
                "Company", company, "stock_adjustment_account"
            )
        doc = frappe.get_doc(
            {
                "doctype": "Stock Reconciliation",
                "company": company,
                "purpose": "Opening Stock" if opening else "Stock Reconciliation",
                "set_warehouse": store,
                "expense_account": account,
                "cost_center": frappe.db.get_value("Company", company, "cost_center"),
                "items": items,
            }
        )
    else:
        frappe.throw("Unknown stock action.")

    doc.av_outlet = outlet.name
    doc.insert()
    limit = flt(outlet.get("av_stock_approval_limit"))
    hold = not doc.has_permission("submit") or (
        limit and value > limit and not access.approver
    )
    if not hold:
        doc.submit()
    return {
        "doctype": doc.doctype,
        "name": doc.name,
        "draft": 1 if hold else 0,
        "value": value,
        "lines": len(items),
    }
