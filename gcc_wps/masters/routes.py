import re

import frappe
from frappe import _
from frappe.desk.doctype.bulk_update.bulk_update import submit_cancel_or_update_docs as core_bulk
from frappe.utils import cint, getdate

from gcc_wps.batches.permissions import BATCH, LINE, deny
from gcc_wps.masters.constants import (
    COMPANY_MASTERS,
    COUNTRY,
    EMPLOYEE,
    EMPLOYER,
    FORMAT,
    GLOBAL_CATALOG,
    MAPPING,
    MASTERS,
    PROVIDER,
    SAFE_LABELS,
    SENSITIVE_FIELDS,
    SETTINGS,
)
from gcc_wps.masters.permissions import allowed_role, company_grants


LOOKUP_FILTERS = {
    COUNTRY: ("country", "rule_family"),
    PROVIDER: ("country",),
    FORMAT: ("country", "provider", "format_code"),
    EMPLOYER: ("company", "country", "provider"),
    EMPLOYEE: ("company", "country", "employer_profile", "employee"),
    MAPPING: ("company", "country", "employer_profile", "export_format", "salary_component"),
}


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_master(doctype, txt, searchfield, start, page_len, filters, as_dict=False, **kwargs):
    """Native Link search with an allowlisted projection and explicit company/date context."""
    if doctype not in SAFE_LABELS:
        return []
    user = frappe.session.user
    if not allowed_role(doctype, user, "select") or not frappe.has_permission(doctype, "select"):
        frappe.throw(_("You do not have permission to select this WPS master."), frappe.PermissionError)

    filters = frappe.parse_json(filters) if isinstance(filters, str) else filters
    if filters is None:
        filters = {}
    if not isinstance(filters, dict):
        return []
    if set(filters) - set(LOOKUP_FILTERS[doctype]) - {"company", "as_of_date"}:
        return []
    if any(not isinstance(value, str) for value in filters.values()):
        return []

    record = frappe.qb.DocType(doctype).as_("wps_lookup")
    labels = SAFE_LABELS[doctype]
    query = frappe.qb.from_(record).select(record.name, *(record[field] for field in labels))
    for key in LOOKUP_FILTERS[doctype]:
        if filters.get(key):
            query = query.where(record[key] == filters[key])

    grants = None if user == "Administrator" else company_grants(user, doctype)
    company = filters.get("company")
    if doctype in COMPANY_MASTERS and grants is not None:
        if not grants or (company and company not in grants):
            return []
        query = query.where(record.company.isin(sorted(grants)))
    if doctype in (EMPLOYEE, MAPPING):
        employer = frappe.qb.DocType(EMPLOYER).as_("scoped_employer")
        employers = frappe.qb.from_(employer).select(employer.name).where(employer.company == record.company)
        scoped = record.employer_profile.isin(employers)
        if doctype == MAPPING:
            scoped |= record.employer_profile.isnull() | (record.employer_profile == "")
        query = query.where(scoped)

    catalog_select_only = doctype in GLOBAL_CATALOG and not allowed_role(doctype, user, "read")
    if catalog_select_only:
        date = filters.get("as_of_date")
        if not company or company not in grants or not date:
            return []
        date = getdate(date)
        native_company = frappe.qb.DocType("Company")
        selected_country = (
            frappe.qb.from_(native_company).select(native_company.country).where(native_company.name == company)
        )
        query = query.where(record.country.isin(selected_country))
        synthetic = cint(frappe.db.get_single_value(SETTINGS, "allow_synthetic_formats", cache=False))
        query = query.where(effective(record, date, synthetic))
        if doctype in (PROVIDER, FORMAT):
            employer = frappe.qb.DocType(EMPLOYER).as_("wps_channel_employer")
            channels = (
                frappe.qb.from_(employer).select(employer.provider)
                .where((employer.company == company) & effective(employer, date, synthetic))
            )
            provider_name = record.name if doctype == PROVIDER else record.provider
            query = query.where(provider_name.isin(channels))
            if doctype == FORMAT:
                provider = frappe.qb.DocType(PROVIDER).as_("wps_channel_provider")
                providers = frappe.qb.from_(provider).select(provider.name).where(effective(provider, date, synthetic))
                query = query.where(record.provider.isin(providers))

        if doctype in (PROVIDER, FORMAT):
            country = frappe.qb.DocType(COUNTRY).as_("wps_channel_country")
            countries = (
                frappe.qb.from_(country).select(country.country)
                .where((country.rule_family == "wage_protection") & effective(country, date, synthetic))
            )
            query = query.where(record.country.isin(countries))

    text_filter = f"%{txt}%"
    match = record.name.like(text_filter)
    for field in labels:
        match |= record[field].like(text_filter)
    return (
        query.where(match).orderby(record[labels[0]], record.name)
        .limit(min(page_len, 100)).offset(start).run(as_dict=as_dict)
    )


