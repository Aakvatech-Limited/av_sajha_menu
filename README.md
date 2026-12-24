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
3. Move a node by changing its parent on the form. Use **Move Up** or **Move Down** to order siblings, and **Duplicate** to copy a single node to a compatible parent. **Delete** removes a leaf placement or an empty group. ERPNext Item and Item Price records remain available.
4. Open **Menu Hierarchy Overview**. Menu Products counts visible product nodes, including separate placements of the same ERPNext Item. Menu Groups counts visible Category through Item Category nodes and excludes company roots. The chart counts visible nodes by current level and offers a Company filter. These are current catalog counts without a date range. Open a card to drill down to the underlying node list.

## Legacy import and reconciliation

On a disposable company, choose **Preview Legacy Import**. Check the configured legacy table and link fields, names, display flags, images, ordering and shared placements against Sajha Menu. The preview identifies missing links, company mismatches, duplicate sibling names, scoped orphan masters and drift on previously imported paths. It reports when a legacy master has no company field for orphan detection. Resolve conflicts at their source and preview again. Apply only after the preview matches the legacy catalog.

Use the Tree menu’s **View List** action to search or work with records in Frappe’s standard List view.

Import and publish can run in either order. For changes made in Sajha Menu, choose **Preview Legacy Import**. Enable **Review updates and removals in the tree** to preview and confirm changes to existing placements. Import updates the title, display settings, order, and parent from legacy. When a moved placement has one identifiable match, it keeps its local node and menu-only fields. Removed imported placements can be deleted from the tree after review. Move or remove any local-only children first. ERPNext Items and legacy masters are preserved.

Unreferenced legacy masters are warnings and can be cleaned up independently from their standard forms, subject to existing permissions and link checks. A deleted or changed legacy link does not block a subsequent import. Both directions recheck the preview before applying and record the new legacy baseline.

### Publish to Sajha Menu

1. On a disposable site, verify the installed Sajha Menu checkout and its controllers. Verify the four child-table Link mappings and confirm that the storefront reads the legacy ordering and display flags. After these checks, set the site config `av_sajha_menu_legacy_writeback` to `1`. Preview is available before this setting is enabled.
2. Import the existing menu and open **Preview Legacy Publish**. Publish the first preview to establish a company baseline. Set **Sajha Menu Category Type** on newly created Category nodes when the legacy field requires a value and has no default.
3. Make tree edits, preview the exact legacy changes, and confirm. Publish creates missing category masters, writes links and ordering through the legacy controllers, reuses existing child rows where possible, and preserves extra child-row values on a move. Removing a branch placement delinks it. On a move, publish clears the obsolete link from a detached legacy parent when that master has no outside references. Retiring a top-level Category hides it and clears its hierarchy links. Masters, Items and Item Prices remain available.
4. If a legacy edit conflicts with the last baseline, publish pauses. Review the source change with the catalog owner. Restore the agreed values in Sajha Menu, or select **Review replacing legacy edits with the tree** and confirm the proposed changes. An externally referenced group can be republished only after its shared content is consistent or its changed placement uses a separate master. Use Import to bring later legacy edits into the tree. Both actions check the selected company's current hierarchy before writing.

Publish checks the preview token again under a transaction lock. Standard legacy saves, deletions and renames share that lock when write-back is enabled. Retry with a fresh preview if the database aborts a concurrent request. A failed permission, invalid legacy field, or controller error aborts the request. Only the reviewed company’s paths are written. The storefront's deployed field mapping and behavior must pass acceptance before rollout.

## Acceptance on a disposable site

Run `bench --site ph01-test.local run-tests --app av_sajha_menu`. Re-run first use after a clean install and after migration from the actual base. The initial target branch is documentation-only, so the upgrade test starts from an existing Frappe/ERPNext/Sajha Menu site that has never installed the companion. Test a restricted operator against two companies, repeat import with unchanged data, then preview after a legacy reorder and a removed child row. Submit two simultaneous creates with the same sibling name and confirm only one saves. Trigger a failure after Item creation and confirm the request rolled back the new Item, price and node. For legacy publishing, check that reorder and move preserve existing row fields, a competing legacy save is detected, a shared master referenced by another company is protected, and a failing controller leaves both hierarchies unchanged. Verify the Workspace, cards and dashboard as the restricted operator.


## Offline restaurant menu

The guest page is `https://<site>/restaurant-menu`. Install or migrate the app once to create its editable Web Page record. It uses **Menu Hierarchy Node** for all menu structure and content, and **Item Price** for rates. Finish building or importing the company hierarchy first. Set the title, Menu Description and Image on each Item placement and use **Show on Menu** to control visibility. Turning it off on a group also hides that branch. Product photos must be public local `/files/` image attachments. An Item Category’s photo fills in when its dish has no available photo. Dishes are grouped into collapsible Sub Category sections, with the first section in each Category open by default. Guests can turn on **Show category paths** to see the Sub Category, Super Sub Category and Item Category beneath each dish.

The published menu opens for the **Default Company** in **Global Defaults**. To offer another company, open its Company-level Menu Hierarchy Node and check **Publish Restaurant Menu**. Guests can switch using the Company picker at the top right. Each device can reopen previously downloaded companies offline. The selling price list comes from **Selling Settings**, with **Standard Selling** as the fallback. Only current, generic **Item Price** rows are shown. For items with multiple units, set **Menu Price UOM** on the Item placement.

### Edit the page from Desk

Open **Website → Web Page**, then open **Restaurant Menu** with route `restaurant-menu`. Edit **Main Section** as HTML and edit CSS under **Style**. The initial record contains the shipped layout and stylesheet. For offline styling, use system fonts or embed any custom font or decorative image in the page; external assets are fetched separately. Install and migration preserve existing edits.

