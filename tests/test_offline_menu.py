import importlib
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch


def load_menu():
    frappe = ModuleType("frappe")
    frappe._ = lambda value: value
    frappe.local = SimpleNamespace(site="test.local")
    frappe.get_all = Mock()
    frappe.get_app_path = lambda *parts: str(Path(*parts))
    frappe.get_doc = Mock()
    frappe.db = SimpleNamespace(get_value=Mock(), exists=Mock())
    frappe.DoesNotExistError = LookupError
    frappe.whitelist = lambda **kwargs: lambda fn: fn
    frappe.throw = Mock(side_effect=LookupError)
    utils = ModuleType("frappe.utils")
    utils.cint = lambda value: int(value or 0)
    utils.today = lambda: "2026-12-15"
    page_renderer = ModuleType("frappe.website.page_renderers.base_renderer")
    page_renderer.BaseRenderer = type("BaseRenderer", (), {})
    controller_path = (
        "av_sajha_menu.av_sajha_menu.doctype.menu_hierarchy_node.menu_hierarchy_node"
    )
    controller = ModuleType(controller_path)
    controller.NODE = "Menu Hierarchy Node"
    controller.LEVELS = (
        "Company",
        "Category",
        "Sub Category",
        "Super Sub Category",
        "Item Category",
        "Item",
    )
    with patch.dict(
        sys.modules,
        {
            "frappe": frappe,
            "frappe.utils": utils,
            "frappe.website.page_renderers.base_renderer": page_renderer,
            controller_path: controller,
        },
    ):
        module = importlib.import_module("av_sajha_menu.offline_menu")
    return module, frappe


MENU, FRAPPE = load_menu()


