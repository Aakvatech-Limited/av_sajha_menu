import json

import frappe
from frappe.query_builder.functions import Count, IfNull, Max, Sum
from frappe.utils import cint, flt


def check_setup_access():
    if (
        frappe.session.user != "Administrator"
        and "System Manager" not in frappe.get_roles()
    ):
        frappe.throw(
            "Only a System Manager can use restaurant setup.", frappe.PermissionError
        )


def fiscal_device_field():
    """The POS Profile fiscal device field, which only sites with CSF TZ have."""
    return frappe.get_meta("POS Profile").get_field("electronic_fiscal_device")


def get_tax_templates():
    template = frappe.qb.DocType("Item Tax Template")
    detail = frappe.qb.DocType("Item Tax Template Detail")
    return (
        frappe.qb.from_(template)
        .left_join(detail)
        .on(detail.parent == template.name)
        .select(
            template.name, template.company, IfNull(Sum(detail.tax_rate), 0).as_("rate")
        )
        .where(template.disabled == 0)
        .groupby(template.name, template.company)
        .orderby(template.name)
        .run(as_dict=True)
    )


def get_payment_modes():
    """Enabled payment methods with the companies they have an account for."""
    mode = frappe.qb.DocType("Mode of Payment")
    account = frappe.qb.DocType("Mode of Payment Account")
    return (
        frappe.qb.from_(mode)
        .join(account)
        .on(account.parent == mode.name)
        .select(mode.name, account.company)
        .where((mode.enabled == 1) & (IfNull(account.default_account, "") != ""))
        .orderby(mode.name)
        .run(as_dict=True)
    )


def get_sections():
    section = frappe.qb.DocType("Super Sub Category")
    child = frappe.qb.DocType("Super Sub Category Child")
    return (
        frappe.qb.from_(section)
        .left_join(child)
        .on((child.ssc_name == section.name) & (child.parenttype == "Sub Category"))
        .select(section.name, section.company, Max(child.parent).as_("parent"))
        .groupby(section.name, section.company)
        .orderby(section.name)
        .run(as_dict=True)
    )


def get_staff(outlet):
    waiter = frappe.qb.DocType("Waiter Profile")
    user = frappe.qb.DocType("User")
    table = frappe.qb.DocType("Assigned Tables")
    return (
        frappe.qb.from_(waiter)
        .left_join(user)
        .on(user.name == waiter.waiter)
        .left_join(table)
        .on(table.parent == waiter.name)
        .select(
            waiter.name,
            waiter.pos_profile,
            user.full_name,
            Count(table.name).as_("tables"),
        )
        .where(waiter.outlet == outlet)
        .groupby(waiter.name, waiter.pos_profile, user.full_name)
        .orderby(waiter.name)
        .run(as_dict=True)
    )


def get_menu_items(outlet):
    """Every dish on a restaurant's menu, in menu order."""
    menu = frappe.qb.DocType("Menu Child")
    item = frappe.qb.DocType("Sub Category Items")
    return (
        frappe.qb.from_(menu)
        .join(item)
        .on((item.parent == menu.item_category) & (item.parenttype == "Item Category"))
        .select(
            menu.item_category,
            item.item_code,
            item.item_name,
            item.display_name,
            item.rate,
            item.tax,
            item.price_list,
        )
        .where((menu.parent == outlet) & (menu.parenttype == "Restaurant names"))
        .orderby(menu.idx)
        .orderby(item.idx)
        .run(as_dict=True)
    )


def get_menu(outlet):
    rows = get_menu_items(outlet)
    sections = {}
    for link in frappe.get_all(
        "Item Category Child",
        filters={"item_category": ["in", {row.item_category for row in rows}]},
        fields=["item_category", "parent"],
        order_by="parent asc",
    ):
        sections[link.item_category] = link.parent
    return [
        {
            "item_category": row.item_category,
            "item_code": row.item_code,
            "dish": row.display_name or row.item_name,
            "rate": row.rate,
            "tax": row.tax,
            "price_list": row.price_list,
            "section": sections.get(row.item_category),
        }
        for row in rows
    ]


