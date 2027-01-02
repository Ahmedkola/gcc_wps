from uuid import uuid4

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate

from gcc_wps.batches.adapters import REGISTRY
from gcc_wps.masters.constants import COUNTRY, EMPLOYEE, EMPLOYER, FORMAT, MAPPING, SCOPES, SENSITIVE_FIELDS
from gcc_wps.masters.locking import (
    MAPPING_CONFLICT_FIELDS,
    ROUTE_CONFLICT_FIELDS,
    acquire,
    conflict,
    current_records,
    digest,
    locks_for,
    normalize_identity,
    reject_changed_snapshot,
    scope_key,
    values_for,
)
from gcc_wps.masters.permissions import assert_write, has_permission
from gcc_wps.masters.relationships import (
    WPS_LINKS,
    overlaps,
    reject,
    synthetic_permitted,
    validate_dependents,
    validate_relationships,
)

IMMUTABLE_FORMAT_FIELDS = (
    "country", "provider", "format_code", "version", "valid_from", "valid_to",
    "currency", "date_basis", "evidence_reference", "evidence_digest", "synthetic_only",
    "adapter_key", "supersedes_format",
)
SYSTEM_FIELDS = ("scope_key", "content_fingerprint", "approved_by", "approved_on")


class PermissionCheckedDocument(Document):
    def has_permission(self, permtype="read", *, debug=False, user=None):
        return has_permission(self, permtype, user) and super().has_permission(
            permtype, debug=debug, user=user,
        )


class Settings(PermissionCheckedDocument):
    def validate(self):
        assert_write(self, self.get_doc_before_save() or self)
        if cint(self.production_formats_enabled) or cint(self.production_environment):
            reject("Production formats and environments cannot be enabled in Phase 2.")


