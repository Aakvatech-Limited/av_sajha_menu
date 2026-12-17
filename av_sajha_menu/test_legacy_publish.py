from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from av_sajha_menu.legacy_publish import (
    Publisher,
    check_group_write,
    examine,
    fingerprint,
    projection_matches,
    row_values,
)


class TestLegacyPublishPlan(TestCase):
    def setUp(self):
        self.entries = [
            {
                "legacy_path": "original-path",
                "node_title": "Food",
                "show_on_menu": 1,
                "show_on_mobile": 1,
                "image": None,
                "legacy_category_type": "Food",
            }
        ]
        self.nodes = [
            frappe._dict(
                legacy_path="original-path",
                level="Category",
                node_title="Food",
                show_on_menu=1,
                show_on_mobile=1,
                image=None,
                legacy_category_type="Food",
            )
        ]

    def test_first_publish_requires_existing_paths_to_be_imported(self):
        self.assertTrue(examine([], self.entries, {}, False)["issues"])
        self.assertFalse(examine(self.nodes, self.entries, {}, False)["issues"])

    def test_competing_edit_requires_explicit_review_and_a_new_token(self):
        state = {"snapshot": fingerprint(self.entries)}
        baseline = examine(self.nodes, self.entries, state, False)
        self.entries[0]["node_title"] = "External edit"
        refused = examine(self.nodes, self.entries, state, False)
        reviewed = examine(self.nodes, self.entries, state, True)
        self.assertTrue(refused["drift"])
        self.assertTrue(refused["issues"])
        self.assertFalse(reviewed["issues"])
        self.assertNotEqual(baseline["token"], reviewed["token"])
        self.assertNotEqual(refused["token"], reviewed["token"])

    def test_post_publish_projection_checks_labels_and_display_flags(self):
        paths = {"original-path": self.nodes[0]}
        self.assertTrue(projection_matches(self.entries, paths))
        self.entries[0]["show_on_mobile"] = 0
        self.assertFalse(projection_matches(self.entries, paths))

    def test_row_copy_preserves_custom_fields_and_drops_source_identity(self):
        class Child:
            def as_dict(self):
                return {
                    "name": "old-row",
                    "parent": "old-parent",
                    "idx": 3,
                    "item_code": "old-item",
                    "portion_size": "large",
                    "todisplay": 1,
                }

        self.assertEqual(
            row_values(Child(), "item_code", "new-item", {"todisplay": 0}),
            {"item_code": "new-item", "portion_size": "large", "todisplay": 0},
        )

    def test_publish_unlinks_moved_rows_from_an_unshared_detached_master(self):
        publisher = Publisher.__new__(Publisher)
        publisher.lock = True
        publisher.notes = []
        publisher.rows = [frappe._dict(name="NODE", parent_menu_hierarchy_node="NEW")]
        publisher.old_row = Mock(
            return_value=frappe._dict(
                parenttype="Item Category", parent="Old", name="moved"
            )
        )
        table = [frappe._dict(name="moved"), frappe._dict(name="untouched")]
        doc = Mock()
        doc.get.side_effect = lambda _field: table
        doc.set.side_effect = lambda _field, rows: table.__setitem__(slice(None), rows)
        publisher.docs = {("Item Category", "Old"): doc}
        publisher.incoming = {"Item Category": None}
        publisher.outgoing = {"Item Category": ("Item Category", "items")}
        publisher.active_rows = set()
        with patch(
            "av_sajha_menu.legacy_publish.has_outside_references", return_value=True
        ):
            publisher.remove_moved_rows_from_detached_parents({"NEW": ("New", {})}, {})
        doc.save.assert_not_called()
        with patch(
            "av_sajha_menu.legacy_publish.has_outside_references", return_value=False
        ):
            publisher.remove_moved_rows_from_detached_parents({"NEW": ("New", {})}, {})
        self.assertEqual([row.name for row in table], ["untouched"])
        doc.save.assert_called_once()

    def test_shared_master_outside_the_company_cannot_be_changed(self):
        refs = [
            frappe._dict(
                parenttype="Category",
                parentfield="sub_category",
                parent="external",
                name="external-row",
            )
        ]
        edge = (
            "Category",
            "sub_category",
            "sub_category",
            "Sub Category",
            "Sub Category Child",
        )
        master = frappe._dict(name="Shared")
        with patch("av_sajha_menu.legacy_publish.frappe.db", create=True) as db:
            db.get_values.return_value = refs
            with self.assertRaises(frappe.ValidationError):
                check_group_write(master, set(), edge, lock=True)
            check_group_write(
                master,
                {("Category", "sub_category", "external", "external-row")},
                edge,
                lock=True,
            )