@frappe.whitelist(methods=["GET"])
def get_context(outlet=None):
    """Everything the /restaurant-setup page needs to draw itself. Read only."""
    check_setup_access()

    out = {
        "companies": frappe.get_all(
            "Company", fields=["name", "abbr"], order_by="name"
        ),
        "outlets": frappe.get_all(
            "Restaurant names", fields=["name", "company"], order_by="name"
        ),
        "price_lists": frappe.get_all(
            "Price List",
            filters={"selling": 1, "enabled": 1},
            pluck="name",
            order_by="name",
        ),
        "warehouses": frappe.get_all(
            "Warehouse",
            filters={"is_group": 0, "disabled": 0},
            fields=["name", "company"],
            order_by="name",
        ),
        "item_groups": frappe.get_all(
            "Item Group", filters={"is_group": 0}, pluck="name", order_by="name"
        ),
        "uoms": frappe.get_all(
            "UOM", filters={"enabled": 1}, pluck="name", order_by="name"
        ),
        "needs_device": bool(fiscal_device_field()),
        "devices": frappe.get_all("Electronic Fiscal Device", pluck="name")
        if fiscal_device_field()
        else [],
        "taxes": get_tax_templates(),
        "modes": get_payment_modes(),
        "sections": get_sections(),
        "subs": frappe.get_all(
            "Sub Category", fields=["name", "company"], order_by="name"
        ),
    }
    if outlet:
        doc = frappe.get_doc("Restaurant names", outlet)
        floors = frappe.get_all(
            "Floor Plan",
            filters={"outlet_name": outlet},
            pluck="name",
            order_by="creation",
        )
        for row in doc.floor:
            if row.floor_name and row.floor_name not in floors:
                floors.append(row.floor_name)
        pos = None
        if doc.get("av_pos_profile"):
            p = frappe.get_doc("POS Profile", doc.av_pos_profile)
            pos = {
                "name": p.name,
                "device": p.get("electronic_fiscal_device"),
                "max_discount": p.get("custom_maximum_allowed_discount"),
                "modes": [m.mode_of_payment for m in p.payments],
                "default": [m.mode_of_payment for m in p.payments if m.default],
            }
        out["outlet"] = {
            "name": doc.name,
            "company": doc.company,
            "food_ip": doc.food_ip,
            "bar_ip": doc.bar_ip,
            "counter_ip": doc.counter_ip,
            "estimate_ip": doc.estimate_ip,
            "store": doc.get("av_store_warehouse"),
            "prefix": doc.get("av_table_prefix"),
            "image": doc.get("av_default_image"),
            "limit": doc.get("av_stock_approval_limit"),
            "price_list": (
                [r.price_list for r in doc.allowed_price_lists if r.is_default]
                or [r.price_list for r in doc.allowed_price_lists]
                or [None]
            )[0],
            "floors": [
                {"name": f, "tables": frappe.db.count("Floor Tables", {"parent": f})}
                for f in floors
            ],
            "pos": pos,
            "profiles": frappe.get_all(
                "POS Profile",
                filters={"company": doc.company, "disabled": 0},
                pluck="name",
                order_by="name",
            ),
            "staff": get_staff(outlet),
            "menu": get_menu(outlet),
        }
    return out


