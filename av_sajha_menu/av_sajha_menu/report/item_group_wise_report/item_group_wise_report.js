frappe.query_reports["Item Group Wise Report"] = {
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
            default: "Today",
            reqd: 1,
            on_change: function () {
                let time_span = frappe.query_report.get_filter_value("time_span");

                let from_filter = frappe.query_report.get_filter("from_date");
                let to_filter = frappe.query_report.get_filter("to_date");

                if (time_span === "Custom Period") {
                    from_filter.df.hidden = 0;
                    to_filter.df.hidden = 0;
                } else {
                    from_filter.df.hidden = 1;
                    to_filter.df.hidden = 1;
                }

                from_filter.refresh();
                to_filter.refresh();

                frappe.query_report.refresh();
            }
        },
        {
            fieldname: "from_date",
            label: "From Date",
            fieldtype: "Date",
            hidden: 1,
            depends_on: "eval:doc.time_span == 'Custom Period'",
            default: frappe.datetime.month_start(),
            mandatory_depends_on: "eval:doc.time_span == 'Custom Period'"
        },
        {
            fieldname: "to_date",
            label: "To Date",
            fieldtype: "Date",
            hidden: 1,
            depends_on: "eval:doc.time_span == 'Custom Period'",
            default: frappe.datetime.month_end(),
            mandatory_depends_on: "eval:doc.time_span == 'Custom Period'"
        },
        {
            fieldname: "item_group",
            label: "Item Group",
            fieldtype: "Link",
            options: "Item Group",
            default: "All Item Groups",
            reqd: 1
        },
        {
            fieldname: "mode_of_payment",
            label: "Mode of Payment",
            fieldtype: "Link",
            options: "Mode of Payment"
        },
        {
            fieldname: "payment_not_defined",
            label: "Payment Not Defined",
            fieldtype: "Check",
            default: 0
        }
    ],

    formatter: function (value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);

        if (!data) {
            return value;
        }

        if (
            data.customer === "GRAND TOTAL :" ||
            (
                data.customer &&
                data.customer.indexOf(" - TOTAL :") !== -1
            )
        ) {
            value = "<strong>" + value + "</strong>";
        }

        return value;
    }
};
