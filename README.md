# AV Sajha Menu

The companion app adds a per-company product hierarchy in Frappe Desk. It links ERPNext Items and can preview and import a compatible Sajha Menu hierarchy.

## Install on a test site

Use Frappe and ERPNext v15 and a compatible checkout of the separately supplied `sajha_menu` app. The Frappe Cloud app path is the repository root, where `pyproject.toml` lives. On a v15 bench, add all three app repositories to the bench before installing the companion.

```sh
bench --site ph01-test.local install-app erpnext
bench --site ph01-test.local install-app sajha_menu
bench --site ph01-test.local install-app av_sajha_menu
bench --site ph01-test.local migrate
```

Run an install command only for an app absent from the test site. Give the catalog operator **Stock Manager** and **Stock User** and set Company User Permissions for their permitted companies. A **System Manager** with access to the company and legacy records runs the import. The site administrator supplies the dependency checkout and verifies its version and child-table schema before testing import.

## First use

1. In Desk, open **AV Sajha Menu** → **Product Hierarchy Tree**. Choose **Add Company** and select a test company.
2. Add a Category, Sub Category, Super Sub Category and Item Category in turn. Under Item Category, use **Add Child** to link an existing Item or **Create ERPNext Item** to set stock UOM, default warehouse, item tax template and an optional initial selling price. ERPNext permissions still apply. Open **Item Prices** from a saved product node to maintain its prices in ERPNext.
3. Move a node by changing its parent on the form. Use **Move Up** or **Move Down** to order siblings, and **Duplicate** to copy a single node to a compatible parent. **Remove** delinks a leaf or removes an empty group. ERPNext Item and Item Price records remain available.
4. Open **Menu Hierarchy Overview**. Menu Products counts visible product nodes, including separate placements of the same ERPNext Item. Menu Groups counts visible Category through Item Category nodes and excludes company roots. The chart counts visible nodes by current level and offers a Company filter. These are current catalog counts without a date range. Open a card to drill down to the underlying node list.

## Legacy import and reconciliation

On a disposable company, choose **Preview Legacy Import**. Check the configured legacy table and link fields, names, display flags, images, ordering and shared placements against Sajha Menu. The preview identifies missing links, company mismatches, duplicate sibling names, scoped orphan masters and drift on previously imported paths. It reports when a legacy master has no company field for orphan detection. Resolve conflicts at their source and preview again. Apply only after the preview matches the legacy catalog.

The apply action rechecks the plan and inserts missing paths in a single request. Repeating an unchanged import creates zero records. Existing ERPNext Items and their prices remain referenced. Existing hierarchy nodes that diverge are listed for operator review, with no implicit overwrites or removals. During validation, keep legacy structure maintenance with the Sajha Menu administrator and re-run preview after any legacy edit. This draft imports from Sajha Menu and does not write structural changes back to its child tables.

## Acceptance on a disposable site

Run `bench --site ph01-test.local run-tests --app av_sajha_menu`. Re-run first use after a clean install and after migration from the actual base. The initial target branch is documentation-only, so the upgrade test starts from an existing Frappe/ERPNext/Sajha Menu site that has never installed the companion. Test a restricted operator against two companies, repeat import with unchanged data, then preview after a legacy reorder and a removed child row. Submit two simultaneous creates with the same sibling name and confirm only one saves. Trigger a failure after Item creation and confirm the request rolled back the new Item, price and node. Verify the Workspace, cards and dashboard as the restricted operator.