@frappe.whitelist(methods=["POST"])
def save_restaurant(payload):
    """Create or update a restaurant with its floors and tables. All or nothing."""
    check_setup_access()

    p = json.loads(payload or "{}")
    created = []

    if p.get("outlet"):
        doc = frappe.get_doc("Restaurant names", p.get("outlet"))
    else:
        name = (p.get("name") or "").strip()
        if not name or not p.get("company"):
            frappe.throw("Restaurant name and company are required.")
        if frappe.db.exists("Restaurant names", name):
            frappe.throw(
                "A restaurant called "
                + name
                + " already exists. Choose it from the list instead."
            )
        doc = frappe.new_doc("Restaurant names")
        doc.restaurant_name = name
        doc.company = p.get("company")
        doc.naming_series = "ACC-SINV-.YYYY.-"
        created.append("Restaurant " + name)

    store = p.get("store") or doc.get("av_store_warehouse")
    if not store:
        frappe.throw("Choose the store room this restaurant takes stock from.")
    if frappe.db.get_value("Warehouse", store, "company") != doc.company:
        frappe.throw("Store room " + store + " does not belong to " + doc.company + ".")
    doc.av_store_warehouse = store
    prefix = (p.get("prefix") or doc.get("av_table_prefix") or "").strip().upper()
    if not prefix:
        frappe.throw("A short table prefix is required, for example PC.")
    doc.av_table_prefix = prefix
    if "limit" in p:
        doc.av_stock_approval_limit = flt(p.get("limit"))
    if p.get("image"):
        doc.av_default_image = p.get("image")
    for f in ["food_ip", "bar_ip", "counter_ip", "estimate_ip"]:
        if f in p:
            doc.set(f, (p.get(f) or "").strip())
    if p.get("price_list"):
        found = False
        for r in doc.allowed_price_lists:
            r.is_default = 1 if r.price_list == p.get("price_list") else 0
            found = found or r.price_list == p.get("price_list")
        if not found:
            doc.append(
                "allowed_price_lists",
                {"price_list": p.get("price_list"), "is_default": 1},
            )
    if not doc.allowed_price_lists:
        frappe.throw("Choose a price list.")
    doc.save(ignore_permissions=True)

    for f in p.get("floors") or []:
        label = (f.get("name") or "").strip()
        count = cint(f.get("tables"))
        if not label:
            continue
        if count < 0 or count > 200:
            frappe.throw("Tables on " + label + " must be between 0 and 200.")
        if f.get("existing"):
            fp = frappe.get_doc("Floor Plan", label)
            if fp.outlet_name and fp.outlet_name != doc.name:
                frappe.throw("Floor " + label + " belongs to " + fp.outlet_name + ".")
            fp.outlet_name = doc.name
        else:
            full = (
                label
                if not frappe.db.exists("Floor Plan", label)
                else doc.name + " - " + label
            )
            if frappe.db.exists("Floor Plan", full):
                frappe.throw("Floor " + full + " already exists.")
            fp = frappe.new_doc("Floor Plan")
            fp.floor_name = full
            fp.outlet_name = doc.name
            fp.default_price_list = p.get("price_list")
            created.append("Floor " + full)
        n = 0
        codes = []
        while len(codes) < count:
            n = n + 1
            code = prefix + "-T" + str(n)
            if frappe.db.exists("Tables", code):
                continue
            frappe.get_doc(
                {
                    "doctype": "Tables",
                    "table_name": code,
                    "tab_name": "T" + str(n),
                    "restaurant_names": doc.name,
                    "company": doc.company,
                    "category": "Table",
                    "enabled": 1,
                    "table_status": "Vacant",
                }
            ).insert(ignore_permissions=True)
            fp.append("table_list", {"table_name": code})
            codes.append(code)
        if fp.is_new() or codes or f.get("existing"):
            fp.save(ignore_permissions=True)
        if codes:
            created.append(
                str(len(codes))
                + " tables on "
                + fp.name
                + " ("
                + codes[0]
                + " to "
                + codes[-1]
                + ")"
            )
        if fp.name not in [r.floor_name for r in doc.floor]:
            doc.append("floor", {"floor_name": fp.name})
    doc.save(ignore_permissions=True)
    return {"outlet": doc.name, "created": created}