def effective(record, date, synthetic):
    condition = (
        (record.disabled == 0) & (record.valid_from <= date)
        & (record.valid_to.isnull() | (record.valid_to >= date))
    )
    if not synthetic:
        condition &= record.synthetic_only == 0
    return condition


@frappe.whitelist(methods=["POST"])
def submit_cancel_or_update_docs(doctype, docnames, action="submit", data=None, task_id=None):
    if doctype in (BATCH, LINE):
        deny()
    if doctype not in MASTERS:
        return core_bulk(doctype, docnames, action, data, task_id)

    docnames = frappe.parse_json(docnames)
    if not isinstance(docnames, list) or any(not isinstance(name, str) for name in docnames):
        frappe.throw(_("Document names must be a list of strings."))
    if len(docnames) > 500:
        frappe.throw(_("Bulk operations only support up to 500 documents."))
    if action != "update" or not allowed_role(doctype, frappe.session.user, "write"):
        return docnames
    data = frappe.parse_json(data) if data else {}
    if not isinstance(data, dict):
        frappe.throw(_("Bulk update values must be an object."))
    if len(docnames) < 20:
        return update_master_rows(doctype, docnames, data, task_id)
    frappe.msgprint(_("Bulk operation is enqueued in background."), alert=True)
    frappe.enqueue(
        run_queued_update, queue="short", timeout=1000, doctype=doctype,
        docnames=docnames, data=data, task_id=task_id, actor=frappe.session.user,
    )


def run_queued_update(doctype, docnames, data, task_id, actor):
    # Some Frappe worker retry paths omit the initiating session user. An
    # unexpected session must not acquire greater WPS permissions on retry.
    if frappe.session.user != actor or not frappe.db.get_value("User", actor, "enabled"):
        return docnames
    return update_master_rows(doctype, docnames, data, task_id)


def update_master_rows(doctype, docnames, data, task_id=None):
    """Preserve Frappe's per-row commit and initiating-user permission checks."""
    if doctype not in MASTERS:
        return docnames
    fields = {df.fieldname for df in frappe.get_meta(doctype).fields}
    if not set(data) <= fields:
        return docnames
    failed = []
    for index, name in enumerate(docnames, 1):
        try:
            doc = frappe.get_doc(doctype, name)
            doc.check_permission("write")
            doc.update(data)
            doc.save()
            frappe.db.commit()
        except (frappe.ValidationError, frappe.PermissionError, frappe.DoesNotExistError):
            frappe.db.rollback()
            frappe.clear_messages()
            failed.append(name)
        else:
            frappe.publish_progress(
                percent=index * 100 // len(docnames),
                title=_("Updating WPS configuration"),
                description=name,
                task_id=task_id,
            )
    return failed


def enforce_request_projection():
    """Reject explicit restricted projections on WPS HTTP list/value routes."""
    if frappe.session.user == "Guest":
        return
    path = frappe.request.path.strip("/").split("/")
    args = frappe.form_dict
    method = args.get("cmd")
    doctype = None
    if path[:2] == ["api", "resource"] or path[:3] in (["api", "v1", "resource"], ["api", "v2", "document"]):
        index = 2 if path[1] == "resource" else 3
        if len(path) <= index or frappe.request.method not in ("GET", "QUERY"):
            return
        doctype = path[index]
    elif "method" in path:
        method = ".".join(path[path.index("method") + 1:])
    if method in ("frappe.desk.search.search_link", "frappe.desk.search.search_widget"):
        target = args.get("doctype")
        if target in SAFE_LABELS and not allowed_role(target, frappe.session.user, "select"):
            frappe.throw(_("You do not have permission to select this WPS master."), frappe.PermissionError)
        return
    if method in (
        "frappe.client.get_list", "frappe.client.get_value",
        "frappe.desk.reportview.get", "frappe.desk.reportview.get_list", "frappe.desk.reportview.get_count",
    ):
        doctype = args.get("doctype")
    if doctype == LINE:
        deny()
    if doctype == BATCH:
        args.pop("expand", None)
        args.pop("expand_links", None)
        projection = args.get("fields") or args.get("fieldname")
        if projection and re.search(r"\bsnapshot\b", str(projection), re.IGNORECASE):
            deny()
        return
    if doctype not in MASTERS:
        return

    # WPS master links remain references. The target document is available
    # separately through its own permissions.
    args.pop("expand", None)
    args.pop("expand_links", None)
    if allowed_role(doctype, frappe.session.user, "write"):
        return
    restricted = SENSITIVE_FIELDS.get(doctype, ())
    if not restricted:
        return
    projection = args.get("fields") or args.get("fieldname")
    if not projection:
        return
    # Native field checks still handle filters, joins, expressions and '*'.
    if any(re.search(rf"\b{field}\b", str(projection), re.IGNORECASE) for field in restricted):
        frappe.throw(_("A requested WPS field is restricted."), frappe.PermissionError)
