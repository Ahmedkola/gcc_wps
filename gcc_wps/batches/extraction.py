import json
from collections import Counter, defaultdict
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import cint, getdate

from gcc_wps.batches import adcb
from gcc_wps.batches.adapters import SCALE, fixture_basis
from gcc_wps.batches.permissions import companies, deny, native
from gcc_wps.batches.vouchers import observe
from gcc_wps.masters.constants import COUNTRY, EMPLOYEE, EMPLOYER, FORMAT, MAPPING, PROVIDER
from gcc_wps.masters.locking import acquire, current_records, lock_key

AMOUNTS = ("gross_pay", "total_deduction", "net_pay", "rounded_total")
DAYS = ("total_working_days", "payment_days", "leave_without_pay", "absent_days", "unmarked_days")
BASE_FIELDS = ("base_gross_pay", "base_total_deduction", "base_net_pay", "base_rounded_total", "exchange_rate")
DIRECTIONS = {"earnings": "earning", "deductions": "deduction", "employer_contributions": "employer_contribution"}


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def decimal(value):
    return Decimal(str(value)) if value is not None and value != "" else Decimal(0)


def amount(value):
    return format(decimal(value), "f") if value is not None and value != "" else None


def active(doc, date):
    return bool(doc and not doc.disabled and doc.valid_from and getdate(doc.valid_from) <= date
                and (not doc.valid_to or date <= getdate(doc.valid_to)))


def unique_active(doctype, filters, date):
    matches = [row for row in current_records(doctype, filters) if active(row, date)]
    return matches[0] if len(matches) == 1 else None


def resolve_employer(entry, employer_name):
    header = frappe.db.get_value(EMPLOYER, employer_name, ("company", "country"), as_dict=True)
    if not header or header.company != entry.company:
        deny()
    acquire([lock_key("country", header.country)])
    employer = frappe.db.get_value(EMPLOYER, employer_name, "*", as_dict=True, for_update=True)
    if (not employer or employer.company != entry.company or employer.country != header.country
            or employer.payer_company not in companies(frappe.session.user, current=True)):
        deny()
    provider = frappe.db.get_value(PROVIDER, employer.provider, "*", as_dict=True, for_update=True)
    for name in sorted({entry.company, employer.payer_company}):
        company = frappe.db.get_value("Company", name, ("country", "is_group"), as_dict=True, for_update=True)
        if not company or company.country != employer.country or company.is_group:
            invalid_configuration()
    account = frappe.db.get_value(
        "Bank Account", employer.bank_account, ("company", "disabled", "account", "is_company_account"),
        as_dict=True, for_update=True,
    )
    if not account or account.company != employer.payer_company or account.disabled or not account.is_company_account:
        invalid_configuration()
    if account.account:
        ledger = frappe.db.get_value(
            "Account", account.account, ("company", "disabled", "account_currency"), as_dict=True, for_update=True,
        )
        if (not ledger or ledger.company != employer.payer_company or ledger.disabled
                or (ledger.account_currency and ledger.account_currency != entry.currency)):
            invalid_configuration()
    return employer, provider


def effective_format(entry, employer, provider, export_format, payment_date):
    if not export_format or not provider or export_format.provider != provider.name:
        return None
    dates = {"payroll_period_end": entry.end_date, "payment_date": payment_date}
    date = dates.get(export_format.date_basis)
    if not date:
        return None
    country = unique_active(COUNTRY, {"country": employer.country, "rule_family": "wage_protection"}, date)
    if (
        not country or country.date_basis != export_format.date_basis
        or not all(active(row, date) for row in (employer, provider))
        or not all(row.country == employer.country and row.currency == entry.currency
                   for row in (country, employer, provider, export_format))
        or not export_format.valid_from or getdate(export_format.valid_from) > date
        or (export_format.valid_to and getdate(export_format.valid_to) < date)
    ):
        return None
    return date, country


def resolve(entry, employer_name, format_name, payment_date):
    employer, provider = resolve_employer(entry, employer_name)
    export_format = frappe.db.get_value(FORMAT, format_name, "*", as_dict=True, for_update=True)
    effective = effective_format(entry, employer, provider, export_format, payment_date)
    if effective is None:
        invalid_configuration()
    date, country = effective
    return date, employer, provider, country, export_format


def invalid_configuration():
    frappe.throw(_("The selected WPS scope has no compatible effective configuration."))


def source_headers(entry, roster):
    slip = frappe.qb.DocType("Salary Slip")
    linked = slip.payroll_entry == entry.name
    if roster:
        linked |= (
            (slip.company == entry.company) & slip.employee.isin(sorted(roster))
            & (slip.start_date <= entry.end_date) & (slip.end_date >= entry.start_date)
            & (slip.docstatus != 2)
        )
    return (
        frappe.qb.from_(slip)
        .select(slip.name, slip.company, slip.employee, slip.payroll_entry)
        .where(linked).orderby(slip.name).for_update()
        .run(as_dict=True)
    )


