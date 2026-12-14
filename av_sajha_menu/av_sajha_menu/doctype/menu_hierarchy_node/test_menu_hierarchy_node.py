from uuid import uuid4

import frappe
from frappe.desk.treeview import get_all_nodes
from frappe.tests.utils import FrappeTestCase

from av_sajha_menu.hierarchy import children, create_root, duplicate, reorder

NODE = "Menu Hierarchy Node"


class TestMenuHierarchyNode(FrappeTestCase):
    def setUp(self):
        self.company = frappe.db.get_value("Company", {"is_group": 0}, "name")
        if not self.company:
            self.skipTest("A test company is required.")
        self.root = create_root(self.company)
        self.tag = uuid4().hex[:8]

    def add_node(self, parent, label, order=0):
        return frappe.get_doc(
            {
                "doctype": NODE,
                "company": self.company,
                "parent_menu_hierarchy_node": parent,
                "sort_order": order,
                "node_title": label,
            }
        ).insert()

    def test_duplicate_sibling_names_are_rejected_after_normalization(self):
        self.add_node(self.root, f"Food {self.tag}")
        with self.assertRaises(frappe.ValidationError):
            self.add_node(self.root, f"  FOOD {self.tag}  ")

    def test_fixed_levels_and_same_level_move(self):
        first = self.add_node(self.root, f"Food {self.tag}")
        second = self.add_node(self.root, f"Drinks {self.tag}")
        branch = self.add_node(first.name, f"Hot {self.tag}")
        branch.parent_menu_hierarchy_node = second.name
        branch.save()
        self.assertEqual(branch.level, "Sub Category")
        self.assertEqual(branch.get_parent().name, second.name)
        branch.parent_menu_hierarchy_node = self.root
        with self.assertRaises(frappe.ValidationError):
            branch.save()

    def test_duplicate_is_shallow_and_reorder_changes_tree_result(self):
        first = self.add_node(self.root, f"Food {self.tag}", 1)
        self.add_node(first.name, f"Hot {self.tag}")
        second = duplicate(first.name, self.root, f"Drinks {self.tag}")
        self.assertFalse(children(parent=second))
        reorder(second, "up")
        visible = [row["value"] for row in children(parent=self.root)]
        self.assertLess(visible.index(second), visible.index(first))
        with self.assertRaises(frappe.ValidationError):
            frappe.delete_doc(NODE, first.name)

    def test_expand_all_with_company_filter(self):
        category = self.add_node(self.root, f"Food {self.tag}")
        branch = self.add_node(category.name, f"Hot {self.tag}")

        result = get_all_nodes(
            doctype=NODE,
            label=self.company,
            parent="Companies",
            tree_method="av_sajha_menu.hierarchy.children",
            company=self.company,
            is_root=True,
        )
        expanded = {
            row["parent"]: {node["value"] for node in row["data"]} for row in result
        }
        self.assertEqual(expanded[self.company], {self.root})
        self.assertIn(category.name, expanded[self.root])
        self.assertIn(branch.name, expanded[category.name])
