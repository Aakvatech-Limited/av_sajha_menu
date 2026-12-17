from unittest import TestCase
from unittest.mock import patch

import frappe

from av_sajha_menu import legacy


def placement(name, title, path, parent, row, level="Item"):
    return frappe._dict(
        name=name,
        node_title=title,
        level=level,
        legacy_doctype=level,
        legacy_master=title,
        legacy_path=path,
        legacy_row=row,
        parent_menu_hierarchy_node=parent,
        sort_order=1,
    )


def projection(node, parent_key=None, **changes):
    values = {field: node.get(field) for field in legacy.IMPORT_FIELDS}
    return {**values, "parent_key": parent_key, **changes}


class LegacyImportTest(TestCase):
    def test_move_keeps_existing_placement_when_legacy_replaces_its_child_row(self):
        item = placement("ITEM", "Pasta", "old-path", "old-category", "old-row")
        parent = placement(
            "CATEGORY", "Lunch", "parent-path", "root", "parent-row", "Item Category"
        )
        entries = [
            projection(parent),
            projection(
                item, parent.legacy_path, legacy_path="new-path", legacy_row="new-row"
            ),
        ]
        matches, creates, updates, removals, _notes, issues = legacy.plan_import(
            "Cafe Rasta", "root", [item, parent], entries
        )
        self.assertEqual(matches["new-path"].name, "ITEM")
        self.assertEqual(updates, [("new-path", True)])
        self.assertFalse(creates or removals or issues)

    def test_orphan_placement_can_be_removed_without_removing_local_only_node(self):
        orphan = placement(
            "OLD", "Pasta", "old-path", "root", "old-row", "Item Category"
        )
        local = placement("LOCAL", "Soup", None, "root", None, "Item Category")
        _, _, _, removals, _, issues = legacy.plan_import(
            "Cafe Rasta", "root", [orphan, local], []
        )
        self.assertEqual([row.name for row in removals], ["OLD"])
        self.assertFalse(issues)
        local.parent_menu_hierarchy_node = orphan.name
        _, _, _, _, _, issues = legacy.plan_import(
            "Cafe Rasta", "root", [orphan, local], []
        )
        self.assertTrue(issues)

    def test_import_updates_after_publish_only_with_review_and_preview_token(self):
        root = placement("root", "Cafe Rasta", None, None, None, "Company")
        item = placement(
            "ITEM", "Pasta", "item-path", root.name, "item-row", "Category"
        )
        entries = [projection(item, node_title="Fresh Pasta")]
        state = frappe.as_json({"snapshot": "previous-publish", "retired": []})
        with (
            patch.object(legacy, "check_company"),
            patch.object(legacy, "lock_tree"),
            patch.object(legacy, "verify_legacy_schema"),
            patch.object(legacy, "collect", return_value=(entries, [], [])),
            patch.object(legacy, "load_import_rows", return_value=[root, item]),
            patch.object(legacy, "apply_import", return_value=root.name) as apply,
            patch.object(frappe, "only_for"),
            patch.object(frappe, "has_permission"),
            patch.object(frappe, "db", create=True) as db,
        ):
            db.get_value.return_value = state
            denied = legacy.import_hierarchy("Cafe Rasta")
            self.assertTrue(denied["issues"])
            preview = legacy.import_hierarchy("Cafe Rasta", review_tree_changes=1)
            self.assertFalse(preview["issues"])
            result = legacy.import_hierarchy(
                "Cafe Rasta",
                apply=1,
                review_tree_changes=1,
                preview_token=preview["preview_token"],
            )
        self.assertTrue(result["applied"])
        self.assertEqual(result["update_count"], 1)
        apply.assert_called_once()
        self.assertEqual(
            frappe.parse_json(db.set_value.call_args.args[3])["snapshot"],
            legacy.fingerprint(entries),
        )
