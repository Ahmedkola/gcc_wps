import frappe
from frappe import _

from gcc_wps.masters.constants import (
    COMPANY_MASTERS,
    CONFIGURATION_MANAGER,
    COUNTRY,
    EMPLOYEE,
    EMPLOYER,
    FINANCE,
    FORMAT,
    GLOBAL_CATALOG,
    MASTERS,
    MAPPING,
    OPERATORS,
    PROVIDER,
)


def company_grants(user, doctype, *, current=False):
    """Read exact Company grants, without the native tree descendant expansion."""
    grant = frappe.qb.DocType("User Permission")
    query = (
        frappe.qb.from_(grant)
        .select(grant.for_value)
        .where(
            (grant.user == user)
            & (grant.allow == "Company")
            & ((grant.applicable_for == doctype) | (grant.applicable_for == "") | grant.applicable_for.isnull())
        )
    )
    if current:
        query = query.for_update()
    return {row[0] for row in query.run()}


def allowed_role(doctype, user, operation):
    if user == "Administrator":
        return True
    roles = set(frappe.get_roles(user))
    if "System Manager" in roles:
        return False
    if operation in ("read", "write", "create", "select") and CONFIGURATION_MANAGER in roles:
        return True
    if operation == "select" and doctype in GLOBAL_CATALOG:
        return bool(roles & OPERATORS)
    if operation in ("read", "select") and doctype in COMPANY_MASTERS:
        readers = OPERATORS if doctype == EMPLOYER else OPERATORS - {FINANCE}
        return bool(roles & readers)
    return False


def has_permission(doc, ptype="read", user=None, **kwargs):
    user = user or frappe.session.user
    if user == "Administrator":
        return True
    if not allowed_role(doc.doctype, user, ptype):
        return False
    if doc.doctype in COMPANY_MASTERS:
        if doc.company not in company_grants(user, doc.doctype):
            return False
        if ptype in ("read", "select") and doc.doctype in (EMPLOYEE, MAPPING) and doc.employer_profile:
            return frappe.db.get_value(EMPLOYER, doc.employer_profile, "company") == doc.company
        return True
    return True


def assert_write(doc, previous=None):
    operation = "write" if previous else "create"
    if not has_permission(doc, operation):
        frappe.throw(_("You do not have permission to change this WPS configuration."), frappe.PermissionError)
    if previous and not has_permission(previous, "write"):
        frappe.throw(_("You do not have permission to change this WPS configuration."), frappe.PermissionError)


def sql_names(names):
    return ", ".join(frappe.db.escape(name, percent=False) for name in sorted(names))


def scope_condition(doctype, user=None):
    user = user or frappe.session.user
    if user == "Administrator":
        return ""
    if not allowed_role(doctype, user, "select"):
        return "1=0"
    table = f"`tab{doctype}`"
    if doctype in COMPANY_MASTERS:
        companies = company_grants(user, doctype)
        if not companies:
            return "1=0"
        condition = f"{table}.company IN ({sql_names(companies)})"
        if doctype in (EMPLOYEE, MAPPING):
            employer_condition = (
                f"EXISTS (SELECT 1 FROM `tab{EMPLOYER}` AS employer "
                f"WHERE employer.name = {table}.employer_profile AND employer.company = {table}.company)"
            )
            if doctype == MAPPING:
                employer_condition = f"({table}.employer_profile IS NULL OR {table}.employer_profile = '' OR {employer_condition})"
            condition += f" AND {employer_condition}"
        return condition
    if allowed_role(doctype, user, "read"):
        return ""

    # The native Link lookup uses a separate, safe projection. Query conditions
    # keep general lists and reports of the select-only catalog closed.
    return "1=0"


def country_query(user=None):
    return scope_condition(COUNTRY, user)


def provider_query(user=None):
    return scope_condition(PROVIDER, user)


def format_query(user=None):
    return scope_condition(FORMAT, user)


def employer_query(user=None):
    return scope_condition(EMPLOYER, user)


def employee_query(user=None):
    return scope_condition(EMPLOYEE, user)


def mapping_query(user=None):
    return scope_condition(MAPPING, user)


def defer_permission():
    # v15 has_controller_permissions stops at the first non-None result.
    # v16 evaluates every hook and stops only on a falsey result.
    return None if frappe.__version__.split(".", 1)[0] == "15" else True


def master_controller_permission(doc, ptype="read", user=None, **kwargs):
    return defer_permission() if has_permission(doc, ptype, user) else False


def bulk_update_permission(doc, **kwargs):
    from gcc_wps.batches.permissions import BATCH, LINE

    return False if doc.document_type in (*MASTERS, BATCH, LINE) else defer_permission()


def prevent_master_shares(doc, method=None):
    if doc.share_doctype in MASTERS:
        frappe.throw(_("WPS master permissions are managed through Company grants."), frappe.PermissionError)
