# AV Sahja Menu — v15 backlog

## PH-01 Product Hierarchy (P0)
- [ ] Scaffold companion Frappe app av_sahja_menu for Frappe/ERPNext 15; verify sajha_menu dependency and actual metadata.
- [ ] Company-scoped NestedSet tree, generated IDs, company root, Category > Sub Category > Super Sub Category > Item Category > Item.
- [ ] Enforce fixed levels, immutable group/leaf status, no cycles, no cross-company moves, same-level reparenting, no duplicate siblings.
- [ ] Maintain underlying master links and child table mappings (sub_category/sub_category, ssc/ssc_name, item_category/item_category, items/item_code); preserve ordering and display attributes.
- [ ] Create or link ERPNext Item at leaf, maintain Item Price, UOM, warehouse, tax and flags; no destructive deletion of transacted/shared masters.
- [ ] Tree actions: add, edit, move, reorder, delete/delink, duplicate as child (one level, copy name and display settings), search.
- [ ] Idempotent import of existing hierarchy; preserve prices, images, flags, shared records; report orphans/conflicts; no silent merges.
- [ ] Prevent competing legacy structural edits or provide explicit reconciliation; handle shared master mappings safely and atomically.
- [ ] Role/company permission checks, API and concurrency tests, rollback tests.
- [ ] v15 Workspace/navigation, permission-safe product/group counts and level distribution; onboarding guide.
- [ ] Central CI, dependency validation, clean install, upgrade migration and first-use UAT on disposable v15 site.

## Release gate
Do not deploy before metadata, installation, migration, permissions and functional tests pass. Legacy app source and site metadata must be verified before enabling synchronization.
