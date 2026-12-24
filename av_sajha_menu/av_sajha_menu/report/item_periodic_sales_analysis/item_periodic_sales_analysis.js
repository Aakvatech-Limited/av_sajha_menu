frappe.query_reports["Item Periodic Sales Analysis"] = {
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
                "Custom Period"
            ],
            default: "This Month",
            reqd: 1,
            on_change: function () {
                frappe.query_report.refresh();
            }
        },
        {
            fieldname: "from_date",
            label: "From Date",
            fieldtype: "Date",
            depends_on: "eval:doc.time_span == 'Custom Period'",
            mandatory_depends_on: "eval:doc.time_span == 'Custom Period'"
        },
        {
            fieldname: "to_date",
            label: "To Date",
            fieldtype: "Date",
            depends_on: "eval:doc.time_span == 'Custom Period'",
            mandatory_depends_on: "eval:doc.time_span == 'Custom Period'"
        },
        {
            fieldname: "item_groups",
            label: "Item Groups",
            fieldtype: "MultiSelectList",
            options: "Item Group",
            get_data: function (txt) {
                return frappe.db.get_link_options(
                    "Item Group",
                    txt
                );
            }
        },
        {
            fieldname: "report_by",
            label: "Report By",
            fieldtype: "Select",
            options: [
                "Value",
                "Quantity"
            ],
            default: "Value",
            reqd: 1,
            on_change: function () {
                frappe.query_report.refresh();
            }
        },
        {
            fieldname: "invoice_item_detail",
            label: "Total per Invoice + Item",
            fieldtype: "Check",
            default: 0,
            on_change: function () {
                frappe.query_report.refresh();
            }
        },
        {
            fieldname: "periodicity",
            label: "Periodicity",
            fieldtype: "Select",
            options: [
                "Weekly",
                "Monthly",
                "Quarterly"
            ],
            default: "Monthly",
            reqd: 1,
            on_change: function () {
                frappe.query_report.refresh();
            }
        }
    ],

    formatter: function (
        value,
        row,
        column,
        data,
        default_formatter
    ) {
        const report_by =
            frappe.query_report.get_filter_value("report_by");

        let formatted_value;

        if (
            report_by === "Quantity" &&
            column.fieldtype === "Float" &&
            value !== null &&
            value !== undefined &&
            value !== ""
        ) {
            let numeric_value = Number(value);

            if (!Number.isNaN(numeric_value)) {
                if (Math.abs(numeric_value) < 0.0000005) {
                    numeric_value = 0;
                }

                formatted_value = numeric_value.toLocaleString(
                    undefined,
                    {
                        minimumFractionDigits: 0,
                        maximumFractionDigits: 6
                    }
                );
            } else {
                formatted_value = default_formatter(
                    value,
                    row,
                    column,
                    data
                );
            }
        } else {
            formatted_value = default_formatter(
                value,
                row,
                column,
                data
            );
        }

        const is_numeric_column =
            column.fieldtype === "Float" ||
            column.fieldtype === "Currency" ||
            column.fieldtype === "Int";

        if (is_numeric_column) {
            formatted_value =
                '<div style="text-align: right; width: 100%;">' +
                formatted_value +
                "</div>";
        }

        if (data && data.is_total) {
            formatted_value =
                "<strong>" + formatted_value + "</strong>";
        }

        return formatted_value;
    }
};
