import json

import frappe
from frappe.tests.utils import FrappeTestCase

from av_sajha_menu import restaurant_setup, restaurant_stock
from av_sajha_menu.av_sajha_menu.report.daily_sales_by_sub_category import (
    daily_sales_by_sub_category,
)
from av_sajha_menu.restaurant_pages import PAGES, ensure_restaurant_pages

OUTLET = "_AV Test Restaurant"
OTHER = "_AV Test Second Restaurant"


def post(method, **payload):
    return method(json.dumps(payload))


class TestRestaurantPages(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        frappe.db.savepoint("restaurant_test")
        self.company = frappe.get_all(
            "Company",
            filters={"write_off_account": ["is", "set"]},
            pluck="name",
            limit=1,
        )[0]
        self.store = frappe.get_all(
            "Warehouse",
            filters={
                "company": self.company,
                "is_group": 0,
                "warehouse_name": "Stores",
            },
            pluck="name",
        )[0]
        self.price_list = frappe.get_all(
            "Price List", filters={"selling": 1, "enabled": 1}, pluck="name", limit=1
        )[0]
        self.group = frappe.get_all(
            "Item Group", filters={"is_group": 0}, pluck="name", limit=1
        )[0]
        self.restaurant(OUTLET, "AVT", limit=1000)

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.db.rollback(save_point="restaurant_test")

    def restaurant(self, name, prefix, **extra):
        return post(
            restaurant_setup.save_restaurant,
            name=name,
            company=self.company,
            store=self.store,
            price_list=self.price_list,
            prefix=prefix,
            floors=[{"name": f"{name} floor", "tables": 2}],
            **extra,
        )

    def menu(self, *rows, outlet=OUTLET, **extra):
        return post(
            restaurant_setup.save_menu,
            outlet=outlet,
            price_list=self.price_list,
            item_group=self.group,
            uom="Nos",
            rows=[{"section": "_AV Mains", "cost": 10, **row} for row in rows],
            **extra,
        )

    def stock(self, action, *rows, **extra):
        return post(
            restaurant_stock.save_stock,
            outlet=OUTLET,
            action=action,
            rows=list(rows),
            raw_group=self.group,
            **extra,
        )

    def user(self, email, *roles):
        if not frappe.db.exists("User", email):
            frappe.get_doc(
                {
                    "doctype": "User",
                    "email": email,
                    "first_name": email.split("@")[0],
                    "send_welcome_email": 0,
                    "roles": [{"role": role} for role in roles],
                }
            ).insert()
        return email

    def test_pages_and_fields_are_created_once(self):
        for route in PAGES:
            page = frappe.get_doc("Web Page", {"route": route})
            page.css = "/* edited */"
            page.save()
        ensure_restaurant_pages()
        for route in PAGES:
            self.assertEqual(
                frappe.db.get_value("Web Page", {"route": route}, "css"),
                "/* edited */",
            )
        self.assertTrue(
            frappe.get_meta("Restaurant names").has_field("av_store_warehouse")
        )

    def test_restaurant_adds_tables_without_reusing_codes(self):
        post(
            restaurant_setup.save_restaurant,
            outlet=OUTLET,
            floors=[{"name": f"{OUTLET} floor", "tables": 1, "existing": True}],
        )
        tables = frappe.get_all(
            "Floor Tables", {"parent": f"{OUTLET} floor"}, pluck="table_name"
        )
        self.assertCountEqual(tables, ["AVT-T1", "AVT-T2", "AVT-T3"])

    def test_menu_preview_saves_nothing(self):
        result = self.menu({"dish": "_AV Rice", "price": 100}, preview=True)
        self.assertEqual(result["errors"], 0)
        self.assertFalse(frappe.db.exists("Item", "_AV Rice"))

    def test_menu_builds_the_chain_price_and_recipe(self):
        self.menu(
            {
                "dish": "_AV Rice",
                "price": 100,
                "recipe": [{"item": "_AV Grain", "qty": 0.5, "uom": "Kg", "cost": 40}],
            }
        )
        context = restaurant_setup.get_context(OUTLET)["outlet"]
        self.assertEqual(context["menu"][0]["dish"], "_AV Rice")
        self.assertEqual(context["menu"][0]["section"], "_AV Mains")
        self.assertEqual(
            frappe.db.get_value(
                "Item Price", {"item_code": "_AV Rice"}, "price_list_rate"
            ),
            100,
        )
        bom = frappe.get_doc("BOM", {"item": "_AV Rice"})
        self.assertEqual((bom.docstatus, bom.total_cost), (1, 20))

    def test_second_restaurant_shares_a_dish_at_its_price(self):
        self.menu({"dish": "_AV Rice", "price": 100})
        self.restaurant(OTHER, "AVO")
        self.menu({"dish": "_AV Rice", "price": 150}, outlet=OTHER)
        prices = frappe.get_all(
            "Item Price", {"item_code": "_AV Rice"}, pluck="price_list_rate"
        )
        self.assertEqual(prices, [100])
        self.menu({"dish": "_AV Soup", "price": 50})
        self.menu({"dish": "_AV Soup", "price": 70, "mode": "separate"}, outlet=OTHER)
        self.assertTrue(frappe.db.exists("Item", f"_AV Soup - {OTHER}"))

    def test_payments_and_team(self):
        modes = frappe.get_all(
            "Mode of Payment Account",
            {"company": self.company, "default_account": ["is", "set"]},
            pluck="parent",
        )
        device = None
        if restaurant_setup.fiscal_device_field():
            device = frappe.get_all("Electronic Fiscal Device", pluck="name", limit=1)
            if not device:
                self.skipTest("This site needs a fiscal device")
        profile = post(
            restaurant_setup.save_pos,
            outlet=OUTLET,
            modes=modes[:1],
            device=device and device[0],
        )["profile"]
        person = {"first_name": "Test", "role": "Waiter"}
        with self.assertRaises(frappe.ValidationError):
            post(
                restaurant_setup.save_team,
                outlet=OUTLET,
                people=[{**person, "email": "av-none@example.com", "floors": []}],
            )
        post(
            restaurant_setup.save_team,
            outlet=OUTLET,
            separate=True,
            people=[
                {
                    **person,
                    "email": "av-waiter@example.com",
                    "floors": [f"{OUTLET} floor"],
                }
            ],
        )
        waiter = frappe.get_doc("Waiter Profile", "av-waiter@example.com")
        self.assertEqual(len(waiter.tables), 2)
        self.assertNotEqual(waiter.pos_profile, profile)

    def test_setup_needs_a_system_manager(self):
        frappe.set_user(self.user("av-stock@example.com", "Stock User"))
        with self.assertRaises(frappe.PermissionError):
            restaurant_setup.get_context()

    def test_cash_purchase_with_a_fractional_total(self):
        mode = frappe.get_all(
            "Mode of Payment Account",
            {"company": self.company, "default_account": ["is", "set"]},
            pluck="parent",
        )[0]
        result = self.stock(
            "bought",
            {"item": "_AV Grain", "qty": 1.333, "uom": "Kg", "rate": 333.33},
            supplier="_AV Market",
            mode=mode,
        )
        invoice = frappe.get_doc("Purchase Invoice", result["name"])
        self.assertEqual((invoice.docstatus, invoice.outstanding_amount), (1, 0))
        self.assertEqual(invoice.av_outlet, OUTLET)

    def test_found_cost_is_per_chosen_unit(self):
        self.stock(
            "bought",
            {"item": "_AV Grain", "qty": 1, "uom": "Kg", "rate": 30},
            supplier="_AV Market",
        )
        item = frappe.get_doc("Item", "_AV Grain")
        item.append("uoms", {"uom": "Box", "conversion_factor": 25})
        item.save()
        result = self.stock(
            "found",
            {"item": "_AV Grain", "qty": 1, "uom": "Box", "rate": 750},
            reason="Other",
        )
        entry = frappe.get_doc("Stock Entry", result["name"])
        self.assertEqual(entry.value_difference, 750)

    def test_stock_limit_holds_a_draft_for_a_manager(self):
        self.stock(
            "bought",
            {"item": "_AV Grain", "qty": 100, "uom": "Kg", "rate": 30},
            supplier="_AV Market",
        )
        frappe.set_user(self.user("av-stock@example.com", "Stock User"))
        row = {"item": "_AV Grain", "qty": 50}
        self.assertTrue(self.stock("lost", row, reason="Spoiled")["draft"])
        self.assertFalse(
            self.stock("lost", {**row, "qty": 1}, reason="Spoiled")["draft"]
        )

    def test_company_user_permission_hides_other_restaurants(self):
        user = self.user("av-stock@example.com", "Stock User")
        other = frappe.get_doc(
            {
                "doctype": "Company",
                "company_name": "_AV Other Company",
                "abbr": "_AVO",
                "default_currency": frappe.db.get_value(
                    "Company", self.company, "default_currency"
                ),
                "country": frappe.db.get_value("Company", self.company, "country"),
            }
        ).insert()
        frappe.get_doc(
            {
                "doctype": "User Permission",
                "user": user,
                "allow": "Company",
                "for_value": other.name,
            }
        ).insert()
        frappe.set_user(user)
        self.assertEqual(restaurant_stock.lookup("init")["outlets"], [])
        with self.assertRaises(frappe.PermissionError):
            restaurant_stock.lookup("recent", OUTLET)

    def test_daily_sales_grand_total_counts_each_sale_once(self):
        self.menu({"dish": "_AV Rice", "price": 100})
        customer = frappe.get_doc(
            {
                "doctype": "Customer",
                "customer_name": "_AV Guest",
                "customer_group": frappe.get_all(
                    "Customer Group", {"is_group": 0}, pluck="name", limit=1
                )[0],
            }
        ).insert()
        invoice = frappe.get_doc(
            {
                "doctype": "Sales Invoice",
                "customer": customer.name,
                "company": self.company,
                "items": [{"item_code": "_AV Rice", "qty": 2, "rate": 100}],
            }
        ).insert()
        invoice.submit()
        for level in ("Category Level", "Super Sub Category Level", "Item Level"):
            _, data, *_, skip_total_row = daily_sales_by_sub_category.execute(
                {
                    "company": self.company,
                    "time_span": "Today",
                    "measure": "Amount",
                    "display_level": level,
                }
            )
            sold = [row for row in data if row["item_name"] == "CATEGORY TOTAL"]
            self.assertTrue(skip_total_row)
            self.assertEqual(data[-1]["item_name"], "GRAND TOTAL")
            self.assertEqual(data[-1]["total"], sum(row["total"] for row in sold))
