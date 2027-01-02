import hashlib
import hmac
import json
from contextlib import contextmanager
from unicodedata import normalize

import frappe
from frappe import _

from gcc_wps.masters.constants import COUNTRY, EMPLOYEE, EMPLOYER, MAPPING, SCOPES


LOCK_TIMEOUT = 5
MAPPING_CONFLICT_FIELDS = ("company", "export_format", "salary_component", "direction")
ROUTE_CONFLICT_FIELDS = ("company", "employer_profile", "employee")


def digest(values):
    payload = json.dumps(values, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def lock_key(kind, *values, private=False):
    payload = (frappe.conf.db_name, kind, *values)
    if private:
        secret = frappe.conf.get("encryption_key")
        if not secret:
            frappe.throw(_("WPS configuration is unavailable. Contact your administrator."))
        key = hmac.new(secret.encode(), digest(payload).encode(), hashlib.sha256).hexdigest()
    else:
        key = digest(payload)
    return "wps:" + key[:60]


def acquire(keys):
    """Hold each connection-scoped lock until Frappe completes the transaction."""
    db = frappe.db
    for key in sorted(set(keys)):
        try:
            acquired = db.sql("SELECT GET_LOCK(%s, %s)", (key, LOCK_TIMEOUT))[0][0]
        except frappe.QueryTimeoutError:
            acquired = 0
        if acquired != 1:
            conflict()

        release = release_callback(db, key)
        db.after_commit.add(release)
        db.after_rollback.add(release)


def release_callback(db, key):
    released = False

    def release():
        nonlocal released
        if not released:
            released = True
            db.sql("SELECT RELEASE_LOCK(%s)", (key,))

    return release


def values_for(record, fields):
    return tuple(record.get(field) or "" for field in fields)


def normalize_identity(value):
    return normalize("NFC", value or "")


def scope_key(record):
    return digest((record.doctype, *values_for(record, SCOPES[record.doctype])))


def locks_for(record):
    doctype = record.doctype
    keys = {
        lock_key("interval", doctype, *values_for(record, SCOPES[doctype]), private=doctype == EMPLOYER),
        lock_key("country", record.country),
    }
    if doctype == COUNTRY:
        keys.add(lock_key("country-code", (record.country_code or "").upper()))
    if record.get("name"):
        keys.add(lock_key("parent", doctype, record.name))
    for field, parent in record.wps_links.items():
        if record.get(field):
            keys.add(lock_key("parent", parent, record.get(field)))
    if doctype == EMPLOYEE:
        keys.add(lock_key("employee-route", *values_for(record, ROUTE_CONFLICT_FIELDS)))
        keys.add(lock_key(
            "employee-identity", record.country, record.identity_type,
            normalize_identity(record.identity_value), private=True,
        ))
    if doctype == MAPPING:
        keys.add(lock_key("mapping", *values_for(record, MAPPING_CONFLICT_FIELDS)))
    return keys


def conflict():
    frappe.throw(_("WPS configuration changed or is in use. Refresh and retry."), frappe.TimestampMismatchError)


def current_records(doctype, filters, fields="*"):
    return frappe.db.get_values(
        doctype, filters, fields, for_update=True, as_dict=True, order_by="name",
    )


@contextmanager
def reject_changed_snapshot():
    # MariaDB with innodb_snapshot_isolation can reject a current locking
    # read of a row changed after the transaction's earlier consistent read.
    try:
        yield
    except frappe.QueryDeadlockError as error:
        cause = error.__cause__
        if not cause or cause.args[0] != 1020:
            raise
        conflict()
