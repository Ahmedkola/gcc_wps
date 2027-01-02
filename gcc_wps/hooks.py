from gcc_wps.masters.constants import (
    COMPANY_MASTERS as _COMPANY_MASTERS,
    GLOBAL_CATALOG as _GLOBAL_CATALOG,
    MASTERS as _MASTERS,
)


app_name = "gcc_wps"
app_title = "GCC Wage Protection System"
app_publisher = "GCC WPS Contributors"
app_description = "Wage Protection System exports and payment tracking for GCC payroll"
app_license = "GPL-3.0-only"

required_apps = ["frappe", "erpnext", "hrms"]

fixtures = [
    {
        "dt": "Role",
        "filters": [
            [
                "name",
                "in",
                [
                    "WPS Configuration Manager",
                    "WPS Payroll Maker",
                    "WPS Payroll Approver",
                    "WPS Finance",
                    "WPS Auditor",
                ],
            ]
        ],
    }
]

after_sync = "gcc_wps.masters.install.initialize_masters"
after_migrate = "gcc_wps.masters.install.initialize_masters"

has_permission = {
    **dict.fromkeys(_MASTERS, "gcc_wps.masters.permissions.master_controller_permission"),
    "Bulk Update": "gcc_wps.masters.permissions.bulk_update_permission",
}
permission_query_conditions = {
    doctype: f"gcc_wps.masters.permissions.{handler}_query"
    for doctype, handler in zip(
        (*_GLOBAL_CATALOG, *_COMPANY_MASTERS),
        ("country", "provider", "format", "employer", "employee", "mapping"),
        strict=True,
    )
}
doc_events = {"DocShare": {"validate": "gcc_wps.masters.permissions.prevent_master_shares"}}

standard_queries = dict.fromkeys(
    (*_GLOBAL_CATALOG, *_COMPANY_MASTERS), "gcc_wps.masters.routes.search_master"
)
override_whitelisted_methods = {
    "frappe.desk.doctype.bulk_update.bulk_update.submit_cancel_or_update_docs":
        "gcc_wps.masters.routes.submit_cancel_or_update_docs"
}

auth_hooks = ["gcc_wps.masters.routes.enforce_request_projection"]
doctype_js = dict.fromkeys(
    ("WPS Export Format", *_COMPANY_MASTERS), "public/js/master_links.js"
)

has_permission["WPS Batch"] = "gcc_wps.batches.permissions.batch_permission"
permission_query_conditions["WPS Batch"] = "gcc_wps.batches.permissions.batch_query"
doc_events["DocShare"]["validate"] = [
    "gcc_wps.masters.permissions.prevent_master_shares",
    "gcc_wps.batches.permissions.prevent_shares",
]
doc_events["File"] = dict.fromkeys(
    ("before_insert", "before_validate", "on_trash"), "gcc_wps.batches.permissions.protect_file"
)
doctype_js.update({
    "Payroll Entry": "public/js/payroll_entry.js",
    "WPS Batch": "public/js/wps_batch.js",
})
