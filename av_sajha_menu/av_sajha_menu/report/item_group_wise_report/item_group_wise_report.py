import frappe


def execute(filters=None):
    filters = frappe._dict(filters or {})
    columns = [
        {
            "fieldname": "posting_date",
            "label": "Date",
            "fieldtype": "Date",
            "width": 100,
        },
        {
            "fieldname": "customer",
            "label": "Customer",
            "fieldtype": "Data",
            "width": 230,
        },
        {
            "fieldname": "invoice",
            "label": "Invoice No",
            "fieldtype": "Link",
            "options": "Sales Invoice",
            "width": 190,
        },
        {
            "fieldname": "item_group",
            "label": "Item Group",
            "fieldtype": "Link",
            "options": "Item Group",
            "width": 150,
        },
        {
            "fieldname": "currency",
            "label": "Currency",
            "fieldtype": "Link",
            "options": "Currency",
            "width": 100,
        },
        {"fieldname": "qty", "label": "Qty", "fieldtype": "Float", "width": 100},
        {
            "fieldname": "excl_vat",
            "label": "Amount (Excl VAT)",
            "fieldtype": "Currency",
            "options": "currency",
            "width": 160,
        },
        {
            "fieldname": "vat_amount",
            "label": "VAT Amount",
            "fieldtype": "Currency",
            "options": "currency",
            "width": 130,
        },
        {
            "fieldname": "incl_vat",
            "label": "Total Amount (Incl VAT)",
            "fieldtype": "Currency",
            "options": "currency",
            "width": 170,
        },
    ]

    data = []

    company = filters.get("company")

    time_span = filters.get("time_span") or "Today"

    selected_from_date = filters.get("from_date")
    selected_to_date = filters.get("to_date")

    today = frappe.utils.today()

    from_date = today
    to_date = today

    # ---------------------------------------------------------
    # DATE RANGE
    #
    # Time Span is stored as the report filter.
    # Actual From Date / To Date are calculated every time
    # the report executes.
    #
    # This makes scheduled reports dynamic.
    # ---------------------------------------------------------

    if time_span == "Today":
        from_date = today
        to_date = today

    elif time_span == "Yesterday":
        from_date = frappe.utils.add_days(today, -1)
        to_date = from_date

    elif time_span == "This Week":
        today_date = frappe.utils.getdate(today)
        weekday_number = today_date.weekday()

        from_date = frappe.utils.add_days(today, -weekday_number)

        to_date = frappe.utils.add_days(from_date, 6)

    elif time_span == "Last Week":
        today_date = frappe.utils.getdate(today)
        weekday_number = today_date.weekday()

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

    elif time_span in ("Period", "Custom Period"):
        if selected_from_date:
            from_date = selected_from_date

        if selected_to_date:
            to_date = selected_to_date

    else:
        frappe.throw("Unsupported Time Span: " + str(time_span))

    selected_item_group = filters.get("item_group")
    selected_mode_of_payment = filters.get("mode_of_payment")
    payment_not_defined = filters.get("payment_not_defined")

    SalesInvoice = frappe.qb.DocType("Sales Invoice")
    SalesInvoiceItem = frappe.qb.DocType("Sales Invoice Item")
    SalesInvoicePayment = frappe.qb.DocType("Sales Invoice Payment")
    ItemGroup = frappe.qb.DocType("Item Group")

    allowed_item_groups = []

    # ---------------------------------------------------------
    # ITEM GROUP FILTER
    # Includes selected parent Item Group and all descendants
    # ---------------------------------------------------------

    if selected_item_group:
        selected_group_rows = (
            frappe.qb.from_(ItemGroup)
            .select(ItemGroup.name, ItemGroup.lft, ItemGroup.rgt)
            .where(ItemGroup.name == selected_item_group)
            .run(as_dict=True)
        )

        if selected_group_rows:
            selected_group = selected_group_rows[0]

            descendant_rows = (
                frappe.qb.from_(ItemGroup)
                .select(ItemGroup.name)
                .where(ItemGroup.lft >= selected_group.get("lft"))
                .where(ItemGroup.rgt <= selected_group.get("rgt"))
                .orderby(ItemGroup.name)
                .run(as_dict=True)
            )

            for group_row in descendant_rows:
                group_name = group_row.get("name")

                if group_name and group_name not in allowed_item_groups:
                    allowed_item_groups.append(group_name)

    # ---------------------------------------------------------
    # MAIN SALES INVOICE + ITEM QUERY
    # ---------------------------------------------------------

    query = (
        frappe.qb.from_(SalesInvoice)
        .join(SalesInvoiceItem)
        .on(SalesInvoiceItem.parent == SalesInvoice.name)
        .select(
            SalesInvoice.name,
            SalesInvoice.posting_date,
            SalesInvoice.customer,
            SalesInvoice.currency,
            SalesInvoice.net_total,
            SalesInvoice.total_taxes_and_charges,
            SalesInvoiceItem.item_group,
            SalesInvoiceItem.stock_qty,
            SalesInvoiceItem.net_amount,
        )
        .where(SalesInvoice.docstatus == 1)
        .where(SalesInvoiceItem.item_group != "")
    )

    if company:
        query = query.where(SalesInvoice.company == company)

    if from_date:
        query = query.where(SalesInvoice.posting_date >= from_date)

    if to_date:
        query = query.where(SalesInvoice.posting_date <= to_date)

    if allowed_item_groups:
        query = query.where(SalesInvoiceItem.item_group.isin(allowed_item_groups))
    elif selected_item_group:
        query = query.where(SalesInvoiceItem.item_group == selected_item_group)

    rows = (
        query.orderby(SalesInvoiceItem.item_group)
        .orderby(SalesInvoice.currency)
        .orderby(SalesInvoice.posting_date)
        .orderby(SalesInvoice.name)
        .run(as_dict=True)
    )

    # ---------------------------------------------------------
    # MODE OF PAYMENT FILTER
    #
    # Rules:
    #
    # 1. If Mode of Payment is selected:
    #       include invoices containing that payment mode.
    #
    # 2. If Payment Not Defined is checked:
    #       include invoices having no payment row
    #       OR only blank Mode of Payment rows.
    #
    # 3. If both are selected:
    #       selected payment mode OR payment not defined.
    #
    # Important:
    # Payment table is queried separately to avoid multiplying
    # Sales Invoice Item rows when invoices have multiple payments.
    # ---------------------------------------------------------

    if selected_mode_of_payment or payment_not_defined:
        invoice_names = []

        for row in rows:
            invoice_name = row.get("name")

            if invoice_name and invoice_name not in invoice_names:
                invoice_names.append(invoice_name)

        payment_rows = []

        if invoice_names:
            payment_rows = (
                frappe.qb.from_(SalesInvoicePayment)
                .select(SalesInvoicePayment.parent, SalesInvoicePayment.mode_of_payment)
                .where(SalesInvoicePayment.parent.isin(invoice_names))
                .run(as_dict=True)
            )

        invoice_payment_map = {}

        for payment_row in payment_rows:
            invoice_name = payment_row.get("parent")
            mode_of_payment = payment_row.get("mode_of_payment")

            if invoice_name not in invoice_payment_map:
                invoice_payment_map[invoice_name] = []

            if (
                mode_of_payment
                and mode_of_payment not in invoice_payment_map[invoice_name]
            ):
                invoice_payment_map[invoice_name].append(mode_of_payment)

        filtered_rows = []

        for row in rows:
            invoice_name = row.get("name")

            invoice_modes = invoice_payment_map.get(invoice_name) or []

            include_row = 0

            # Selected Mode of Payment
            if selected_mode_of_payment:
                if selected_mode_of_payment in invoice_modes:
                    include_row = 1

            # No payment / blank mode of payment
            if payment_not_defined:
                if not invoice_modes:
                    include_row = 1

            if include_row:
                filtered_rows.append(row)

        rows = filtered_rows

    # ---------------------------------------------------------
    # AGGREGATION MAPS
    # ---------------------------------------------------------

    invoice_group_map = {}
    item_group_currency_totals = {}
    grand_currency_totals = {}
    item_group_names = []

    # ---------------------------------------------------------
    # PROCESS DETAIL ROWS
    # ---------------------------------------------------------

    for row in rows:
        item_group = row.get("item_group")
        invoice = row.get("name")
        currency = row.get("currency")

        if item_group and item_group not in item_group_names:
            item_group_names.append(item_group)

        grouping_key = item_group + "||" + currency + "||" + invoice

        subtotal_key = item_group + "||" + currency

        net_total = row.get("net_total") or 0
        total_taxes = row.get("total_taxes_and_charges") or 0

        tax_ratio = 0

        if net_total:
            tax_ratio = total_taxes / net_total

        qty = row.get("stock_qty") or 0
        excl_vat = row.get("net_amount") or 0

        vat_amount = excl_vat * tax_ratio
        incl_vat = excl_vat + vat_amount

        # -----------------------------------------------------
        # INVOICE + ITEM GROUP
        # -----------------------------------------------------

        if grouping_key not in invoice_group_map:
            invoice_group_map[grouping_key] = {
                "posting_date": row.get("posting_date"),
                "customer": row.get("customer"),
                "invoice": invoice,
                "item_group": item_group,
                "currency": currency,
                "qty": 0,
                "excl_vat": 0,
                "vat_amount": 0,
                "incl_vat": 0,
            }

        invoice_group_map[grouping_key]["qty"] = (
            invoice_group_map[grouping_key].get("qty") or 0
        ) + qty

        invoice_group_map[grouping_key]["excl_vat"] = (
            invoice_group_map[grouping_key].get("excl_vat") or 0
        ) + excl_vat

        invoice_group_map[grouping_key]["vat_amount"] = (
            invoice_group_map[grouping_key].get("vat_amount") or 0
        ) + vat_amount

        invoice_group_map[grouping_key]["incl_vat"] = (
            invoice_group_map[grouping_key].get("incl_vat") or 0
        ) + incl_vat

        # -----------------------------------------------------
        # ITEM GROUP + CURRENCY TOTAL
        # -----------------------------------------------------

        if subtotal_key not in item_group_currency_totals:
            item_group_currency_totals[subtotal_key] = {
                "item_group": item_group,
                "currency": currency,
                "qty": 0,
                "excl_vat": 0,
                "vat_amount": 0,
                "incl_vat": 0,
            }

        item_group_currency_totals[subtotal_key]["qty"] = (
            item_group_currency_totals[subtotal_key].get("qty") or 0
        ) + qty

        item_group_currency_totals[subtotal_key]["excl_vat"] = (
            item_group_currency_totals[subtotal_key].get("excl_vat") or 0
        ) + excl_vat

        item_group_currency_totals[subtotal_key]["vat_amount"] = (
            item_group_currency_totals[subtotal_key].get("vat_amount") or 0
        ) + vat_amount

        item_group_currency_totals[subtotal_key]["incl_vat"] = (
            item_group_currency_totals[subtotal_key].get("incl_vat") or 0
        ) + incl_vat

        # -----------------------------------------------------
        # GRAND TOTAL BY CURRENCY
        # -----------------------------------------------------

        if currency not in grand_currency_totals:
            grand_currency_totals[currency] = {
                "qty": 0,
                "excl_vat": 0,
                "vat_amount": 0,
                "incl_vat": 0,
            }

        grand_currency_totals[currency]["qty"] = (
            grand_currency_totals[currency].get("qty") or 0
        ) + qty

        grand_currency_totals[currency]["excl_vat"] = (
            grand_currency_totals[currency].get("excl_vat") or 0
        ) + excl_vat

        grand_currency_totals[currency]["vat_amount"] = (
            grand_currency_totals[currency].get("vat_amount") or 0
        ) + vat_amount

        grand_currency_totals[currency]["incl_vat"] = (
            grand_currency_totals[currency].get("incl_vat") or 0
        ) + incl_vat

    # ---------------------------------------------------------
    # SORT ITEM GROUPS
    # ---------------------------------------------------------

    item_group_names.sort()

    # ---------------------------------------------------------
    # BUILD REPORT OUTPUT
    # ---------------------------------------------------------

    for item_group in item_group_names:
        group_rows = []
        group_currencies = []

        for grouping_key in invoice_group_map:
            detail_row = invoice_group_map.get(grouping_key)

            if detail_row and detail_row.get("item_group") == item_group:
                group_rows.append(detail_row)

                row_currency = detail_row.get("currency")

                if row_currency and row_currency not in group_currencies:
                    group_currencies.append(row_currency)

        group_currencies.sort()

        # -----------------------------------------------------
        # EACH CURRENCY
        # -----------------------------------------------------

        for currency in group_currencies:
            currency_rows = []

            for detail_row in group_rows:
                if detail_row.get("currency") == currency:
                    currency_rows.append(detail_row)

            # -------------------------------------------------
            # ORDER BY DATE + INVOICE
            # -------------------------------------------------

            ordered_rows = []

            while currency_rows:
                earliest_row = None

                for detail_row in currency_rows:
                    if not earliest_row:
                        earliest_row = detail_row

                    else:
                        current_date = detail_row.get("posting_date")
                        earliest_date = earliest_row.get("posting_date")

                        if current_date and earliest_date:
                            if current_date < earliest_date:
                                earliest_row = detail_row

                            elif current_date == earliest_date:
                                if (detail_row.get("invoice") or "") < (
                                    earliest_row.get("invoice") or ""
                                ):
                                    earliest_row = detail_row

                        elif current_date and not earliest_date:
                            earliest_row = detail_row

                ordered_rows.append(earliest_row)
                currency_rows.remove(earliest_row)

            # -------------------------------------------------
            # DETAIL ROWS
            # -------------------------------------------------

            for detail_row in ordered_rows:
                data.append(
                    {
                        "posting_date": detail_row.get("posting_date"),
                        "customer": detail_row.get("customer"),
                        "invoice": detail_row.get("invoice"),
                        "item_group": detail_row.get("item_group"),
                        "currency": detail_row.get("currency"),
                        "qty": detail_row.get("qty"),
                        "excl_vat": detail_row.get("excl_vat"),
                        "vat_amount": detail_row.get("vat_amount"),
                        "incl_vat": detail_row.get("incl_vat"),
                    }
                )

            # -------------------------------------------------
            # ITEM GROUP SUBTOTAL
            # -------------------------------------------------

            subtotal_key = item_group + "||" + currency

            group_total = item_group_currency_totals.get(subtotal_key)

            if group_total:
                data.append(
                    {
                        "posting_date": None,
                        "customer": item_group.upper() + " - TOTAL :",
                        "invoice": None,
                        "item_group": None,
                        "currency": currency,
                        "qty": group_total.get("qty"),
                        "excl_vat": group_total.get("excl_vat"),
                        "vat_amount": group_total.get("vat_amount"),
                        "incl_vat": group_total.get("incl_vat"),
                    }
                )

    # ---------------------------------------------------------
    # GRAND TOTALS
    # ---------------------------------------------------------

    grand_currencies = []

    for currency in grand_currency_totals:
        grand_currencies.append(currency)

    grand_currencies.sort()

    for currency in grand_currencies:
        currency_total = grand_currency_totals.get(currency)

        data.append(
            {
                "posting_date": None,
                "customer": "GRAND TOTAL :",
                "invoice": None,
                "item_group": None,
                "currency": currency,
                "qty": currency_total.get("qty"),
                "excl_vat": currency_total.get("excl_vat"),
                "vat_amount": currency_total.get("vat_amount"),
                "incl_vat": currency_total.get("incl_vat"),
            }
        )

    return columns, data
