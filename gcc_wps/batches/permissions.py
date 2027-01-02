from contextlib import contextmanager
from contextvars import ContextVar

import frappe
from frappe import _

from gcc_wps.batches.adcb import FILENAME as ADCB_FILENAME
from gcc_wps.masters.permissions import company_grants, defer_permission, sql_names

BATCH = "WPS Batch"
LINE = "WPS Batch Line"
MAKER = "WPS Payroll Maker"
APPROVER = "WPS Payroll Approver"
READERS = {MAKER, APPROVER, "WPS Finance", "WPS Auditor"}
_internal_write = ContextVar("wps_batch_internal_write", default=None)


def deny():
    frappe.throw(_("You do not have permission for this WPS operation."), frappe.PermissionError)


def companies(user, roles=READERS, *, current=False):
    assigned = set(frappe.get_roles(user))
    if user == "Administrator" or "System Manager" in assigned or not assigned.intersection(roles):
        return set()
    return company_grants(user, BATCH, current=current)


def batch_query(user=None):
    scope = companies(user or frappe.session.user)
    return f"`tabWPS Batch`.company IN ({sql_names(scope)})" if scope else "1=0"


def batch_permission(doc, ptype="read", user=None, **kwargs):
    if ptype in ("read", "select") and doc.company in companies(user or frappe.session.user):
        return defer_permission()
    return False


@contextmanager
def internal_write(doc):
    token = _internal_write.set(doc)
    try:
        yield
    finally:
        _internal_write.reset(token)


def require_internal(doc, method=None):
    if _internal_write.get() is not doc:
        deny()


def protect_file(doc, method=None):
    previous = doc.get_doc_before_save()
    if any(protected_file(row) for row in (doc, previous) if row):
        require_internal(doc)


def protected_file(doc):
    file_url = doc.file_url or ""
    return (
        doc.attached_to_doctype == BATCH
        or (doc.file_name or "").startswith("wps-synthetic-")
        or file_url.startswith("/private/files/wps-synthetic-")
        or (file_url.startswith("/private/files/") and ADCB_FILENAME.fullmatch(file_url.rsplit("/", 1)[-1])
            and frappe.db.exists("File", {"file_url": file_url, "attached_to_doctype": BATCH}))
    )


def prevent_shares(doc, method=None):
    if doc.share_doctype in (BATCH, LINE):
        deny()
    if doc.share_doctype == "File" and frappe.db.get_value(
        "File", doc.share_name, "attached_to_doctype"
    ) == BATCH:
        deny()


def native(doctype, name, company):
    # Authorize the header before loading detail tables. Recheck the complete
    # document as Frappe can also enforce User Permissions on child links.
    header = frappe.db.get_value(doctype, name, ("name", "company", "owner", "docstatus"),
                                 as_dict=True, for_update=True)
    if not header or header.company != company:
        deny()
    frappe.get_doc(dict(header, doctype=doctype)).check_permission("read")
    doc = frappe.get_doc(doctype, name, for_update=True)
    doc.check_permission("read")
    return doc
