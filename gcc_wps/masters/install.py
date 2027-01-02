import frappe
from frappe.utils.password import get_encryption_key

from gcc_wps.masters.constants import COUNTRY, EMPLOYEE, EMPLOYER, MAPPING, PROVIDER, SETTINGS


def initialize_masters():
    # Initialize the site secret during install/migration, not on concurrent writes.
    get_encryption_key()
    for doctype in (COUNTRY, PROVIDER, EMPLOYEE, MAPPING):
        table = f"tab{doctype}"
        if not frappe.db.has_index(table, "wps_unique_scope_start"):
            frappe.db.commit()
            frappe.db.sql(
                f"ALTER TABLE `{table}` ADD UNIQUE INDEX wps_unique_scope_start (scope_key, valid_from)"
            )
    for doctype, fields in (
        (COUNTRY, ["country_code"]),
        (EMPLOYER, ["company", "employer_code", "provider"]),
        (EMPLOYEE, ["country", "identity_type"]),
        (EMPLOYEE, ["company", "employer_profile", "employee"]),
        (MAPPING, ["company", "export_format", "salary_component", "direction"]),
    ):
        frappe.db.add_index(doctype, fields, "wps_" + "_".join(fields))

    existing = frappe.db.get_singles_dict(SETTINGS)
    defaults = ("production_formats_enabled", "production_environment", "allow_synthetic_formats")
    for fieldname in defaults:
        if fieldname not in existing:
            frappe.db.set_single_value(SETTINGS, fieldname, 0)
