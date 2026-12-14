frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Menu Hierarchy Levels"] = {
	method: "av_sajha_menu.av_sajha_menu.dashboard_chart_source.menu_hierarchy_levels.menu_hierarchy_levels.get",
	filters: [{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company" }],
};