def in_scope(slip, entry):
    return (
        slip.payroll_entry == entry.name and slip.start_date == entry.start_date and slip.end_date == entry.end_date
        and slip.currency == entry.currency and slip.payroll_frequency == entry.payroll_frequency
        and cint(slip.salary_slip_based_on_timesheet) == cint(entry.salary_slip_based_on_timesheet)
    )


def component_facts(slip, employer, export_format, date, issues):
    facts = []
    for field, direction in DIRECTIONS.items():
        for row in slip.get(field) or []:
            filters = {
                "company": employer.company, "export_format": export_format.name,
                "salary_component": row.salary_component, "direction": direction,
            }
            candidates = current_records(MAPPING, filters)
            matches = [item for item in candidates if active(item, date)
                       and item.employer_profile in (None, "", employer.name)]
            mapping = matches[0] if len(matches) == 1 else None
            if decimal(row.amount) and (not mapping or mapping.inclusion_policy not in ("include", "exclude")):
                issues.add("component_mapping")
            facts.append({
                "detail": row.name, "component": row.salary_component, "direction": direction,
                "amount": amount(row.amount), "mapping": mapping.name if mapping else None,
                "mapping_modified": mapping.modified if mapping else None,
                "category": mapping.provider_category if mapping else None,
                "inclusion": mapping.inclusion_policy if mapping else None,
                "statistical": cint(row.statistical_component),
                "excluded_from_total": cint(row.do_not_include_in_total),
                "excluded_from_accounts": cint(row.do_not_include_in_accounts),
            })
    return facts


def normalized_line(entry, employee, slips, duplicate, context, basis):
    date, employer, _, _, export_format = context
    issues = set()
    if duplicate:
        issues.add("duplicate_roster")
    qualified = [slip for slip in slips if in_scope(slip, entry)]
    if len(qualified) != len(slips):
        issues.add("wrong_scope")
    active_slips = [slip for slip in qualified if slip.docstatus != 2]
    submitted = [slip for slip in qualified if slip.docstatus == 1]
    if len(active_slips) > 1:
        issues.add("multiple_slips")
    if any(slip.docstatus == 0 for slip in qualified):
        issues.add("draft_slip")
    if not submitted:
        if any(slip.docstatus == 2 for slip in qualified):
            issues.add("cancelled_slip")
        if not slips:
            issues.add("missing_slip")

    line = {"employee": employee, "coverage": "exception"}
    source = [{"name": slip.name, "docstatus": int(slip.docstatus), "status": slip.status,
               "modified": slip.modified} for slip in slips]
    line["source_references"] = encode(source)
    identity = None
    source_amounts = None
    adcb_employee = None
    if len(submitted) == 1:
        slip = submitted[0]
        line.update({key: amount(slip.get(key)) for key in (*AMOUNTS, *DAYS)})
        line.update(salary_slip=slip.name, period_start=slip.start_date, period_end=slip.end_date,
                    payroll_frequency=slip.payroll_frequency, source_status=slip.status)
        source_amounts = {key: amount(slip.get(key)) for key in (*BASE_FIELDS, "total_loan_repayment")}
        source_amounts.update(withholding=slip.salary_withholding, withholding_cycle=slip.salary_withholding_cycle, journal_entry=slip.journal_entry)
        components = component_facts(slip, employer, export_format, date, issues)
        line["components"] = encode(components)
        identity = unique_active(EMPLOYEE, {"company": entry.company, "employer_profile": employer.name,
                                            "employee": employee}, date)
        if not identity or identity.account_currency != entry.currency or identity.country != employer.country:
            identity = None
            issues.add("employee_profile")
        net = decimal(slip.net_pay)
        withheld = slip.status == "Withheld"
        if withheld:
            line["coverage"] = "withheld"
        elif slip.net_pay is not None and net == 0:
            line["coverage"] = "zero_calculated"
        elif net > 0:
            line["coverage"] = "submitted"
        else:
            issues.add("invalid_net")

        if basis:
            validate_fixture(slip, components, net, issues)
            if basis in adcb.ADCB_FORMATS:
                adcb_employee = adcb.prepare_employee(basis, line, components, identity, issues)
                if adcb_employee:
                    line["payable"] = adcb.money(net)
            elif not issues:
                line["payable"] = format(Decimal(0) if withheld else net, ".3f")
    line["issues"] = ", ".join(sorted(issues))
    if identity and export_format.adapter_key not in adcb.ADCB_FORMATS:
        # Keep snapshots prepared before the optional routing field readable.
        identity.pop("routing_code", None)
    return line, {"source_amounts": source_amounts, "identity": identity}, adcb_employee


