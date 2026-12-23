app_name = "av_sajha_menu"
app_title = "AV Sajha Menu"
app_publisher = "Aakvatech Limited"
app_description = "Company-scoped product hierarchy for Sajha Menu and ERPNext"
app_email = "info@aakvatech.com"

required_apps = ["erpnext", "sajha_menu"]

# A standard legacy save and a publish must never update the same menu concurrently.
doc_events = {
    doctype: {
        event: "av_sajha_menu.legacy_publish.guard_legacy_write"
        for event in ("before_validate", "on_trash", "before_rename")
    }
    for doctype in ("Category", "Sub Category", "Super Sub Category", "Item Category")
}

doc_events["Web Page"] = {
    "validate": "av_sajha_menu.offline_menu.validate_menu_web_page"
}

after_install = [
    "av_sajha_menu.offline_menu.ensure_menu_web_page",
    "av_sajha_menu.menu_setup.ensure_menu_setup_web_page",
    "av_sajha_menu.restaurant_pages.ensure_restaurant_pages",
]
after_migrate = [
    "av_sajha_menu.offline_menu.ensure_menu_web_page",
    "av_sajha_menu.menu_setup.ensure_menu_setup_web_page",
    "av_sajha_menu.restaurant_pages.ensure_restaurant_pages",
]

page_renderer = ["av_sajha_menu.offline_menu.RestaurantMenuPage"]
