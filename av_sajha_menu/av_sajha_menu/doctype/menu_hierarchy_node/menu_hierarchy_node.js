frappe.ui.form.on("Menu Hierarchy Node", {
	setup(frm) {
		frm.set_query("parent_menu_hierarchy_node", () => ({
			filters: { company: frm.doc.company, is_group: 1 },
		}));
	},
	refresh(frm) {
		frm.toggle_display("item", frm.doc.level === "Item" || frm.is_new());
		if (!frm.is_new() && frm.doc.item) {
			frm.add_custom_button(__("Item Prices"), () => {
				frappe.route_options = { item_code: frm.doc.item };
				frappe.set_route("List", "Item Price");
			});
		}
	},
});
