"""Observe native voucher candidates without allocating them to entitlements."""
from decimal import Decimal

import frappe

from gcc_wps.batches.permissions import native


def observe(entry):
    journal = frappe.qb.DocType("Journal Entry")
    account = frappe.qb.DocType("Journal Entry Account")
    candidates = (
        frappe.qb.from_(journal).join(account).on(journal.name == account.parent)
        .select(journal.name, journal.owner, journal.docstatus, journal.company, journal.modified)
        .where(
            (journal.company == entry.company)
            & journal.voucher_type.isin(["Bank Entry", "Cash Entry"])
            & (account.reference_type == entry.doctype) & (account.reference_name == entry.name)
            & (journal.docstatus != 2)
        )
        .distinct().orderby(journal.name).for_update().run(as_dict=True)
    )
    if not candidates:
        return "none_observed", None, []

    if not all(frappe.get_doc(dict(row, doctype="Journal Entry")).has_permission("read") for row in candidates):
        return "restricted", None, []

    if len(candidates) != 1 or not entry.payroll_payable_account:
        return "ambiguous", None, candidates

    voucher = native("Journal Entry", candidates[0].name, entry.company)
    if voucher.is_opening == "Yes":
        return "ambiguous", None, candidates
    amounts = [
        Decimal(str(row.debit_in_account_currency or 0)) - Decimal(str(row.credit_in_account_currency or 0))
        for row in voucher.accounts
        if row.account == entry.payroll_payable_account and row.account_currency == entry.currency
        and row.reference_type == entry.doctype and row.reference_name == entry.name
    ]
    other_payable = any(row.account == entry.payroll_payable_account and (
        row.account_currency != entry.currency or row.reference_type != entry.doctype
        or row.reference_name != entry.name
    ) for row in voucher.accounts)
    if not amounts or any(value <= 0 for value in amounts) or other_payable:
        return "ambiguous", None, candidates
    state = "submitted_candidate" if voucher.docstatus == 1 else "draft_candidate"
    return state, format(sum(amounts, Decimal(0)), "f"), candidates