class WPSMaster(PermissionCheckedDocument):
    __slots__ = ("_wps_loaded_name",)

    @property
    def wps_links(self):
        return WPS_LINKS[self.doctype]

    def insert(self, *args, **kwargs):
        with reject_changed_snapshot():
            return super().insert(*args, **kwargs)

    def save(self, *args, **kwargs):
        with reject_changed_snapshot():
            return super().save(*args, **kwargs)

    def load_from_db(self, *args, **kwargs):
        request = getattr(frappe.local, "request", None)
        if (
            self.flags.for_update
            and not frappe.flags.wps_current_read
            and request
            and request.method in ("PUT", "PATCH")
            and request.path.startswith("/api/")
        ):
            # Frappe's resource PUT preloads the target with a row lock. WPS takes
            # its complete named-lock set first, then checks the current target
            # with Frappe's normal timestamp and row lock in check_if_latest.
            self.flags.for_update = False
        super().load_from_db(*args, **kwargs)
        self._wps_loaded_name = self.name

    def check_if_latest(self):
        if getattr(self, "_wps_loaded_name", self.name) != self.name:
            reject("The WPS document name cannot change.")
        self._validate_input()
        old = None if self.is_new() else frappe.get_doc(self.doctype, self.name)
        assert_write(self, old)

        keys = locks_for(self)
        if old:
            keys |= locks_for(old)
        acquire(keys)

        # This must remain a locking current read, including for HTTP updates
        # whose request already established a repeatable-read snapshot.
        current_read = frappe.flags.wps_current_read
        frappe.flags.wps_current_read = True
        try:
            super().check_if_latest()
        finally:
            frappe.flags.wps_current_read = current_read
        previous = self.get_doc_before_save()
        if previous and (not old or locks_for(previous) - keys or previous.modified != old.modified):
            conflict()

    def _validate_links(self):
        # All master links are validated with generic, value-free errors during
        # validate, following the acquisition of the full WPS lock set.
        pass

    def validate(self):
        previous = self.get_doc_before_save()
        assert_write(self, previous)
        for field in SYSTEM_FIELDS:
            submitted = self.get(field)
            stored = previous and previous.get(field)
            if submitted and str(submitted) != str(stored):
                reject("WPS system fields cannot be set manually.")
            if self.meta.has_field(field):
                self.set(field, stored)

        if self.doctype == FORMAT:
            self._validate_format_lifecycle(previous)
        if not cint(self.disabled) and cint(self.get("synthetic_only")) and not synthetic_permitted():
            reject("Synthetic WPS configuration is disabled in WPS Settings.")

        self.scope_key = (
            (previous and previous.scope_key or uuid4().hex) if self.doctype == EMPLOYER else scope_key(self)
        )
        self._validate_intervals()
        self._validate_secondary_constraints()
        validate_relationships(self, previous)
        validate_dependents(self, previous)

    def _validate_input(self):
        self._sanitize_content()
        for field in self.meta.fields:
            value = self.get(field.fieldname)
            if field.fieldtype == "Data" and value is not None:
                if not isinstance(value, str) or len(value) > (field.length or 140):
                    reject(f"{field.label} must be a string within its field length.")
            if field.fieldtype == "Check" and value not in (None, "", 0, 1, "0", "1"):
                reject(f"{field.label} must be checked or unchecked.")
        if not self.valid_from:
            reject("Valid From is required.")
        self.valid_from = getdate(self.valid_from)
        self.valid_to = getdate(self.valid_to) if self.valid_to else None
        if self.valid_to and self.valid_to < self.valid_from:
            reject("Valid To must be on or after Valid From.")

    def validate_higher_perm_levels(self):
        if frappe.session.user != "Administrator":
            previous = self.get_doc_before_save()
            for field in SENSITIVE_FIELDS.get(self.doctype, ()):
                allowed = self.has_permlevel_access_to(field, permission_type="write")
                submitted = self.get(field)
                if not allowed and submitted is not None and submitted != (previous and previous.get(field)):
                    frappe.throw(_("You cannot change restricted WPS fields."), frappe.PermissionError)
        super().validate_higher_perm_levels()

    def _validate_format_lifecycle(self, previous):
        if cint(self.production_approved):
            reject("Production format approval is closed.")
        if self.adapter_key and (not cint(self.synthetic_only) or self.adapter_key not in REGISTRY):
            reject("Only registered synthetic fixture adapters are available.")
        if not cint(self.disabled) and not cint(self.synthetic_only):
            reject("Only synthetic export formats can be enabled.")
        if previous and (previous.content_fingerprint or not cint(previous.disabled) or cint(previous.production_approved)):
            updated = self._format_fingerprint()
            if updated != self._format_fingerprint(previous):
                reject("An activated WPS format is immutable. Create a new version.")
            if cint(previous.disabled) and not cint(self.disabled):
                reject("A retired WPS format cannot be reactivated. Create a new version.")
            self.content_fingerprint = updated
        elif not cint(self.disabled):
            self.content_fingerprint = self._format_fingerprint()

    def _format_fingerprint(self, record=None):
        record = record or self
        return digest(tuple(
            cint(record.get(field)) if field == "synthetic_only" else record.get(field) or ""
            for field in IMMUTABLE_FORMAT_FIELDS
        ))

    def _validate_intervals(self):
        if self.doctype == EMPLOYER:
            fields = SCOPES[EMPLOYER]
            filters = {field: self.get(field) for field in fields if field != "payer_code"}
            candidates = (
                row for row in current_records(EMPLOYER, filters)
                if values_for(row, fields) == values_for(self, fields)
            )
        else:
            candidates = current_records(self.doctype, {"scope_key": self.scope_key})
        for row in candidates:
            if row.name == self.name:
                continue
            if self.doctype == FORMAT or getdate(row.valid_from) == self.valid_from:
                reject("A WPS record already uses this identity and start date.")
            if not cint(self.disabled) and not cint(row.disabled) and overlaps(self, row):
                reject("Active WPS validity intervals cannot overlap.")

    def _validate_secondary_constraints(self):
        if self.doctype == COUNTRY:
            rows = current_records(COUNTRY, {"country_code": self.country_code}, ["country"])
            if any(row.country != self.country for row in rows):
                reject("Country code is already assigned to another country.")
        if cint(self.disabled):
            return
        if self.doctype == EMPLOYEE:
            self._validate_employee_routing()
        if self.doctype == MAPPING:
            filters = {field: self.get(field) for field in MAPPING_CONFLICT_FIELDS}
            for row in current_records(MAPPING, {**filters, "disabled": 0}):
                if row.name != self.name and (not row.employer_profile or not self.employer_profile) and overlaps(self, row):
                    reject("Company-wide and employer-specific WPS mappings cannot overlap.")

    def _validate_employee_routing(self):
        filters = {field: self.get(field) for field in ROUTE_CONFLICT_FIELDS}
        for row in current_records(EMPLOYEE, {**filters, "disabled": 0}):
            if row.name != self.name and overlaps(self, row):
                reject("An employee cannot have overlapping active payout routes.")

        identity = normalize_identity(self.identity_value)
        for row in current_records(EMPLOYEE, {"country": self.country, "identity_type": self.identity_type, "disabled": 0}):
            if (
                row.employee != self.employee
                and row.identity_type == self.identity_type
                and normalize_identity(row.identity_value) == identity
                and overlaps(self, row)
            ):
                reject("An active identity cannot be shared by different employees.")

    def on_trash(self):
        if self.doctype == FORMAT:
            reject("Export format identities are retained. Retire the format instead.")