class OfflineMenuTest(unittest.TestCase):
    def setUp(self):
        self.menu, self.frappe = MENU, FRAPPE
        self.frappe.local.site = "test.local"
        self.frappe.get_all.reset_mock(side_effect=True)
        self.frappe.get_doc.reset_mock()
        self.frappe.db.exists.reset_mock()
        self.frappe.db.get_value.reset_mock()
        self.body = (
            self.menu.template_asset("index.html")
            .split("<body>", 1)[1]
            .rsplit("</body>", 1)[0]
        )
        self.frappe.db.get_value.return_value = SimpleNamespace(
            title="Restaurant Menu", main_section_html=self.body
        )

    def test_web_page_seed_preserves_existing_edits(self):
        self.frappe.db.exists.return_value = False
        self.menu.ensure_menu_web_page()
        config = self.frappe.get_doc.call_args.args[0]
        self.assertEqual(config["doctype"], "Web Page")
        self.assertEqual(config["route"], "restaurant-menu")
        self.assertTrue(self.menu.MenuLayout(config["main_section_html"]).is_complete())
        self.frappe.get_doc.return_value.insert.assert_called_once_with(
            ignore_permissions=True
        )
        self.frappe.db.exists.return_value = True
        self.menu.ensure_menu_web_page()
        self.frappe.get_doc.assert_called_once()

    def test_cafe_rasta_migration_adds_company_without_replacing_markup(self):
        self.frappe.local.site = "erp.caferasta.tz"
        self.frappe.db.exists.side_effect = lambda doctype, filters: (
            "Offline Menu" if doctype == "Web Page" else True
        )
        page = Mock(content_type="HTML", main_section_html=self.body)
        self.frappe.get_doc.return_value = page
        try:
            self.menu.ensure_menu_web_page()
            self.assertEqual(
                page.main_section_html.replace(
                    ' data-menu-company="CAFE RASTA LIMITED"', ""
                ),
                self.body,
            )
            page.save.assert_called_once_with(ignore_permissions=True)
            self.menu.ensure_menu_web_page()
            page.save.assert_called_once()
        finally:
            self.frappe.db.exists.side_effect = None

    def test_renderer_uses_web_page_html_and_css_and_updates_revision(self):
        template = self.menu.template_asset("index.html")
        body = template.split("<body>", 1)[1].split("</body>", 1)[0]
        page = SimpleNamespace(
            main_section_html=body + '<p class="welcome">Welcome</p>',
            insert_style=1,
            css=".welcome { color: green; }",
        )
        first, revision = self.menu.render_menu_document(page)
        self.assertIn("Welcome", first)
        self.assertIn("<style>.welcome { color: green; }</style>", first)
        self.assertIn(revision, first)
        page.css = ".welcome { color: blue; }"
        self.assertNotEqual(revision, self.menu.render_menu_document(page)[1])
        page.main_section_html = "<p>Incomplete layout</p>"
        self.assertEqual(self.menu.render_menu_document(page), (None, None))

    def test_unpublished_web_page_blocks_new_menu_downloads(self):
        self.frappe.db.get_value.return_value = None
        with self.assertRaises(LookupError):
            self.menu.get_menu()
        self.frappe.get_all.assert_not_called()

    def test_public_menu_is_opt_in(self):
        with self.assertRaises(LookupError):
            self.menu.get_menu()
        self.frappe.get_all.assert_not_called()

    def test_only_published_company_nodes_and_visible_branches_are_returned(self):
        def node(name, level, parent="", visible=1, image=None, item=None):
            return SimpleNamespace(
                name=name,
                level=level,
                parent_menu_hierarchy_node=parent,
                node_title=name,
                show_on_menu=visible,
                image=image,
                item=item,
                menu_description="Market fish" if item == "I001" else None,
                menu_price_uom=None,
            )

        self.frappe.db.get_value.return_value.main_section_html = self.body.replace(
            'id="menu-list"',
            'id="menu-list" data-menu-company="Cafe Rasta" data-menu-price-list="Cafe Selling"',
        )
        nodes = [
            node("Cafe", "Company"),
            node("Food", "Category", "Cafe"),
            node("Lunch", "Sub Category", "Food"),
            node("Grill", "Super Sub Category", "Lunch"),
            node("Fish", "Item Category", "Grill", image="/files/category.jpg"),
            node(
                "Grilled Fish",
                "Item",
                "Fish",
                item="I001",
                image="/files/menu fish.jpg",
            ),
            node("Specials", "Item Category", "Grill", visible=0),
            node("Hidden Dish", "Item", "Specials", item="I002"),
            node("Dessert", "Category", "Cafe"),
        ]
        prices = [
            SimpleNamespace(
                item_code="I001",
                uom="Nos",
                currency="TZS",
                price_list_rate=9500,
                customer="negotiated",
                supplier=None,
                batch_no=None,
                packing_unit=0,
                valid_from=None,
                valid_upto=None,
            ),
            SimpleNamespace(
                item_code="I001",
                uom="Nos",
                currency="TZS",
                price_list_rate=8000,
                customer=None,
                supplier=None,
                batch_no=None,
                packing_unit=0,
                valid_from=None,
                valid_upto=None,
            ),
        ]
        self.frappe.get_all.side_effect = [nodes, prices]
        result = self.menu.get_menu()
        args, kwargs = self.frappe.get_all.call_args_list[0]
        self.assertEqual(args, ("Menu Hierarchy Node",))
        self.assertEqual(kwargs["filters"], {"company": "Cafe Rasta"})
        self.assertEqual(
            result["sections"],
            [
                {
                    "title": "Food",
                    "items": [
                        {
                            "title": "Grilled Fish",
                            "description": "Market fish",
                            "breadcrumb": "Lunch / Grill / Fish",
                            "image": "/files/menu%20fish.jpg",
                            "fallback_image": "/files/category.jpg",
                            "price": 8000.0,
                            "currency": "TZS",
                        },
                    ],
                },
            ],
        )
        self.assertEqual(self.frappe.get_all.call_count, 2)
        self.assertEqual(
            self.frappe.get_all.call_args_list[1].kwargs["filters"]["price_list"],
            "Cafe Selling",
        )

    def test_only_local_public_photo_paths_are_exposed(self):
        for unsafe in (
            "/private/files/a.jpg",
            "/files/%2E%2E/private/files/a.jpg",
            "https://example.com/photo.jpg",
            "/files/photo.svg",
        ):
            with self.subTest(unsafe=unsafe):
                self.assertIsNone(self.menu.public_image(unsafe))


if __name__ == "__main__":
    unittest.main()