Keep the existing menu element IDs in your HTML so the app can fill the menu and bind its controls. Keep the route `restaurant-menu`. A custom Web Page title takes precedence over the default company heading. Keep **Published** checked to serve the page and accept new syncs. The app supplies its own JavaScript for prices, rendering and offline sync.

### Save and sync

Open the page over HTTPS while online. The first visit downloads the menu and photos. Use **Sync menu** to refresh the device after tree or Web Page edits. Guests receive updated HTML and CSS on sync. Previously saved devices can continue showing the earlier design while offline. A failed sync keeps the last saved menu. Each browser saves its own copy. Private browsing, clearing site data, or browser storage eviction can clear that copy. Previously downloaded copies may remain readable after the online menu is unpublished.

For acceptance, open the menu while logged out, compare one category and its photos with the Product Hierarchy Tree, then reload with the network disabled. Reconnect, change one Item placement’s title or Image and edit the Web Page CSS, then use **Sync menu**. Verify the edit survives a second offline reload. From Desk, catalog operators can open **AV Sajha Menu → Offline Restaurant Menu**.

## Menu setup page

The staff page is `https://<site>/menu-setup`. Install or migrate the app once to create its Web Page record, **Menu Setup**. Users must be logged in; guests see a login link. The page works through the standard Frappe REST API, so each user's own DocType permissions apply to every record it reads or writes.

In one form, the page:

1. Creates a new Item or picks an existing one: Item Group, default UOM, optional tax template, valuation rate, Maintain Stock and UOM conversions. It also sets **Is Food Recipe** and **Is BOM Recipe**, and can create and submit a new default BOM from a list of ingredients.
2. Creates or updates the selling **Item Price** in the chosen Price List.
3. Places the item in the Sajha Menu Item Category → Super Sub Category → Sub Category → Category chain. It creates any level that does not exist, and an existing record fills in the levels above it.
4. Adds the Item Category to the selected **Restaurant names** menus.

The page shows a review of the planned changes before it saves. Steps run in order, and a failed step stops the run. Steps already saved stay saved. Pressing Save again skips work that is already done. New categories need an image, from the item image or their own upload. Uploaded images are public files.

The page needs the Sajha Menu DocTypes **Category**, **Sub Category**, **Super Sub Category**, **Item Category** and **Restaurant names**, and the Item fields `is_food_recipe` and `is_bom_recipe`. It writes these legacy records directly. When write-back is enabled, its saves are covered by the legacy write guard. To bring placements made here into the Product Hierarchy Tree, use **Preview Legacy Import**.

To edit the page, open **Website → Web Page → Menu Setup**. The shipped HTML, CSS and JavaScript are in `av_sajha_menu/public/menu-setup/`. Install and migration create the record only when no Web Page uses the route `menu-setup`, so existing Desk edits are preserved. To restore the shipped version, delete the record and run `bench --site <site> migrate`.

## Restaurant setup page

The page is `https://<site>/restaurant-setup`, for **System Managers**. It takes a restaurant from nothing to its first order in five steps:

1. **Restaurant:** company, store room, price list, floors, tables and printer IPs.
2. **Menu:** type dishes or paste rows from Excel (dish, section, price, cost). **Check** reports problems without saving. Saving creates the Item, Item Price, optional recipe BOM and the Sajha Menu category chain.
3. **Payments:** one POS Profile for the restaurant.
4. **Team:** logins, roles, Waiter Profiles and table assignments. Setup must have a POS Profile first.
5. **Opening stock:** a link to the stock page.

Each step saves completely or not at all. A dish that another restaurant already sells is shared at its current price, unless **Make a separate dish** is chosen. Changing the price of a shared dish changes it for every restaurant that sells it, and **Check** warns about this.

The menu step writes the Sajha Menu records directly. Use **Preview Legacy Import** to bring them into the Product Hierarchy Tree and the offline guest menu.

The fiscal device is asked for only when the POS Profile has the `electronic_fiscal_device` field, which CSF TZ adds.

## Restaurant stock page

The page is `https://<site>/restaurant-stock`. It records stock for a restaurant's store room:

| Choice | Document |
| --- | --- |
| I bought stock | Purchase Invoice with **Update Stock** |
| I found stock | Stock Entry, Material Receipt |
| I lost or wasted stock | Stock Entry, Material Issue |
| I counted my stock | Stock Reconciliation |

Documents are created with the user's own permissions, so a role also needs Create and Submit on the matching DocType. An entry above the restaurant's **Stock Approval Limit** stays in draft unless the user is a System Manager, Stock Manager or Accounts Manager. Users see only the companies allowed by their User Permissions and, on sites with CSF TZ, the **Company** on their User record.

Both pages are created on install and migration, with the custom fields they need. An existing Web Page with the same route is left unchanged. The shipped files are in `av_sajha_menu/public/restaurant-setup/` and `av_sajha_menu/public/restaurant-stock/`. To restore a shipped page, delete its Web Page and run `bench --site <site> migrate`.

## Sales reports

- **Daily Sales by Sub Category:** quantity or amount by Sub Category, Super Sub Category and Item, with daily, weekly or monthly columns.
- **Item Periodic Sales Analysis:** value or quantity per item, by week, month or quarter, with optional invoice detail.
- **Item Group Wise Report:** invoices by Item Group with VAT, subtotals per currency and a payment filter. VAT is shared across an invoice's items in proportion to their net amount.

These are standard reports. On a site that has a custom report with the same name, migration replaces it with this version, including its roles.