@frappe.whitelist(methods=["POST"])
def save_menu(payload):
    """Check (preview=1) or save a grid of dishes for one restaurant. All or nothing.
    Never changes the price of a dish that is not already on this restaurant's menu.
    """
    check_setup_access()

    p = json.loads(payload or "{}")
    outlet = frappe.get_doc("Restaurant names", p.get("outlet"))
    company = outlet.company
    abbr = frappe.db.get_value("Company", company, "abbr")
    price_list = p.get("price_list")
    if price_list not in [r.price_list for r in outlet.allowed_price_lists]:
        frappe.throw(
            "Price list " + str(price_list) + " is not allowed for " + outlet.name + "."
        )
    tax = p.get("tax") or None
    tax_rate = 0
    if tax:
        if frappe.db.get_value("Item Tax Template", tax, "company") != company:
            frappe.throw("Tax template " + tax + " does not belong to " + company + ".")
        tax_rate = sum(
            [
                flt(x)
                for x in frappe.get_all(
                    "Item Tax Template Detail",
                    filters={"parent": tax},
                    pluck="tax_rate",
                )
            ]
        )

    menu_rows = get_menu_items(outlet.name)
    on_menu = {}
    for r in menu_rows:
        for k in [r.item_code, r.item_name, r.display_name]:
            if k and k.lower() not in on_menu:
                on_menu[k.lower()] = r

    def split_price(price, rate):
        gross = flt(price)
        if p.get("inclusive") and rate:
            net = flt(gross / (1 + rate / 100.0), 5)
            return {"net": net, "tax": flt(gross - net, 5)}
        return {"net": gross, "tax": flt(gross * rate / 100.0, 5)}

    def item_rate(code):
        names = frappe.get_all(
            "Item Tax",
            filters={"parent": code, "parenttype": "Item"},
            pluck="item_tax_template",
        )
        names = [
            n
            for n in names
            if frappe.db.get_value("Item Tax Template", n, "company") == company
        ]
        if not names:
            return 0
        return sum(
            [
                flt(x)
                for x in frappe.get_all(
                    "Item Tax Template Detail",
                    filters={"parent": names[0]},
                    pluck="tax_rate",
                )
            ]
        )

    def others(category):
        return [
            x
            for x in frappe.get_all(
                "Menu Child",
                filters={"item_category": category, "parenttype": "Restaurant names"},
                pluck="parent",
            )
            if x != outlet.name
        ]

    plan = []
    seen = []
    new_ingredients = []
    for row in p.get("rows") or []:
        dish = " ".join((row.get("dish") or "").split())
        if not dish:
            continue
        e = []
        w = []
        a = {
            "dish": dish,
            "action": "new",
            "code": dish,
            "category": dish,
            "errors": e,
            "warnings": w,
        }
        if dish.lower() in seen:
            e.append("Listed twice")
        seen.append(dish.lower())
        if "<" in dish or ">" in dish or len(dish) > 100:
            e.append("Name is too long or has < or >")
        price = row.get("price")
        if price in (None, "") or flt(price) < 0:
            e.append("Price is missing")
        hit = on_menu.get(dish.lower())
        exists = frappe.db.exists("Item", dish)
        if hit:
            a["action"] = "update"
            a["code"] = hit.item_code
            a["category"] = hit.item_category
            same = [
                r
                for r in menu_rows
                if r.item_code == hit.item_code and r.price_list == price_list
            ]
            a["old_price"] = (
                flt(
                    flt(same[0].rate) + (flt(same[0].tax) if p.get("inclusive") else 0),
                    2,
                )
                if same
                else None
            )
            used = others(hit.item_category)
            if used and a["old_price"] != flt(price, 2):
                w.append("New price also applies to " + ", ".join(used))
        elif exists:
            parents = frappe.get_all(
                "Sub Category Items",
                filters={"item_code": exists, "parenttype": "Item Category"},
                pluck="parent",
            )
            cat = frappe.db.get_value(
                "Item Category", {"name": ["in", parents], "company": company}, "name"
            )
            owner = frappe.get_all(
                "Item Default",
                filters={"parent": exists, "parenttype": "Item"},
                pluck="company",
            )
            same_company = not owner or company in owner
            a["can_share"] = 1 if cat and same_company and others(cat) else 0
            if a["can_share"] and row.get("mode") != "separate":
                a["action"] = "share"
                a["code"] = exists
                a["category"] = cat
                w.append("Uses the existing dish and keeps its current price")
            else:
                a["action"] = "separate"
                a["code"] = dish + " - " + outlet.name
                w.append("Name is used elsewhere, so it is saved as " + a["code"])
                if frappe.db.exists("Item", a["code"]):
                    e.append(a["code"] + " already exists")
        if a["action"] in ("new", "separate"):
            a["category"] = a["code"]
            if frappe.db.exists("Item Category", a["category"]):
                a["category"] = dish + " - " + outlet.name
                if frappe.db.exists("Item Category", a["category"]):
                    e.append("Item Category " + a["category"] + " already exists")
            if not (row.get("section") or "").strip():
                e.append("Section is missing")
            if not flt(row.get("cost")) and not row.get("recipe"):
                w.append(
                    "No cost or recipe: stock value and profit will be wrong, and sales may be blocked"
                )
        for ing in row.get("recipe") or []:
            nm = (ing.get("item") or "").strip()
            if not nm or flt(ing.get("qty")) <= 0:
                e.append("Each ingredient needs a name and a quantity")
            elif nm.lower() in (dish.lower(), a["code"].lower()):
                e.append("A dish can't be its own ingredient")
            elif not frappe.db.exists("Item", nm):
                if not ing.get("uom") or flt(ing.get("cost")) <= 0:
                    e.append("New ingredient " + nm + " needs a unit and a cost")
                elif nm.lower() not in new_ingredients:
                    new_ingredients.append(nm.lower())
            elif (
                ing.get("uom")
                and ing.get("uom") != frappe.db.get_value("Item", nm, "stock_uom")
                and not frappe.db.exists(
                    "UOM Conversion Detail",
                    {"parent": nm, "parenttype": "Item", "uom": ing.get("uom")},
                )
            ):
                e.append(nm + " has no conversion for " + ing.get("uom"))
        if row.get("recipe") and a["action"] == "share":
            e.append("Change the recipe on the restaurant that owns this dish")
        plan.append({"row": row, "a": a})

    if not plan:
        frappe.throw("Add at least one dish.")
    bad = [
        x["a"]["dish"] + ": " + "; ".join(x["a"]["errors"])
        for x in plan
        if x["a"]["errors"]
    ]

    if p.get("preview"):
        return {
            "rows": [x["a"] for x in plan],
            "errors": len(bad),
            "new_ingredients": len(new_ingredients),
        }
    else:
        if bad:
            frappe.throw(
                "Nothing was saved.<br>"
                + "<br>".join([frappe.utils.escape_html(b) for b in bad])
            )
        if [x for x in plan if x["a"]["action"] in ("new", "separate")] and not p.get(
            "item_group"
        ):
            frappe.throw("Choose an item group for new dishes.")
        fallback = (
            outlet.get("av_default_image")
            or "/assets/frappe/images/ui-states/empty.png"
        )

        def ensure_ingredient(ing):
            nm = ing.get("item").strip()
            real = frappe.db.exists("Item", nm)
            if real:
                return real
            frappe.get_doc(
                {
                    "doctype": "Item",
                    "item_code": nm,
                    "item_name": nm,
                    "item_group": p.get("raw_group") or "Raw Material",
                    "stock_uom": ing.get("uom"),
                    "is_stock_item": 1,
                    "is_sales_item": 0,
                    "is_purchase_item": 1,
                    "valuation_rate": flt(ing.get("cost")),
                    "item_defaults": [
                        {
                            "company": company,
                            "default_warehouse": outlet.av_store_warehouse,
                        }
                    ],
                }
            ).insert(ignore_permissions=True)
            return nm

        def scoped(doctype, label):
            # a section, sub category or category name belongs to one company
            owner = frappe.db.get_value(doctype, label, "company")
            return label if not owner or owner == company else label + " - " + abbr

        def link_child(doctype, name, table, field, value):
            d = frappe.get_doc(doctype, name)
            if value not in [c.get(field) for c in d.get(table)]:
                d.append(table, {field: value})
                d.save(ignore_permissions=True)

        def ensure_section(row, image):
            section = scoped("Super Sub Category", row.get("section").strip())
            if not frappe.db.exists("Super Sub Category", section):
                frappe.get_doc(
                    {
                        "doctype": "Super Sub Category",
                        "ssc_name": section,
                        "company": company,
                        "image": image,
                        "todisplay": 1,
                        "mobile_display": 1,
                    }
                ).insert(ignore_permissions=True)
            if not frappe.db.exists(
                "Super Sub Category Child",
                {"ssc_name": section, "parenttype": "Sub Category"},
            ):
                kind = "Bar" if row.get("type") == "Bar" else "Food"
                sub = scoped(
                    "Sub Category", (row.get("parent") or row.get("section")).strip()
                )
                if not frappe.db.exists("Sub Category", sub):
                    frappe.get_doc(
                        {
                            "doctype": "Sub Category",
                            "sub_category_name": sub,
                            "company": company,
                            "image": image,
                            "todisplay": 1,
                            "mobile_display": 1,
                        }
                    ).insert(ignore_permissions=True)
                link_child("Sub Category", sub, "ssc", "ssc_name", section)
                if not frappe.db.exists(
                    "Sub Category Child",
                    {"sub_category": sub, "parenttype": "Category"},
                ):
                    cat = frappe.db.get_value(
                        "Category",
                        {"company": company, "type": kind, "todisplay": 1},
                        "name",
                        order_by="creation",
                    )
                    if not cat:
                        cat = (
                            kind
                            if not frappe.db.exists("Category", kind)
                            else kind + " - " + abbr
                        )
                        frappe.get_doc(
                            {
                                "doctype": "Category",
                                "category_name": cat,
                                "company": company,
                                "type": kind,
                                "todisplay": 1,
                                "mobile_display": 1,
                            }
                        ).insert(ignore_permissions=True)
                    link_child("Category", cat, "sub_category", "sub_category", sub)
            return section

        def set_price(code, uom, net):
            old = frappe.get_all(
                "Item Price",
                filters={
                    "item_code": code,
                    "price_list": price_list,
                    "selling": 1,
                    "customer": ["is", "not set"],
                },
                pluck="name",
                order_by="modified desc",
                limit=1,
            )
            if old:
                ip = frappe.get_doc("Item Price", old[0])
                if flt(ip.price_list_rate) != net:
                    ip.price_list_rate = net
                    ip.save(ignore_permissions=True)
                return ip.name
            return (
                frappe.get_doc(
                    {
                        "doctype": "Item Price",
                        "item_code": code,
                        "price_list": price_list,
                        "uom": uom,
                        "price_list_rate": net,
                    }
                )
                .insert(ignore_permissions=True)
                .name
            )

        def make_bom(code, uom, recipe):
            lines = []
            for ing in recipe:
                nm = ensure_ingredient(ing)
                lines.append(
                    {
                        "item_code": nm,
                        "qty": flt(ing.get("qty")),
                        "uom": ing.get("uom")
                        or frappe.db.get_value("Item", nm, "stock_uom"),
                    }
                )
            b = frappe.get_doc(
                {
                    "doctype": "BOM",
                    "item": code,
                    "company": company,
                    "quantity": 1,
                    "uom": uom,
                    "is_active": 1,
                    "is_default": 1,
                    "rm_cost_as_per": "Valuation Rate",
                    "with_operations": 0,
                    "items": lines,
                }
            )
            b.insert(ignore_permissions=True)
            b.flags.ignore_permissions = True
            b.submit()
            return b

        done = {"new": 0, "update": 0, "share": 0, "separate": 0, "recipes": 0}
        for x in plan:
            row = x["row"]
            a = x["a"]
            done[a["action"]] = done[a["action"]] + 1
            image = row.get("image") or fallback
            if a["action"] in ("new", "separate"):
                uom = p.get("uom") or "Nos"
                item = frappe.get_doc(
                    {
                        "doctype": "Item",
                        "item_code": a["code"],
                        "item_name": a["dish"],
                        "description": a["dish"],
                        "item_group": p.get("item_group"),
                        "stock_uom": uom,
                        "is_stock_item": 1,
                        "is_sales_item": 1,
                        "is_purchase_item": 0,
                        "is_food_item": 1,
                        "is_food_recipe": 1,
                        "is_bom_recipe": 1 if row.get("recipe") else 0,
                        "image": row.get("image"),
                        "valuation_rate": flt(row.get("cost")),
                        "taxes": [{"item_tax_template": tax}] if tax else [],
                        "item_defaults": [
                            {
                                "company": company,
                                "default_warehouse": outlet.av_store_warehouse,
                            }
                        ],
                    }
                )
                item.insert(ignore_permissions=True)
                rate = tax_rate
            else:
                uom = frappe.db.get_value("Item", a["code"], "stock_uom")
                rate = item_rate(a["code"])
            if row.get("recipe"):
                bom = make_bom(a["code"], uom, row.get("recipe"))
                done["recipes"] = done["recipes"] + 1
                it = frappe.get_doc("Item", a["code"])
                it.is_bom_recipe = 1
                it.is_food_recipe = 1
                if not flt(it.valuation_rate):
                    it.valuation_rate = flt(bom.total_cost)
                it.save(ignore_permissions=True)
            if a["action"] != "share":
                amt = split_price(row.get("price"), rate)
                line = {
                    "item_code": a["code"],
                    "item_name": a["dish"],
                    "display_name": a["dish"],
                    "rate": amt["net"],
                    "tax": amt["tax"],
                    "price_list": price_list,
                    "item_price": set_price(a["code"], uom, amt["net"]),
                    "todisplay": 1,
                    "mobile_display": 1,
                    "company": company,
                    "parent_name": a["category"],
                }
                if a["action"] == "update":
                    ic = frappe.get_doc("Item Category", a["category"])
                    mine = [
                        c
                        for c in ic.get("items")
                        if c.item_code == a["code"] and c.price_list == price_list
                    ]
                    if mine:
                        mine[0].rate = line["rate"]
                        mine[0].tax = line["tax"]
                        mine[0].item_price = line["item_price"]
                    else:
                        ic.append("items", line)
                    ic.save(ignore_permissions=True)
                else:
                    frappe.get_doc(
                        {
                            "doctype": "Item Category",
                            "item_category_name": a["category"],
                            "company": company,
                            "image": image,
                            "todisplay": 1,
                            "mobile_display": 1,
                            "items": [line],
                        }
                    ).insert(ignore_permissions=True)
                    link_child(
                        "Super Sub Category",
                        ensure_section(row, image),
                        "item_category",
                        "item_category",
                        a["category"],
                    )
            if a["category"] not in [m.item_category for m in outlet.menu]:
                outlet.append("menu", {"item_category": a["category"]})
        outlet.save(ignore_permissions=True)
        return {"saved": len(plan), "done": done}


