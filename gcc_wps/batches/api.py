import hashlib
import json
from decimal import Decimal
from functools import wraps

import frappe
from frappe import _
from frappe.utils import getdate, now_datetime

from gcc_wps.batches.adapters import REGISTRY
from gcc_wps.batches.extraction import collect, effective_format, resolve_employer
from gcc_wps.batches.permissions import APPROVER, BATCH, MAKER, companies, deny, internal_write, native
from gcc_wps.masters.constants import FORMAT
from gcc_wps.masters.locking import acquire, conflict, current_records, digest, lock_key


def retry_transaction(action):
    @wraps(action)
    def run(*args, **kwargs):
        for attempt in range(2):
            try:
                return action(*args, **kwargs)
            except frappe.QueryDeadlockError as error:
                cause = error.__cause__
                if not cause or cause.args[0] not in (1020, 1213):
                    raise
                # The POST owns the transaction. A fresh transaction is needed
                # on MariaDB with snapshot isolation, even after GET_LOCK.
                if attempt or not getattr(frappe.local, "request", None):
                    conflict()
                frappe.db.rollback()

    return run


def operation_scope(role, *, current=False):
    scope = companies(frappe.session.user, {role}, current=current)
    if not scope:
        deny()
    return scope


def source(name, scope):
    company = frappe.db.get_value("Payroll Entry", name, "company", for_update=True)
    if company not in scope:
        deny()
    return native("Payroll Entry", name, company)


def ensure_batch_scope(doc, scope):
    if doc.company not in scope:
        deny()
    doc.check_permission("read")


def lock_batch(name, scope):
    header = frappe.db.get_value(BATCH, name, ("company", "payroll_entry"), as_dict=True)
    if not header or header.company not in scope:
        deny()
    acquire([lock_key("batch", header.payroll_entry)])
    scope = operation_scope(APPROVER, current=True)
    entry = source(header.payroll_entry, scope)
    batch = frappe.get_doc(BATCH, name, for_update=True)
    ensure_batch_scope(batch, scope)
    if batch.payroll_entry != entry.name or batch.company != entry.company:
        deny()
    return entry, batch


def latest_revision(scope_key):
    return frappe.db.get_value(BATCH, {"scope_key": scope_key}, ("name", "revision", "source_digest"),
                               as_dict=True, order_by="revision desc", for_update=True)


def require_latest(batch):
    latest = latest_revision(batch.scope_key)
    if not latest or latest.name != batch.name:
        frappe.throw(_("A newer WPS batch revision exists."))


def verify_fresh(entry, batch):
    fields, _, snapshot = collect(entry, batch.employer_profile, batch.export_format, batch.payment_date)
    if digest(snapshot) != batch.source_digest or snapshot != batch.snapshot:
        frappe.throw(_("WPS inputs changed. Prepare a new revision before proceeding."))
    if not fields["payable_basis"] or fields["payable_total"] is None:
        frappe.throw(_("WPS coverage, mappings, or payable reconciliation require review."))
    return fields


def persist(doc):
    with internal_write(doc):
        doc.save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
@retry_transaction
def format_options(payroll_entry: str, employer_profile: str, payment_date: str | None = None):
    entry = source(payroll_entry, operation_scope(MAKER, current=True))
    if entry.docstatus != 1:
        return []
    employer, provider = resolve_employer(entry, employer_profile)
    if not provider:
        return []
    date = getdate(payment_date) if payment_date else None
    options = []
    for candidate in current_records(FORMAT, {"provider": provider.name, "country": employer.country,
                                               "currency": entry.currency}):
        if (candidate.disabled or candidate.synthetic_only) and effective_format(
            entry, employer, provider, candidate, date
        ):
            options.append({
                "id": candidate.name, "code": candidate.format_code, "version": candidate.version,
                "status": _("Draft only") if candidate.disabled else _("Synthetic only"),
            })
    return sorted(options, key=lambda option: (option["code"], option["version"], option["id"]))


