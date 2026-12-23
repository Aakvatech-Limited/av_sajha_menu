import frappe


def execute(filters=None):
    filters = frappe._dict(filters or {})
    report_by = filters.get("report_by") or "Value"
    periodicity = filters.get("periodicity") or "Monthly"
    invoice_item_detail = filters.get("invoice_item_detail")

    company = filters.get("company")

    time_span = filters.get("time_span") or "This Month"
    selected_from_date = filters.get("from_date")
    selected_to_date = filters.get("to_date")

    today = frappe.utils.today()
    from_date = today
    to_date = today

    if time_span == "Yesterday":
        from_date = frappe.utils.add_days(today, -1)
        to_date = from_date

    elif time_span == "This Week":
        weekday_number = frappe.utils.getdate(today).weekday()
        from_date = frappe.utils.add_days(today, -weekday_number)
        to_date = frappe.utils.add_days(from_date, 6)

    elif time_span == "Last Week":
        weekday_number = frappe.utils.getdate(today).weekday()
        this_week_start = frappe.utils.add_days(today, -weekday_number)
        from_date = frappe.utils.add_days(this_week_start, -7)
        to_date = frappe.utils.add_days(this_week_start, -1)

    elif time_span == "This Month":
        from_date = frappe.utils.get_first_day(today)
        to_date = frappe.utils.get_last_day(today)

    elif time_span == "Last Month":
        previous_month = frappe.utils.add_months(today, -1)
        from_date = frappe.utils.get_first_day(previous_month)
        to_date = frappe.utils.get_last_day(previous_month)

    elif time_span == "Custom Period":
        if selected_from_date:
            from_date = selected_from_date

        if selected_to_date:
            to_date = selected_to_date

    selected_item_groups = filters.get("item_groups") or []

    if isinstance(selected_item_groups, str):
        selected_text = selected_item_groups.strip()

        if selected_text.startswith("["):
            selected_item_groups = frappe.parse_json(selected_text)
        elif selected_text:
            selected_item_groups = selected_text.split(",")
        else:
            selected_item_groups = []

    clean_item_groups = []

    for item_group in selected_item_groups:
        group_name = item_group

        if isinstance(item_group, dict):
            group_name = item_group.get("value") or item_group.get("name")

        if group_name:
            group_name = group_name.strip()

            if group_name and group_name not in clean_item_groups:
                clean_item_groups.append(group_name)

    selected_item_groups = clean_item_groups

    SalesInvoice = frappe.qb.DocType("Sales Invoice")
    SalesInvoiceItem = frappe.qb.DocType("Sales Invoice Item")
    ItemGroup = frappe.qb.DocType("Item Group")

    allowed_item_groups = []

    if selected_item_groups:
        all_item_group_rows = (
            frappe.qb.from_(ItemGroup)
            .select(ItemGroup.name, ItemGroup.lft, ItemGroup.rgt)
            .orderby(ItemGroup.lft)
            .run(as_dict=True)
        )

        selected_group_bounds = []

        for item_group_row in all_item_group_rows:
            if item_group_row.get("name") in selected_item_groups:
                selected_group_bounds.append(
                    {"lft": item_group_row.get("lft"), "rgt": item_group_row.get("rgt")}
                )

        for item_group_row in all_item_group_rows:
            group_lft = item_group_row.get("lft")
            group_rgt = item_group_row.get("rgt")
            include_group = 0

            for selected_bound in selected_group_bounds:
                selected_lft = selected_bound.get("lft")
                selected_rgt = selected_bound.get("rgt")

                if (
                    group_lft is not None
                    and group_rgt is not None
                    and selected_lft is not None
                    and selected_rgt is not None
                    and group_lft >= selected_lft
                    and group_rgt <= selected_rgt
                ):
                    include_group = 1

            if include_group:
                group_name = item_group_row.get("name")

                if group_name and group_name not in allowed_item_groups:
                    allowed_item_groups.append(group_name)

    query = (
        frappe.qb.from_(SalesInvoice)
        .join(SalesInvoiceItem)
        .on(SalesInvoiceItem.parent == SalesInvoice.name)
        .select(
            SalesInvoice.name,
            SalesInvoice.posting_date,
            SalesInvoice.customer,
            SalesInvoice.currency,
            SalesInvoiceItem.item_code,
            SalesInvoiceItem.item_name,
            SalesInvoiceItem.item_group,
            SalesInvoiceItem.stock_qty,
            SalesInvoiceItem.net_amount,
        )
        .where(SalesInvoice.docstatus == 1)
        .where(SalesInvoiceItem.item_code != "")
    )

    if company:
        query = query.where(SalesInvoice.company == company)

    if from_date:
        query = query.where(SalesInvoice.posting_date >= from_date)

    if to_date:
        query = query.where(SalesInvoice.posting_date <= to_date)

    if allowed_item_groups:
        query = query.where(SalesInvoiceItem.item_group.isin(allowed_item_groups))
    elif selected_item_groups:
        query = query.where(SalesInvoiceItem.item_group.isin(selected_item_groups))

    rows = (
        query.orderby(SalesInvoice.posting_date)
        .orderby(SalesInvoice.name)
        .orderby(SalesInvoiceItem.item_code)
        .run(as_dict=True)
    )

    period_labels = {}
    period_keys = []

    row_map = {}
    row_keys = []

    grand_total_map = {}
    grand_currency_keys = []

    for row in rows:
        posting_date = row.get("posting_date")

        if not posting_date:
            continue

        period_key = ""
        period_label = ""

        if periodicity == "Weekly":
            iso_values = posting_date.isocalendar()
            iso_year = iso_values[0]
            iso_week = iso_values[1]

            week_text = str(iso_week)

            if iso_week < 10:
                week_text = "0" + week_text

            period_key = str(iso_year) + "-W" + week_text
            period_label = "Week " + str(iso_week) + ", " + str(iso_year)

        elif periodicity == "Quarterly":
            month_number = posting_date.month
            quarter_number = 1

            if month_number >= 10:
                quarter_number = 4
            elif month_number >= 7:
                quarter_number = 3
            elif month_number >= 4:
                quarter_number = 2

            period_key = str(posting_date.year) + "-Q" + str(quarter_number)

            period_label = "Q" + str(quarter_number) + " " + str(posting_date.year)

        else:
            month_number = posting_date.month
            month_text = str(month_number)

            if month_number < 10:
                month_text = "0" + month_text

            period_key = str(posting_date.year) + "-" + month_text

            month_names = [
                "",
                "Jan",
                "Feb",
                "Mar",
                "Apr",
                "May",
                "Jun",
                "Jul",
                "Aug",
                "Sep",
                "Oct",
                "Nov",
                "Dec",
            ]

            period_label = month_names[month_number] + " " + str(posting_date.year)

        if period_key not in period_keys:
            period_keys.append(period_key)
            period_labels[period_key] = period_label

        item_code = row.get("item_code") or ""
        item_name = row.get("item_name") or ""
        invoice = row.get("name") or ""
        customer = row.get("customer") or ""
        currency = row.get("currency") or ""

        row_key = item_code

        if report_by == "Value":
            row_key = row_key + "||" + currency

        if invoice_item_detail:
            row_key = invoice + "||" + row_key

        if row_key not in row_map:
            row_map[row_key] = {
                "invoice": None,
                "customer": None,
                "item_code": item_code,
                "item_name": item_name,
                "currency": None,
                "total": 0,
            }

            if invoice_item_detail:
                row_map[row_key]["invoice"] = invoice
                row_map[row_key]["customer"] = customer

            if report_by == "Value":
                row_map[row_key]["currency"] = currency

            row_keys.append(row_key)

        period_fieldname = "period_" + period_key.lower().replace("-", "_")

        if period_fieldname not in row_map[row_key]:
            row_map[row_key][period_fieldname] = 0

        measure_value = row.get("stock_qty") or 0

        if report_by == "Value":
            measure_value = row.get("net_amount") or 0

        row_map[row_key][period_fieldname] = (
            row_map[row_key].get(period_fieldname) or 0
        ) + measure_value

        row_map[row_key]["total"] = (row_map[row_key].get("total") or 0) + measure_value

        grand_key = "QUANTITY"

        if report_by == "Value":
            grand_key = currency

        if grand_key not in grand_total_map:
            grand_total_map[grand_key] = {"currency": None, "total": 0}

            if report_by == "Value":
                grand_total_map[grand_key]["currency"] = currency

            grand_currency_keys.append(grand_key)

        if period_fieldname not in grand_total_map[grand_key]:
            grand_total_map[grand_key][period_fieldname] = 0

        grand_total_map[grand_key][period_fieldname] = (
            grand_total_map[grand_key].get(period_fieldname) or 0
        ) + measure_value

        grand_total_map[grand_key]["total"] = (
            grand_total_map[grand_key].get("total") or 0
        ) + measure_value

    period_keys.sort()
    row_keys.sort()
    grand_currency_keys.sort()

    columns = []

    if invoice_item_detail:
        columns.append(
            {
                "fieldname": "invoice",
                "label": "Invoice",
                "fieldtype": "Link",
                "options": "Sales Invoice",
                "width": 180,
            }
        )

        columns.append(
            {
                "fieldname": "customer",
                "label": "Customer",
                "fieldtype": "Data",
                "width": 200,
            }
        )

    columns.append(
        {
            "fieldname": "item_code",
            "label": "Item",
            "fieldtype": "Link",
            "options": "Item",
            "width": 180,
        }
    )

    columns.append(
        {
            "fieldname": "item_name",
            "label": "Item Name",
            "fieldtype": "Data",
            "width": 220,
        }
    )

    if report_by == "Value":
        columns.append(
            {
                "fieldname": "currency",
                "label": "Currency",
                "fieldtype": "Link",
                "options": "Currency",
                "width": 90,
            }
        )

    for period_key in period_keys:
        period_fieldname = "period_" + period_key.lower().replace("-", "_")

        period_column = {
            "fieldname": period_fieldname,
            "label": period_labels.get(period_key),
            "width": 130,
        }

        if report_by == "Value":
            period_column["fieldtype"] = "Currency"
            period_column["options"] = "currency"
        else:
            period_column["fieldtype"] = "Float"

        columns.append(period_column)

    total_column = {"fieldname": "total", "label": "Total", "width": 140}

    if report_by == "Value":
        total_column["fieldtype"] = "Currency"
        total_column["options"] = "currency"
    else:
        total_column["fieldtype"] = "Float"

    columns.append(total_column)

    data = []

    for row_key in row_keys:
        report_row = row_map.get(row_key)

        if report_row:
            report_row["is_total"] = 0
            data.append(report_row)

    for grand_key in grand_currency_keys:
        grand_total = grand_total_map.get(grand_key)

        if grand_total:
            total_row = {
                "invoice": None,
                "customer": None,
                "item_code": "GRAND TOTAL",
                "item_name": None,
                "currency": grand_total.get("currency"),
                "total": grand_total.get("total"),
                "is_total": 1,
            }

            for period_key in period_keys:
                period_fieldname = "period_" + period_key.lower().replace("-", "_")

                total_row[period_fieldname] = grand_total.get(period_fieldname) or 0

            data.append(total_row)

    return columns, data