@frappe.whitelist(methods=["POST"])
def save_pos(payload):
    """Create or update the restaurant's POS Profile."""
    check_setup_access()

    p = json.loads(payload or "{}")
    outlet = frappe.get_doc("Restaurant names", p.get("outlet"))
    company = frappe.get_doc("Company", outlet.company)
    modes = p.get("modes") or []
    if not modes:
        frappe.throw("Choose at least one payment method.")
    if fiscal_device_field() and not p.get("device"):
        frappe.throw("Choose the fiscal device. The POS Profile needs one.")
    if not outlet.get("av_store_warehouse"):
        frappe.throw("Set the store room in step 1 first.")
    default = p.get("default") if p.get("default") in modes else modes[0]

    if p.get("use_profile"):
        if (
            frappe.db.get_value("POS Profile", p.get("use_profile"), "company")
            != company.name
        ):
            frappe.throw("That POS Profile belongs to another company.")
        doc = frappe.get_doc("POS Profile", p.get("use_profile"))
    elif outlet.get("av_pos_profile"):
        doc = frappe.get_doc("POS Profile", outlet.av_pos_profile)
    else:
        name = outlet.name + " POS"
        if frappe.db.exists("POS Profile", name):
            frappe.throw(
                "POS Profile "
                + name
                + " already exists. Choose it under Use existing profile."
            )
        if not company.write_off_account or not company.cost_center:
            frappe.throw(
                "Set a write off account and cost center on company "
                + company.name
                + " first."
            )
        doc = frappe.new_doc("POS Profile")
        doc.set("__newname", name)
        doc.name = name
        doc.company = company.name
        doc.currency = company.default_currency
        doc.warehouse = outlet.av_store_warehouse
        doc.write_off_account = company.write_off_account
        doc.write_off_cost_center = company.cost_center
        doc.cost_center = company.cost_center
        doc.write_off_limit = 1
        doc.selling_price_list = (
            [r.price_list for r in outlet.allowed_price_lists if r.is_default] or [None]
        )[0]
        # print formats and walk-in customer follow the company's latest profile
        like = frappe.get_all(
            "POS Profile",
            filters={"company": company.name, "disabled": 0},
            pluck="name",
            order_by="modified desc",
            limit=1,
        )
        if like:
            src = frappe.get_doc("POS Profile", like[0])
            for f in [
                "customer",
                "print_format",
                "provisional_print_format",
                "letter_head",
                "apply_discount_on",
                "account_for_change_amount",
                "default_served_warehouse",
                "reserved_warehouse",
                "default_scrap_warehouse",
                "default_room_warehouse",
            ]:
                if src.get(f):
                    doc.set(f, src.get(f))
    old = {}
    for m in doc.payments:
        old[m.mode_of_payment] = m.allow_in_returns
    doc.set("payments", [])
    for m in modes:
        doc.append(
            "payments",
            {
                "mode_of_payment": m,
                "default": 1 if m == default else 0,
                "allow_in_returns": old.get(m) or 0,
            },
        )
    if fiscal_device_field():
        doc.electronic_fiscal_device = p.get("device")
    doc.custom_maximum_allowed_discount = flt(p.get("max_discount"))
    doc.save(ignore_permissions=True)
    if outlet.get("av_pos_profile") != doc.name:
        outlet.av_pos_profile = doc.name
        outlet.save(ignore_permissions=True)
    return {"profile": doc.name}