@frappe.whitelist(methods=["POST"])
@retry_transaction
def prepare(payroll_entry: str, employer_profile: str, export_format: str, payment_date: str | None = None,
            supersedes: str | None = None):
    operation_scope(MAKER)
    acquire([lock_key("batch", payroll_entry)])
    scope = operation_scope(MAKER, current=True)
    entry = source(payroll_entry, scope)
    date = getdate(payment_date) if payment_date else None
    key = digest((entry.name, entry.company, employer_profile, export_format))
    fields, rows, snapshot = collect(entry, employer_profile, export_format, date)
    source_digest = digest(snapshot)
    latest = latest_revision(key)
    if latest and latest.source_digest == source_digest:
        ensure_batch_scope(frappe.get_doc(BATCH, latest.name, for_update=True), scope)
        return latest.name
    if (latest and latest.name != supersedes) or (not latest and supersedes):
        frappe.throw(_("WPS inputs changed. To start a new revision, confirm the latest batch reference."))
    revision = latest.revision + 1 if latest else 1
    batch = frappe.get_doc({
        "doctype": BATCH, "company": entry.company, "payroll_entry": entry.name,
        "employer_profile": employer_profile, "export_format": export_format, "payment_date": date,
        **fields, "lines": rows, "snapshot": snapshot, "source_digest": source_digest,
        "scope_key": key, "revision": revision, "revision_key": digest((key, revision)),
        "supersedes": supersedes, "prepared_by": frappe.session.user, "phase_state": "Prepared",
        "dispatch_state": "Not dispatched", "payment_state": "Unconfirmed",
    })
    persist(batch)
    return batch.name


@frappe.whitelist(methods=["POST"])
@retry_transaction
def approve(name: str):
    scope = operation_scope(APPROVER)
    entry, batch = lock_batch(name, scope)
    if batch.prepared_by == frappe.session.user:
        deny()
    require_latest(batch)
    verify_fresh(entry, batch)
    if batch.approved_by:
        return batch.name
    batch.approved_by = frappe.session.user
    batch.approved_on = now_datetime()
    batch.approved_digest = batch.source_digest
    batch.phase_state = "Approved"
    with internal_write(batch):
        batch.flags.ignore_permissions = True
        batch.submit()
    return batch.name


@frappe.whitelist(methods=["POST"])
@retry_transaction
def generate(name: str):
    scope = operation_scope(APPROVER)
    entry, batch = lock_batch(name, scope)
    if batch.prepared_by == frappe.session.user:
        deny()
    require_latest(batch)
    if not batch.approved_by or batch.approved_digest != batch.source_digest:
        frappe.throw(_("Approve the WPS batch before generating a fixture."))
    fields = verify_fresh(entry, batch)
    adapter = REGISTRY[fields["payable_basis"]]
    lines = json.loads(batch.snapshot)["lines"]
    content = adapter(batch, lines)
    rendered = json.loads(content)
    expected = [line["payable"] for line in lines]
    if (rendered["amounts"] != expected or rendered["count"] != len(lines)
            or Decimal(rendered["total"]) != Decimal(batch.payable_total)):
        frappe.throw(_("The fixture failed artifact reconciliation."))
    checksum = hashlib.sha256(content).hexdigest()
    if batch.artifact:
        existing = frappe.get_doc("File", batch.artifact, for_update=True)
        if (not existing.is_private or existing.attached_to_doctype != BATCH
                or existing.attached_to_name != batch.name or existing.get_content() not in (content, content.decode())
                or batch.artifact_digest != checksum or batch.artifact_size != len(content)
                or existing.file_size != len(content) or batch.artifact_count != rendered["count"]
                or Decimal(batch.artifact_total) != Decimal(batch.payable_total)):
            frappe.throw(_("The stored fixture failed artifact integrity verification."))
        return batch.artifact

    artifact = frappe.get_doc({
        "doctype": "File", "owner": "Administrator", "is_private": 1,
        "attached_to_doctype": BATCH, "attached_to_name": batch.name,
        "file_name": f"wps-synthetic-{batch.name}.json", "content": content,
    })
    with internal_write(artifact):
        artifact.insert(ignore_permissions=True)
    # File's native owner shortcut would otherwise survive a revoked Company grant.
    frappe.db.set_value("File", artifact.name, "owner", "Administrator", update_modified=False)
    frappe.clear_document_cache("File", artifact.name)
    batch.artifact = artifact.name
    batch.artifact_digest = checksum
    batch.artifact_size = len(content)
    batch.artifact_count = rendered["count"]
    batch.artifact_total = rendered["total"]
    batch.phase_state = "Fixture generated"
    persist(batch)
    return artifact.name