def validate_fixture(slip, components, net, issues):
    if slip.net_pay is None or slip.rounded_total is None or net != decimal(slip.rounded_total):
        issues.add("fixture_net_rounded_mismatch")
    if any(decimal(slip.get(key)) % SCALE for key in AMOUNTS) or any(
        decimal(row["amount"]) % SCALE for row in components
    ):
        issues.add("fixture_precision")
    totals = defaultdict(Decimal)
    for row in components:
        if row["inclusion"] == "include" and row["direction"] in ("earning", "deduction"):
            if row["statistical"] or row["excluded_from_total"]:
                issues.add("fixture_component_context")
            totals[row["direction"]] += decimal(row["amount"])
    if (totals["earning"] != decimal(slip.gross_pay) or totals["deduction"] != decimal(slip.total_deduction)
            or totals["earning"] - totals["deduction"] != net or decimal(slip.get("total_loan_repayment"))):
        issues.add("fixture_component_reconciliation")


def collect(entry, employer_name, format_name, payment_date):
    if entry.docstatus != 1:
        frappe.throw(_("WPS requires a submitted Payroll Entry."))
    if not entry.start_date or not entry.end_date or not entry.currency or entry.start_date > entry.end_date:
        frappe.throw(_("WPS requires a valid payroll period and currency."))
    context = resolve(entry, employer_name, format_name, payment_date)
    date, employer, provider, country, export_format = context
    roster = Counter(row.employee for row in entry.employees if row.employee)
    issues = set()
    if not roster or sum(roster.values()) != len(entry.employees):
        issues.add("invalid_roster")
    headers = source_headers(entry, roster)
    basis = fixture_basis(entry, roster, headers, employer, provider, country, export_format)
    if not basis:
        issues.add("business_payable_unresolved")
    if export_format.disabled:
        issues.add("format_disabled")
    for employee in sorted(roster):
        native("Employee", employee, entry.company)
    by_employee = defaultdict(list)
    for header in headers:
        if header.company != entry.company or header.employee not in roster:
            issues.add("wrong_scope")
            continue
        by_employee[header.employee].append(native("Salary Slip", header.name, entry.company))

    rows = []
    inputs = []
    adcb_employees = []
    for employee, count in sorted(roster.items()):
        row, resolved, adcb_employee = normalized_line(entry, employee, by_employee[employee], count > 1, context, basis)
        rows.append(row)
        inputs.append(resolved)
        if adcb_employee:
            adcb_employees.append(adcb_employee)
    adapter_payload = {}
    if basis in adcb.ADCB_FORMATS:
        account = frappe.db.get_value("Bank Account", employer.bank_account, ("bank", "iban"),
                                      as_dict=True, for_update=True)
        profiles = current_records(EMPLOYEE, {"company": entry.company, "employer_profile": employer.name},
                                   ["employee", "disabled", "valid_from", "valid_to"])
        profile_roster = {profile.employee for profile in profiles if active(profile, date)}
        adcb.validate_scope(entry, employer, provider, country, account, roster, profile_roster, issues)
        identities = {employee["recipient"][0] for employee in adcb_employees}
        if len(identities) != len(adcb_employees):
            issues.add("adcb_duplicate_employee_id")
        adapter_payload["adcb"] = {
            "employer_id": adcb.employer_id(employer.registration_id), "funding_iban": account.iban,
            "employees": adcb_employees,
        }
    voucher_state, voucher_total, voucher_candidates = observe(entry)
    if basis and voucher_state != "none_observed":
        if voucher_total is None or decimal(voucher_total) != decimal(total(rows, "payable")):
            issues.add("fixture_voucher_reconciliation")
    fields = {
        "provider": provider.name, "channel": provider.channel_code, "format_version": export_format.version,
        "rule_date": date, "currency": entry.currency, "period_start": entry.start_date,
        "period_end": entry.end_date, "issues": ", ".join(sorted(issues)),
        "net_total": total(rows, "net_pay"), "rounded_total": total(rows, "rounded_total"),
        "erp_voucher_total": voucher_total, "erp_voucher_state": voucher_state,
        "payable_basis": basis or None,
        "payable_total": total(rows, "payable") if not issues and all(not row["issues"] for row in rows) else None,
    }
    snapshot = encode({
        "payroll_entry": entry.name, "payroll_modified": entry.modified, "company": entry.company,
        "payroll_frequency": entry.payroll_frequency, "payment_account": entry.payment_account,
        "payroll_payable_account": entry.payroll_payable_account,
        "payroll_roster": sorted(roster.items()), "roster_policy": "payroll_entry_employees",
        "employer": employer, "provider": provider, "country": country, "format": export_format,
        "payment_date": payment_date, "voucher_candidates": voucher_candidates, "batch": fields, "lines": rows, "resolved_inputs": inputs,
        **adapter_payload,
    })
    return fields, rows, snapshot


def total(rows, field):
    values = [decimal(row[field]) for row in rows if row.get(field) is not None]
    return format(sum(values, Decimal(0)), "f") if values else None
