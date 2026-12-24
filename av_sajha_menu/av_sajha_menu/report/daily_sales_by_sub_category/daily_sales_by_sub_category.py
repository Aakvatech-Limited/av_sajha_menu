import frappe


def execute(filters=None):
    filters = frappe._dict(filters or {})
    company = filters.get("company")
    time_span = filters.get("time_span") or "Today"
    selected_from_date = filters.get("from_date")
    selected_to_date = filters.get("to_date")
    group_by = filters.get("group_by") or "Daily"
    measure = filters.get("measure") or "Quantity"

    if not company:
        frappe.throw("Please select a Company")

    if time_span not in [
        "Today",
        "Yesterday",
        "This Week",
        "Last Week",
        "This Month",
        "Last Month",
        "This Year",
        "Last Year",
        "Custom Period",
    ]:
        frappe.throw("Please select a valid Time Span")

    if group_by not in ["Daily", "Weekly", "Monthly"]:
        frappe.throw("Period must be Daily, Weekly, or Monthly")

    if measure not in ["Quantity", "Amount"]:
        frappe.throw("Measure must be Quantity or Amount")

    # ---------------------------------------------------------
    # Resolve date range on the server
    # ---------------------------------------------------------

    today = frappe.utils.getdate(frappe.utils.today())

    from_date = today
    to_date = today

    if time_span == "Yesterday":
        from_date = frappe.utils.add_days(today, -1)
        to_date = from_date

    elif time_span == "This Week":
        weekday_number = today.weekday()

        from_date = frappe.utils.add_days(today, 0 - weekday_number)

        to_date = frappe.utils.add_days(from_date, 6)

    elif time_span == "Last Week":
        weekday_number = today.weekday()

        this_week_start = frappe.utils.add_days(today, 0 - weekday_number)

        from_date = frappe.utils.add_days(this_week_start, -7)

        to_date = frappe.utils.add_days(this_week_start, -1)

    elif time_span == "This Month":
        from_date = frappe.utils.get_first_day(today)
        to_date = frappe.utils.get_last_day(today)

    elif time_span == "Last Month":
        previous_month = frappe.utils.add_months(today, -1)

        from_date = frappe.utils.get_first_day(previous_month)

        to_date = frappe.utils.get_last_day(previous_month)

    elif time_span == "This Year":
        from_date = frappe.utils.getdate(str(today.year) + "-01-01")

        to_date = frappe.utils.getdate(str(today.year) + "-12-31")

    elif time_span == "Last Year":
        last_year = today.year - 1

        from_date = frappe.utils.getdate(str(last_year) + "-01-01")

        to_date = frappe.utils.getdate(str(last_year) + "-12-31")

    elif time_span == "Custom Period":
        if not selected_from_date:
            frappe.throw("Please select From Date when Time Span is Period")

        if not selected_to_date:
            frappe.throw("Please select To Date when Time Span is Period")

        from_date = frappe.utils.getdate(selected_from_date)

        to_date = frappe.utils.getdate(selected_to_date)

    if from_date > to_date:
        frappe.throw("From Date cannot be after To Date")

    display_level = filters.get("display_level") or "Item Level"

    if display_level not in [
        "Category Level",
        "Super Sub Category Level",
        "Item Level",
    ]:
        frappe.throw(
            "Display Level must be Category Level, "
            + "Super Sub Category Level, or Item Level"
        )

    # ---------------------------------------------------------
    # Build pivot periods
    # ---------------------------------------------------------

    period_dates = []
    period_field_map = {}
    period_label_map = {}
    period_count = 0

    if group_by == "Daily":
        current_period = from_date

        while current_period <= to_date:
            period_text = str(current_period)

            period_dates.append(current_period)
            period_field_map[period_text] = "period_" + period_text.replace("-", "_")
            period_label_map[period_text] = frappe.utils.formatdate(
                current_period, "dd-MMM-yyyy"
            )

            current_period = frappe.utils.add_days(current_period, 1)
            period_count = period_count + 1

            if period_count > 366:
                frappe.throw("Daily view supports a maximum of 366 days")

    elif group_by == "Weekly":
        current_period = frappe.utils.add_days(from_date, 0 - from_date.weekday())

        while current_period <= to_date:
            period_text = str(current_period)
            week_end = frappe.utils.add_days(current_period, 6)

            period_dates.append(current_period)
            period_field_map[period_text] = "period_" + period_text.replace("-", "_")
            period_label_map[period_text] = (
                frappe.utils.formatdate(current_period, "dd-MMM-yyyy")
                + " to "
                + frappe.utils.formatdate(week_end, "dd-MMM-yyyy")
            )

            current_period = frappe.utils.add_days(current_period, 7)
            period_count = period_count + 1

            if period_count > 104:
                frappe.throw("Weekly view supports a maximum of 104 weeks")

    else:
        current_period = frappe.utils.get_first_day(from_date)

        while current_period <= to_date:
            period_text = str(current_period)

            period_dates.append(current_period)
            period_field_map[period_text] = "period_" + period_text.replace("-", "_")
            period_label_map[period_text] = frappe.utils.formatdate(
                current_period, "MMM-yyyy"
            )

            current_period = frappe.utils.add_months(current_period, 1)
            period_count = period_count + 1

            if period_count > 60:
                frappe.throw("Monthly view supports a maximum of 60 months")

    # ---------------------------------------------------------
    # Columns
    # ---------------------------------------------------------

    value_fieldtype = "Float"
    value_precision = 2

    if measure == "Amount":
        value_fieldtype = "Currency"
        value_precision = 2

    columns = [
        {
            "fieldname": "category",
            "label": "Category",
            "fieldtype": "Data",
            "width": 180,
        },
        {
            "fieldname": "super_sub_category",
            "label": "Super Sub Category",
            "fieldtype": "Data",
            "width": 200,
        },
        {
            "fieldname": "item_code",
            "label": "Item",
            "fieldtype": "Link",
            "options": "Item",
            "width": 190,
        },
        {
            "fieldname": "item_name",
            "label": "Item Name",
            "fieldtype": "Data",
            "width": 220,
        },
    ]

    for period_date in period_dates:
        period_text = str(period_date)

        columns.append(
            {
                "fieldname": period_field_map[period_text],
                "label": period_label_map[period_text],
                "fieldtype": value_fieldtype,
                "precision": value_precision,
                "width": 160,
            }
        )

    columns.append(
        {
            "fieldname": "total",
            "label": "Total " + measure,
            "fieldtype": value_fieldtype,
            "precision": value_precision,
            "width": 140,
        }
    )

    # ---------------------------------------------------------
    # DocTypes
    # ---------------------------------------------------------

    Category = frappe.qb.DocType("Sub Category")
    SuperSubCategoryChild = frappe.qb.DocType("Super Sub Category Child")
    SuperSubCategory = frappe.qb.DocType("Super Sub Category")
    ItemCategoryChild = frappe.qb.DocType("Item Category Child")
    ItemCategory = frappe.qb.DocType("Item Category")
    SubCategoryItems = frappe.qb.DocType("Sub Category Items")
    SalesInvoice = frappe.qb.DocType("Sales Invoice")
    SalesInvoiceItem = frappe.qb.DocType("Sales Invoice Item")

    # ---------------------------------------------------------
    # Get Categories
    # ---------------------------------------------------------

    category_rows = (
        frappe.qb.from_(Category)
        .select(Category.name, Category.sub_category_name, Category.idx)
        .where(Category.company == company)
        .orderby(Category.idx)
        .run(as_dict=True)
    )

    category_names = []
    category_label_map = {}

    for row in category_rows:
        if row.name not in category_names:
            category_names.append(row.name)

        category_label_map[row.name] = row.sub_category_name or row.name

    # ---------------------------------------------------------
    # Category -> Super Sub Category
    # ---------------------------------------------------------

    ssc_link_rows = []

    if category_names:
        ssc_link_rows = (
            frappe.qb.from_(SuperSubCategoryChild)
            .select(
                SuperSubCategoryChild.parent,
                SuperSubCategoryChild.ssc_name,
                SuperSubCategoryChild.idx,
            )
            .where(SuperSubCategoryChild.parent.isin(category_names))
            .orderby(SuperSubCategoryChild.idx)
            .run(as_dict=True)
        )

    ssc_names = []
    ssc_to_category = {}

    for row in ssc_link_rows:
        if row.ssc_name:
            if row.ssc_name not in ssc_names:
                ssc_names.append(row.ssc_name)

            if row.ssc_name not in ssc_to_category:
                ssc_to_category[row.ssc_name] = row.parent

    # Confirm Super Sub Categories belong to company
    valid_ssc_rows = []

    if ssc_names:
        valid_ssc_rows = (
            frappe.qb.from_(SuperSubCategory)
            .select(SuperSubCategory.name)
            .where(SuperSubCategory.company == company)
            .where(SuperSubCategory.name.isin(ssc_names))
            .run(as_dict=True)
        )

    valid_ssc_names = []

    for row in valid_ssc_rows:
        if row.name not in valid_ssc_names:
            valid_ssc_names.append(row.name)

    # Preserve child-table ordering
    ordered_ssc_names = []

    for ssc_name in ssc_names:
        if ssc_name in valid_ssc_names:
            ordered_ssc_names.append(ssc_name)

    # ---------------------------------------------------------
    # Super Sub Category -> Item Category
    #
    # Item Category is used only as an internal bridge.
    # It is not shown in the report.
    # ---------------------------------------------------------

    item_category_link_rows = []

    if ordered_ssc_names:
        item_category_link_rows = (
            frappe.qb.from_(ItemCategoryChild)
            .select(
                ItemCategoryChild.parent,
                ItemCategoryChild.item_category,
                ItemCategoryChild.idx,
            )
            .where(ItemCategoryChild.parent.isin(ordered_ssc_names))
            .orderby(ItemCategoryChild.idx)
            .run(as_dict=True)
        )

    item_category_names = []
    item_category_to_ssc = {}

    for row in item_category_link_rows:
        if row.item_category:
            if row.item_category not in item_category_names:
                item_category_names.append(row.item_category)

            if row.item_category not in item_category_to_ssc:
                item_category_to_ssc[row.item_category] = row.parent

    # Confirm Item Categories belong to company
    valid_item_category_rows = []

    if item_category_names:
        valid_item_category_rows = (
            frappe.qb.from_(ItemCategory)
            .select(ItemCategory.name)
            .where(ItemCategory.company == company)
            .where(ItemCategory.name.isin(item_category_names))
            .run(as_dict=True)
        )

    valid_item_category_names = []

    for row in valid_item_category_rows:
        if row.name not in valid_item_category_names:
            valid_item_category_names.append(row.name)

    # ---------------------------------------------------------
    # Item Category -> Sub Category Items
    # ---------------------------------------------------------

    mapped_item_rows = []

    if valid_item_category_names:
        mapped_item_rows = (
            frappe.qb.from_(SubCategoryItems)
            .select(
                SubCategoryItems.parent,
                SubCategoryItems.item_code,
                SubCategoryItems.item_name,
                SubCategoryItems.idx,
            )
            .where(SubCategoryItems.parent.isin(valid_item_category_names))
            .orderby(SubCategoryItems.idx)
            .run(as_dict=True)
        )

    item_codes = []
    item_name_map = {}
    item_to_ssc = {}
    item_to_category = {}
    ssc_item_map = {}

    for row in mapped_item_rows:
        item_code = row.item_code
        item_category = row.parent
        ssc_name = item_category_to_ssc.get(item_category)
        category_name = ssc_to_category.get(ssc_name)

        if item_code and ssc_name and category_name:
            if item_code not in item_codes:
                item_codes.append(item_code)

            if item_code not in item_name_map:
                item_name_map[item_code] = row.item_name or item_code

            if item_code not in item_to_ssc:
                item_to_ssc[item_code] = ssc_name

            if item_code not in item_to_category:
                item_to_category[item_code] = category_name

            if ssc_name not in ssc_item_map:
                ssc_item_map[ssc_name] = []

            if item_code not in ssc_item_map[ssc_name]:
                ssc_item_map[ssc_name].append(item_code)

    # ---------------------------------------------------------
    # Get submitted Sales Invoice Items
    # ---------------------------------------------------------

    sales_rows = []

    if item_codes:
        sales_rows = (
            frappe.qb.from_(SalesInvoice)
            .join(SalesInvoiceItem)
            .on(SalesInvoiceItem.parent == SalesInvoice.name)
            .select(
                SalesInvoice.posting_date,
                SalesInvoiceItem.item_code,
                SalesInvoiceItem.item_name,
                SalesInvoiceItem.qty,
                SalesInvoiceItem.base_net_amount,
            )
            .where(SalesInvoice.docstatus == 1)
            .where(SalesInvoice.company == company)
            .where(SalesInvoice.posting_date >= from_date)
            .where(SalesInvoice.posting_date <= to_date)
            .where(SalesInvoiceItem.item_code.isin(item_codes))
            .orderby(SalesInvoice.posting_date)
            .run(as_dict=True)
        )

    # ---------------------------------------------------------
    # Aggregate sales
    # ---------------------------------------------------------

    item_period_values = {}
    item_totals = {}

    ssc_period_values = {}
    ssc_totals = {}

    category_period_values = {}
    category_totals = {}

    sold_item_codes = []

    for row in sales_rows:
        item_code = row.item_code
        ssc_name = item_to_ssc.get(item_code)
        category_name = item_to_category.get(item_code)

        if item_code and ssc_name and category_name:
            sales_date = frappe.utils.getdate(row.posting_date)

            if group_by == "Daily":
                posting_period = sales_date

            elif group_by == "Weekly":
                posting_period = frappe.utils.add_days(
                    sales_date, 0 - sales_date.weekday()
                )

            else:
                posting_period = frappe.utils.get_first_day(sales_date)

            period_text = str(posting_period)

            value = row.qty or 0

            if measure == "Amount":
                value = row.base_net_amount or 0

            if item_code not in sold_item_codes:
                sold_item_codes.append(item_code)

            if row.item_name:
                item_name_map[item_code] = row.item_name

            # Item values
            if item_code not in item_period_values:
                item_period_values[item_code] = {}

            if period_text not in item_period_values[item_code]:
                item_period_values[item_code][period_text] = 0

            item_period_values[item_code][period_text] = (
                item_period_values[item_code][period_text] + value
            )

            if item_code not in item_totals:
                item_totals[item_code] = 0

            item_totals[item_code] = item_totals[item_code] + value

            # Super Sub Category values
            if ssc_name not in ssc_period_values:
                ssc_period_values[ssc_name] = {}

            if period_text not in ssc_period_values[ssc_name]:
                ssc_period_values[ssc_name][period_text] = 0

            ssc_period_values[ssc_name][period_text] = (
                ssc_period_values[ssc_name][period_text] + value
            )

            if ssc_name not in ssc_totals:
                ssc_totals[ssc_name] = 0

            ssc_totals[ssc_name] = ssc_totals[ssc_name] + value

            # Category values
            if category_name not in category_period_values:
                category_period_values[category_name] = {}

            if period_text not in category_period_values[category_name]:
                category_period_values[category_name][period_text] = 0

            category_period_values[category_name][period_text] = (
                category_period_values[category_name][period_text] + value
            )

            if category_name not in category_totals:
                category_totals[category_name] = 0

            category_totals[category_name] = category_totals[category_name] + value

    # ---------------------------------------------------------
    # Build final rows according to selected display level
    # ---------------------------------------------------------

    data = []

    for category_name in category_names:
        if category_name in category_totals:
            category_row = {
                "category": category_label_map.get(category_name, category_name),
                "super_sub_category": "",
                "item_code": "",
                "item_name": "CATEGORY TOTAL",
                "total": category_totals.get(category_name, 0),
                "indent": 0,
            }

            for period_date in period_dates:
                period_text = str(period_date)
                period_fieldname = period_field_map[period_text]

                category_row[period_fieldname] = category_period_values.get(
                    category_name, {}
                ).get(period_text, 0)

            data.append(category_row)

            if display_level != "Category Level":
                for ssc_name in ordered_ssc_names:
                    if (
                        ssc_to_category.get(ssc_name) == category_name
                        and ssc_name in ssc_totals
                    ):
                        ssc_row = {
                            "category": category_label_map.get(
                                category_name, category_name
                            ),
                            "super_sub_category": ssc_name,
                            "item_code": "",
                            "item_name": ("SUPER SUB CATEGORY TOTAL"),
                            "total": ssc_totals.get(ssc_name, 0),
                            "indent": 1,
                        }

                        for period_date in period_dates:
                            period_text = str(period_date)
                            period_fieldname = period_field_map[period_text]

                            ssc_row[period_fieldname] = ssc_period_values.get(
                                ssc_name, {}
                            ).get(period_text, 0)

                        data.append(ssc_row)

                        if display_level == "Item Level":
                            linked_items = ssc_item_map.get(ssc_name, [])

                            for item_code in linked_items:
                                if item_code in sold_item_codes:
                                    item_row = {
                                        "category": (
                                            category_label_map.get(
                                                category_name, category_name
                                            )
                                        ),
                                        "super_sub_category": (ssc_name),
                                        "item_code": item_code,
                                        "item_name": (
                                            item_name_map.get(item_code, item_code)
                                        ),
                                        "total": item_totals.get(item_code, 0),
                                        "indent": 2,
                                    }

                                    for period_date in period_dates:
                                        period_text = str(period_date)
                                        period_fieldname = period_field_map[period_text]

                                        item_row[period_fieldname] = (
                                            item_period_values.get(item_code, {}).get(
                                                period_text, 0
                                            )
                                        )

                                    data.append(item_row)

    # Rows repeat the same sales at each level, so total the categories only.
    if data:
        grand_total = {
            "category": "",
            "super_sub_category": "",
            "item_code": "",
            "item_name": "GRAND TOTAL",
            "total": sum(category_totals.values()),
            "indent": 0,
        }
        for period_text, period_fieldname in period_field_map.items():
            grand_total[period_fieldname] = sum(
                values.get(period_text, 0) for values in category_period_values.values()
            )
        data.append(grand_total)

    # The last value skips Frappe's own total row, which an upgraded custom report
    # keeps switched on and which would add the subtotals in again.
    return columns, data, None, None, None, True
