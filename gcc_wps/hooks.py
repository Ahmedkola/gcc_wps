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