@frappe.whitelist(methods=["POST"])
def save_team(payload):
    """Create staff logins, waiter profiles and table assignments. All or nothing."""
    check_setup_access()

    p = json.loads(payload or "{}")
    outlet = frappe.get_doc("Restaurant names", p.get("outlet"))
    shared = outlet.get("av_pos_profile")
    if not shared:
        frappe.throw("Set up payments first. Staff need a POS Profile.")
    role_map = {
        "Waiter": ["Waiter"],
        "Cashier": ["Sajha Front"],
        "Manager": ["Sajha Front", "Stock Manager"],
    }
    floors = frappe.get_all(
        "Floor Plan", filters={"outlet_name": outlet.name}, pluck="name"
    )
    out = []

    def allow_user(profile, email):
        d = frappe.get_doc("POS Profile", profile)
        if email in [u.user for u in d.applicable_for_users]:
            return
        defaults = frappe.get_all(
            "POS Profile User",
            filters={"user": email, "default": 1, "parent": ["!=", profile]},
            pluck="parent",
        )
        taken = defaults and frappe.db.exists(
            "POS Profile",
            {"name": ["in", defaults], "company": outlet.company, "disabled": 0},
        )
        d.append("applicable_for_users", {"user": email, "default": 0 if taken else 1})
        d.save(ignore_permissions=True)

    for x in p.get("people") or []:
        email = (x.get("email") or "").strip().lower()
        first = (x.get("first_name") or "").strip()
        kind = x.get("role")
        if not email and not first:
            continue
        if not email or not first:
            frappe.throw("Each person needs a name and an email.")
        if kind not in role_map:
            frappe.throw("Choose a role for " + first + ".")
        if frappe.db.exists("User", email):
            u = frappe.get_doc("User", email)
            if not u.enabled:
                frappe.throw(email + " is a disabled login. Enable it first.")
            note = "existing login"
        else:
            u = frappe.get_doc(
                {
                    "doctype": "User",
                    "email": email,
                    "first_name": first,
                    "last_name": (x.get("last_name") or "").strip(),
                    "company": outlet.company,
                    "user_type": "System User",
                    "send_welcome_email": 1 if p.get("invite") else 0,
                }
            )
            note = "new login"
        have = [r.role for r in u.roles]
        missing = [r for r in role_map[kind] if r not in have]
        for r in missing:
            u.append("roles", {"role": r})
        if u.is_new():
            u.insert(ignore_permissions=True)
        elif missing:
            u.save(ignore_permissions=True)

        profile = shared
        if p.get("separate") and kind != "Manager":
            profile = outlet.name + " - " + email
            if not frappe.db.exists("POS Profile", profile):
                c = frappe.copy_doc(frappe.get_doc("POS Profile", shared))
                c.set("applicable_for_users", [])
                c.set("__newname", profile)
                c.name = profile
                c.append("applicable_for_users", {"user": email, "default": 0})
                c.insert(ignore_permissions=True)
        allow_user(profile, email)

        tables = []
        if kind != "Manager":
            pick = [f for f in x.get("floors", floors) if f in floors]
            if floors and not pick:
                frappe.throw("Choose at least one floor for " + first + ".")
            for f in pick:
                for t in frappe.get_all(
                    "Floor Tables",
                    filters={"parent": f},
                    pluck="table_name",
                    order_by="idx",
                ):
                    if t not in tables:
                        tables.append(t)
            if frappe.db.exists("Waiter Profile", email):
                wp = frappe.get_doc("Waiter Profile", email)
                if wp.outlet != outlet.name:
                    frappe.throw(
                        email
                        + " already works at "
                        + wp.outlet
                        + ". Use another login or change that Waiter Profile."
                    )
            else:
                wp = frappe.new_doc("Waiter Profile")
                wp.waiter = email
            wp.company = outlet.company
            wp.outlet = outlet.name
            wp.pos_profile = profile
            wp.set("tables", [])
            for t in tables:
                wp.append("tables", {"table_name": t})
            wp.save(ignore_permissions=True)
        out.append(
            first
            + " ("
            + kind
            + "): "
            + note
            + (", " + str(len(tables)) + " tables" if kind != "Manager" else "")
        )
    if not out:
        frappe.throw("Add at least one person.")
    return {"people": out}
