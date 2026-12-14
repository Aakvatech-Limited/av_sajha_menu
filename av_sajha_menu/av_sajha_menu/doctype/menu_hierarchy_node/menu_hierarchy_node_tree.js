(() => {
	const doctype = "Menu Hierarchy Node";
	const api = "av_sajha_menu.hierarchy.";
	const call = async (method, args) => (await frappe.call({
		method: method.includes(".") ? method : api + method,
		args,
		freeze: true,
	})).message;
	const field = (fieldname, label, options, reqd = 0) =>
		({ fieldname, label: __(label), fieldtype: options ? "Link" : "Data", options, reqd });
	const refresh = () => frappe.views.trees[doctype].make_tree();
	const realNode = (node) => !node.is_root;
	const canCreate = (node) => realNode(node) && frappe.model.can_create(doctype);
	const canWrite = (node) => realNode(node) && node.data.level !== "Company" &&
		frappe.model.can_write(doctype);

	function addProduct(parent) {
		frappe.prompt([
			field("item_code", "Item Code", null, 1),
			field("title", "Item Name", null, 1),
			field("item_group", "Item Group", "Item Group", 1),
			field("stock_uom", "Stock UOM", "UOM", 1),
			field("warehouse", "Default Warehouse", "Warehouse"),
			field("tax_template", "Item Tax Template", "Item Tax Template"),
			field("price_list", "Selling Price List", "Price List"),
			{ fieldname: "rate", fieldtype: "Float", label: __("Selling Rate") },
			{ fieldname: "is_stock_item", fieldtype: "Check", label: __("Maintain Stock"), default: 1 },
		], async (values) => {
			if (!values.price_list && !values.rate) delete values.rate;
			await call("create_product", { ...values, parent });
			refresh();
		}, __("Create ERPNext Item"));
	}

	function previewImport() {
		frappe.prompt([field("company", "Company", "Company", 1)], async ({ company }) => {
			const method = "av_sajha_menu.legacy.import_hierarchy";
			const report = (result) => {
				const lines = [
					__("Matched {0}, pending {1}, created {2}.", [result.matched, result.pending, result.created]),
					...result.issues,
				];
				if (result.unscoped_masters.length) {
					lines.push(__("No company-level orphan check for {0}.", [result.unscoped_masters.join(", ")]));
				}
				return lines.map((line) => frappe.utils.escape_html(line)).join("<br>");
			};
			const preview = await call(method, { company });
			const message = report(preview);
			if (preview.issues.length || !preview.pending) {
				frappe.msgprint(message);
				return;
			}
			frappe.confirm(message + "<br>" + __("Import these entries?"), async () => {
				frappe.msgprint(report(await call(method, {
					company, apply: 1, preview_token: preview.preview_token,
				})));
				refresh();
			});
		}, __("Preview Legacy Import"));
	}

	function previewPublish() {
		frappe.prompt([
			field("company", "Company", "Company", 1),
			{
				fieldname: "review_legacy_changes",
				fieldtype: "Check",
				label: __("Review replacing legacy edits with the tree"),
			},
		], async (args) => {
			const method = "av_sajha_menu.legacy_publish.publish_hierarchy";
			const preview = await call(method, args);
			const escape = frappe.utils.escape_html;
			const lines = [
				...preview.issues,
				...(preview.changes || []),
				...(!preview.enabled ? [__("Write-back is disabled on this site.")] : []),
			].map((line) => escape(line));
			const message = lines.join("<br>") || __("The legacy menu matches the current tree.");
			if (preview.issues.length || !preview.enabled) {
				frappe.msgprint(message);
				return;
			}
			const question = preview.drift ?
				__("Apply the reviewed differences to Sajha Menu?") :
				__("Publish this hierarchy to Sajha Menu?");
			frappe.confirm(message + "<br>" + escape(question), async () => {
				const result = await call(method, { ...args, apply: 1, preview_token: preview.token });
				if (result.issues.length) {
					frappe.msgprint(result.issues.map((line) => escape(line)).join("<br>"));
					return;
				}
				frappe.show_alert({ message: __("Legacy hierarchy published."), indicator: "green" });
				refresh();
			});
		}, __("Preview Legacy Publish"));
	}

	frappe.treeview_settings[doctype] = {
		title: __("Product Hierarchy"),
		root_label: "Companies",
		get_tree_root: false,
		get_tree_nodes: api + "children",
		disable_add_node: true,
		do_not_setup_menu: true,
		filters: [field("company", "Company", "Company")],
		get_label: (node) => frappe.utils.escape_html(node.title || __(node.label)),
		onload(tree) {
			tree.root_value = "Companies";
			tree.make_tree();
			tree.page.add_inner_button(__("Search"), () => {
				frappe.prompt([field("node", "Product Hierarchy Node", doctype, 1)],
					({ node }) => frappe.set_route("Form", doctype, node), __("Search Product Hierarchy"));
			});
			tree.page.add_inner_button(__("Refresh"), refresh);
			if (tree.can_create) {
				tree.page.add_inner_button(__("Add Company"), () => {
					frappe.prompt([field("company", "Company", "Company", 1)], async ({ company }) => {
						await call("create_root", { company });
						refresh();
					}, __("Add Company"));
				});
			}
			if (frappe.user.has_role("System Manager")) {
				tree.page.add_inner_button(__("Preview Legacy Import"), previewImport);
				tree.page.add_inner_button(__("Preview Legacy Publish"), previewPublish);
			}
		},
		toolbar: [
			{ label: __("Open"), condition: realNode,
				click: (node) => frappe.set_route("Form", doctype, node.label) },
			{ label: __("Add Child"), condition: (node) => canCreate(node) && node.expandable,
				click: (node) => frappe.new_doc(doctype, {
					company: node.data.company, parent_menu_hierarchy_node: node.label,
				}) },
			{ label: __("Create ERPNext Item"), condition: (node) => canCreate(node) &&
				node.data.level === "Item Category" && frappe.model.can_create("Item"),
				click: (node) => addProduct(node.label) },
			{ label: __("Duplicate"), condition: (node) => canCreate(node) && node.data.level !== "Company",
				click: (node) => frappe.prompt([
					field("parent", "Destination Parent", doctype, 1),
					field("title", "Display Name"),
				], async (values) => {
					await call("duplicate", { source: node.label, ...values });
					refresh();
				}, __("Duplicate Node")) },
			{ label: __("Move Up"), condition: canWrite, click: async (node) => {
				await call("reorder", { node: node.label, direction: "up" }); refresh();
			} },
			{ label: __("Move Down"), condition: canWrite, click: async (node) => {
				await call("reorder", { node: node.label, direction: "down" }); refresh();
			} },
			{ label: __("Remove"), condition: (node) => realNode(node) &&
				node.data.level !== "Company" && frappe.model.can_delete(doctype),
			click: (node) => frappe.model.delete_doc(doctype, node.label, refresh) },
		],
	};
})();
