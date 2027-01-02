import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import frappe
from frappe import _
from frappe.utils import cint, getdate, now_datetime

from gcc_wps.masters.constants import COUNTRY, EMPLOYEE, EMPLOYER, FORMAT, MAPPING, PROVIDER, SETTINGS
from gcc_wps.masters.locking import current_records
from gcc_wps.masters.permissions import company_grants


WPS_LINKS = {
    COUNTRY: {},
    PROVIDER: {},
    FORMAT: {"provider": PROVIDER, "supersedes_format": FORMAT},
    EMPLOYER: {"provider": PROVIDER},
    EMPLOYEE: {"employer_profile": EMPLOYER},
    MAPPING: {"export_format": FORMAT, "employer_profile": EMPLOYER},
}
DIRECT_CHILDREN = {
    PROVIDER: ((FORMAT, "provider"), (EMPLOYER, "provider")),
    FORMAT: ((MAPPING, "export_format"),),
    EMPLOYER: ((EMPLOYEE, "employer_profile"), (MAPPING, "employer_profile")),
}
DIRECTION_TYPES = {
    "earning": "Earning",
    "deduction": "Deduction",
    "employer_contribution": "Employer Contribution",
}


def reject(message):
    frappe.throw(_(message), frappe.ValidationError)


def invalid_link():
    reject("A linked record is unavailable or incompatible with this WPS configuration.")


def native_link(doctype, name, fields):
    """Load the current native relationship and apply its native read/select permissions."""
    if not name:
        invalid_link()
    row = frappe.db.get_value(doctype, name, ["name", *fields], as_dict=True, for_update=True)
    if not row or row.name != name:
        invalid_link()
    user = frappe.session.user
    if user != "Administrator" and not frappe.has_permission(
        doctype, "select", doc=name, user=user, ignore_share_permissions=True,
    ):
        invalid_link()
    return row


def wps_link(doctype, name):
    if not name:
        invalid_link()
    rows = current_records(doctype, {"name": name})
    if not rows or rows[0].name != name:
        invalid_link()
    row = rows[0]
    user = frappe.session.user
    if user != "Administrator" and doctype == EMPLOYER and row.company not in company_grants(user, EMPLOYER):
        invalid_link()
    return row


def dates_cover(parent, child):
    start = getdate(child.valid_from)
    if getdate(parent.valid_from) > start:
        return False
    if not parent.valid_to:
        return True
    return bool(child.valid_to and getdate(child.valid_to) <= getdate(parent.valid_to))


def overlaps(a, b):
    return (
        (not b.valid_to or getdate(a.valid_from) <= getdate(b.valid_to))
        and (not a.valid_to or getdate(b.valid_from) <= getdate(a.valid_to))
    )


def active_parent(parent, child):
    if cint(child.disabled):
        return
    if cint(parent.disabled) or not dates_cover(parent, child):
        invalid_link()
    if cint(parent.get("synthetic_only")) and not synthetic_permitted():
        invalid_link()


def synthetic_permitted():
    return cint(frappe.db.get_singles_dict(SETTINGS, for_update=True).get("allow_synthetic_formats"))


def check_country_parent(child, currency, date_basis=None):
    if cint(child.disabled):
        return
    rows = current_records(COUNTRY, {"country": child.country, "rule_family": "wage_protection", "disabled": 0})
    covering = [row for row in rows if dates_cover(row, child)]
    if len(covering) != 1:
        invalid_link()
    country = covering[0]
    active_parent(country, child)
    if currency != country.currency or (date_basis and date_basis != country.date_basis):
        invalid_link()


def validate_country(doc, previous, country):
    if not re.fullmatch("[A-Z]{2}", doc.country_code or "") or doc.country_code != (country.code or "").upper():
        reject("Country code must match the linked country's two-letter code.")
    try:
        ZoneInfo(doc.timezone or "")
    except (ValueError, ZoneInfoNotFoundError):
        reject("Timezone must be a valid IANA timezone.")
    if doc.date_basis == "owner_defined" and not re.search(
        r"(?im)^rationale:[ \t]*\S", doc.source_reference or "",
    ):
        reject("An owner-defined date basis requires a rationale in Source Reference.")
    if not cint(doc.disabled) and (not previous or cint(previous.disabled)):
        doc.approved_by = frappe.session.user
        doc.approved_on = now_datetime()


def validate_provider(doc):
    if doc.provider_type == "bank" and not doc.bank:
        invalid_link()
    if doc.bank:
        native_link("Bank", doc.bank, ())
        if doc.provider_type != "bank" and doc.channel_mode != "bank_managed":
            invalid_link()
    check_country_parent(doc, doc.currency)


def validate_provider_parent(doc):
    provider = wps_link(PROVIDER, doc.provider)
    if provider.country != doc.country or provider.currency != doc.currency:
        invalid_link()
    active_parent(provider, doc)
    check_country_parent(doc, doc.currency, doc.get("date_basis"))
    return provider


def validate_format(doc):
    validate_provider_parent(doc)
    if doc.evidence_digest and not re.fullmatch("[a-fA-F0-9]{64}", doc.evidence_digest):
        reject("Evidence Digest must be a SHA-256 hexadecimal digest.")
    if doc.supersedes_format:
        older = wps_link(FORMAT, doc.supersedes_format)
        if (
            older.name == doc.name
            or (older.country, older.provider, older.format_code) != (doc.country, doc.provider, doc.format_code)
            or older.version == doc.version
            or getdate(older.valid_from) > getdate(doc.valid_from)
        ):
            invalid_link()
        # A disabled draft may change its predecessor. Keep the chain acyclic
        # while the country-link scope excludes concurrent edits to the lineage.
        visited = {doc.name, older.name}
        while older.supersedes_format:
            if older.supersedes_format in visited:
                invalid_link()
            older = wps_link(FORMAT, older.supersedes_format)
            visited.add(older.name)


