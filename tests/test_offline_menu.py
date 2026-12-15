import importlib
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch


def load_menu():
    frappe = ModuleType("frappe")
    frappe._ = lambda value: value
    frappe.conf = {}
    frappe.get_all = Mock()
    frappe.DoesNotExistError = LookupError
    frappe.whitelist = lambda **kwargs: lambda fn: fn
    frappe.throw = Mock(side_effect=LookupError)
    page_renderer = ModuleType("frappe.website.page_renderers.base_renderer")
    page_renderer.BaseRenderer = type("BaseRenderer", (), {})
    controller_path = (
        "av_sajha_menu.av_sajha_menu.doctype.menu_hierarchy_node.menu_hierarchy_node"
    )
    controller = ModuleType(controller_path)
    controller.NODE = "Menu Hierarchy Node"
    controller.LEVELS = (
        "Company", "Category", "Sub Category", "Super Sub Category", "Item Category", "Item"
    )
    with patch.dict(
        sys.modules,
        {
            "frappe": frappe,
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
        self.frappe.conf.clear()
        self.frappe.get_all.reset_mock()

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
            )

        self.frappe.conf["av_sajha_menu_public_company"] = "Cafe Rasta"
        self.frappe.get_all.return_value = [
            node("Cafe", "Company"),
            node("Food", "Category", "Cafe"),
            node("Lunch", "Sub Category", "Food"),
            node("Grill", "Super Sub Category", "Lunch"),
            node("Fish", "Item Category", "Grill"),
            node("Grilled Fish", "Item", "Fish", item="I001", image="/files/menu fish.jpg"),
            node("Specials", "Item Category", "Grill", visible=0),
            node("Hidden Dish", "Item", "Specials", item="I002"),
            node("Dessert", "Category", "Cafe"),
        ]
        result = self.menu.get_menu()
        args, kwargs = self.frappe.get_all.call_args
        self.assertEqual(args, ("Menu Hierarchy Node",))
        self.assertEqual(kwargs["filters"], {"company": "Cafe Rasta"})
        self.assertEqual(result["sections"], [{
            "title": "Food",
            "groups": [{
                "title": "Lunch / Grill / Fish",
                "items": [{"title": "Grilled Fish", "image": "/files/menu%20fish.jpg"}],
            }],
        }])
        self.assertEqual(self.frappe.get_all.call_count, 1)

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
