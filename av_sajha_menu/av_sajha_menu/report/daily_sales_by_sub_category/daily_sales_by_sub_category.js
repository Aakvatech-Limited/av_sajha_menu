frappe.query_reports["Daily Sales by Sub Category"] = {
    filters: [
        {
            fieldname: "company",
            label: "Company",
            fieldtype: "Link",
            options: "Company",
            default: frappe.defaults.get_user_default("Company"),
            reqd: 1
        },
        {
            fieldname: "time_span",
            label: "Time Span",
            fieldtype: "Select",
            options: [
                "Today",
                "Yesterday",
                "This Week",
                "Last Week",
                "This Month",
                "Last Month",
                "This Year",
                "Last Year",
                "Custom Period"
            ],
            default: "Today",
            reqd: 1
        },
        {
            fieldname: "from_date",
            label: "From Date",
            fieldtype: "Date",
            depends_on: "eval:doc.time_span == 'Custom Period'",
            default: frappe.datetime.month_start(),
            mandatory_depends_on: "eval:doc.time_span == 'Custom Period'"
        },
        {
            fieldname: "to_date",
            label: "To Date",
            fieldtype: "Date",
            depends_on: "eval:doc.time_span == 'Custom Period'",
            default: frappe.datetime.month_end(),
            mandatory_depends_on: "eval:doc.time_span == 'Custom Period'"
        },
        {
            fieldname: "group_by",
            label: "Period",
            fieldtype: "Select",
            options: [
                "Daily",
                "Weekly",
                "Monthly"
            ],
            default: "Daily",
            reqd: 1
        },
        {
            fieldname: "measure",
            label: "Show By",
            fieldtype: "Select",
            options: [
                "Quantity",
                "Amount"
            ],
            default: "Quantity",
            reqd: 1
        },
        {
            fieldname: "display_level",
            label: "Display Level",
            fieldtype: "Select",
            options: [
                "Category Level",
                "Super Sub Category Level",
                "Item Level"
            ],
            default: "Item Level",
            reqd: 1
        }
    ]
};