def validate_employer(doc, company):
    payer = native_link("Company", doc.payer_company, ("country", "is_group"))
    if payer.is_group or payer.country != doc.country or company.country != doc.country:
        invalid_link()
    account = native_link("Bank Account", doc.bank_account, ("company", "disabled", "account", "is_company_account"))
    if account.company != doc.payer_company or not cint(account.is_company_account) or cint(account.disabled):
        invalid_link()
    if account.account:
        ledger = native_link("Account", account.account, ("company", "account_currency", "disabled"))
        if ledger.company != doc.payer_company or cint(ledger.disabled) or (ledger.account_currency and ledger.account_currency != doc.currency):
            invalid_link()
    validate_provider_parent(doc)


def validate_employer_parent(doc, currency=None):
    employer = wps_link(EMPLOYER, doc.employer_profile)
    if (employer.company, employer.country) != (doc.company, doc.country):
        invalid_link()
    if currency and employer.currency != currency:
        invalid_link()
    active_parent(employer, doc)
    return employer


def validate_employee(doc):
    employee = native_link("Employee", doc.employee, ("company", "status", "date_of_joining", "relieving_date"))
    if (
        employee.company != doc.company
        or (not cint(doc.disabled) and employee.status != "Active" and not employee.relieving_date)
        or (employee.date_of_joining and getdate(doc.valid_from) < getdate(employee.date_of_joining))
        or (employee.relieving_date and (not doc.valid_to or getdate(doc.valid_to) > getdate(employee.relieving_date)))
    ):
        invalid_link()
    employer = validate_employer_parent(doc, doc.account_currency)
    provider = wps_link(PROVIDER, employer.provider)
    if provider.country != doc.country or provider.currency != doc.account_currency:
        invalid_link()
    active_parent(provider, doc)
    check_country_parent(doc, doc.account_currency)


def validate_mapping(doc):
    export_format = wps_link(FORMAT, doc.export_format)
    if export_format.country != doc.country:
        invalid_link()
    active_parent(export_format, doc)
    provider = wps_link(PROVIDER, export_format.provider)
    if provider.country != doc.country or provider.currency != export_format.currency:
        invalid_link()
    active_parent(provider, doc)
    check_country_parent(doc, export_format.currency, export_format.date_basis)
    if doc.employer_profile:
        employer = validate_employer_parent(doc, export_format.currency)
        if employer.provider != export_format.provider:
            invalid_link()

    component = native_link("Salary Component", doc.salary_component, ("type", "disabled"))
    component_types = (frappe.get_meta("Salary Component").get_field("type").options or "").splitlines()
    expected_type = DIRECTION_TYPES.get(doc.direction)
    if (
        cint(component.disabled)
        or component.type not in component_types
        or (expected_type and component.type != expected_type)
    ):
        invalid_link()


def validate_relationships(doc, previous):
    country = native_link("Country", doc.country, ("code",))
    currency_field = "account_currency" if doc.doctype == EMPLOYEE else "currency"
    if doc.meta.has_field(currency_field):
        currency = native_link("Currency", doc.get(currency_field), ("enabled",))
        if not cint(currency.enabled):
            invalid_link()

    company = None
    if doc.meta.has_field("company"):
        company = native_link("Company", doc.company, ("country", "is_group"))
        if company.is_group or company.country != doc.country:
            invalid_link()

    if doc.doctype == COUNTRY:
        validate_country(doc, previous, country)
    elif doc.doctype == PROVIDER:
        validate_provider(doc)
    elif doc.doctype == FORMAT:
        validate_format(doc)
    elif doc.doctype == EMPLOYER:
        validate_employer(doc, company)
    elif doc.doctype == EMPLOYEE:
        validate_employee(doc)
    elif doc.doctype == MAPPING:
        validate_mapping(doc)


def validate_dependents(doc, previous):
    if not previous:
        return
    if doc.doctype == COUNTRY:
        if previous.rule_family != "wage_protection" or cint(previous.disabled):
            return
        for child in current_records(PROVIDER, {"country": previous.country, "disabled": 0}):
            if not dates_cover(previous, child):
                continue
            if (
                cint(doc.disabled) or not dates_cover(doc, child) or doc.country != child.country
                or doc.currency != child.currency or doc.rule_family != "wage_protection"
                or doc.date_basis != previous.date_basis or doc.synthetic_only != previous.synthetic_only
            ):
                reject("An active WPS configuration depends on this record.")
        return

    if doc.doctype == FORMAT:
        for successor in current_records(FORMAT, {"supersedes_format": doc.name}):
            if (
                (doc.country, doc.provider, doc.format_code) != (successor.country, successor.provider, successor.format_code)
                or doc.version == successor.version
                or getdate(doc.valid_from) > getdate(successor.valid_from)
            ):
                reject("A WPS format version depends on this record's lineage.")

    for child_type, field in DIRECT_CHILDREN.get(doc.doctype, ()):
        for child in current_records(child_type, {field: doc.name, "disabled": 0}):
            if (
                cint(doc.disabled) or cint(previous.disabled) or not dates_cover(doc, child)
                or any(doc.get(field) != previous.get(field) for field in (
                    "country", "currency", "company", "provider", "synthetic_only",
                ))
            ):
                reject("An active WPS configuration depends on this record.")
