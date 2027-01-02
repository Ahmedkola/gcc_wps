"""ADCB PROCASH SIF candidates based on the September 2026 public guides."""
import re
from calendar import monthrange
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

ADCB_SIF = "uae-adcb-procash-sif-2026-09"
ADCB_EVP = "uae-adcb-procash-evp-2026-09"
ADCB_FORMATS = (ADCB_SIF, ADCB_EVP)
ADCB_ROUTING = "600310101"
DUBAI = ZoneInfo("Asia/Dubai")
EVP_CATEGORIES = ("housing", "conveyance", "medical", "annual_passage", "overtime", "other", "leave_encashment")
CENT = Decimal("0.01")
FILENAME = re.compile(r"[0-9]{25}\.SIF")


def valid_iban(value):
    return bool(re.fullmatch(r"AE[0-9]{21}", value or "")) and int(value[4:] + "1014" + value[2:4]) % 97 == 1


def employer_id(value):
    return value.zfill(13) if re.fullmatch(r"[0-9]{1,13}", value or "") and int(value) else None


def validate_scope(entry, employer, provider, country, account, roster, profile_roster, issues):
    if (
        country.country_code != "AE" or entry.currency != "AED" or country.timezone != "Asia/Dubai"
        or provider.provider_code != "ADCB" or provider.channel_code != "PROCASH"
        or provider.provider_type != "bank" or provider.channel_mode != "employer_upload"
        or not provider.bank or account.bank != provider.bank or employer.company != employer.payer_company
        or employer.registration_type != "MOHRE" or not employer_id(employer.registration_id)
        or not valid_iban(account.iban)
    ):
        issues.add("adcb_employer_configuration")
    end = entry.start_date.replace(day=monthrange(entry.start_date.year, entry.start_date.month)[1])
    if (entry.start_date.day != 1 or entry.end_date != end or entry.payroll_frequency != "Monthly"
            or entry.salary_slip_based_on_timesheet):
        issues.add("adcb_salary_month")
    if set(roster) != profile_roster:
        issues.add("adcb_employer_roster")


def recipient(identity, issues):
    if not identity:
        return None
    employee_id, routing, account = identity.identity_value, identity.routing_code, identity.account_value
    if (identity.identity_type != "MOHRE" or not re.fullmatch(r"[0-9]{14}", employee_id or "")
            or not int(employee_id) or not re.fullmatch(r"[0-9]{9}", routing or "") or not int(routing)):
        issues.add("adcb_employee_identity_or_routing")
        return None
    if identity.account_type == "employee_account" and valid_iban(account):
        return employee_id, routing, account
    if identity.account_type == "pay_card" and re.fullmatch(r"[0-9]{1,23}", account or "") and int(account):
        return employee_id, routing, account.zfill(23)
    issues.add("adcb_employee_account")
    return None


def salary_breakdown(adapter, components, net, issues):
    variable_categories = EVP_CATEGORIES if adapter == ADCB_EVP else ("variable",)
    amounts = dict.fromkeys(("fixed", *variable_categories), Decimal(0))
    for row in components:
        amount = Decimal(row["amount"] or "0")
        if not amount:
            continue
        affects_pay = (row["direction"] in ("earning", "deduction")
                       and not row["statistical"] and not row["excluded_from_total"])
        if (not affects_pay and row["inclusion"] == "exclude"):
            continue
        category = row["category"]
        if (not affects_pay or row["inclusion"] != "include" or category not in amounts
                or amount < 0 or amount % CENT):
            issues.add("adcb_component_mapping_or_precision")
            continue
        amounts[category] += amount if row["direction"] == "earning" else -amount

    if any(value < 0 for value in amounts.values()) or sum(amounts.values()) != net:
        issues.add("adcb_salary_reconciliation")
    return amounts["fixed"], [amounts[category] for category in variable_categories]


def prepare_employee(adapter, line, components, identity, issues):
    route = recipient(identity, issues)
    net = Decimal(line["net_pay"] or "0")
    if line["coverage"] != "submitted":
        issues.add("adcb_requires_positive_submitted_pay")
    leave = Decimal(line["leave_without_pay"] or "0")
    period_days = (line["period_end"] - line["period_start"]).days + 1
    if leave < 0 or leave > period_days or leave != leave.to_integral_value():
        issues.add("adcb_unpaid_leave")
    fixed, breakdown = salary_breakdown(adapter, components, net, issues)
    if not issues:
        return {
            "recipient": route, "unpaid_leave": str(int(leave)), "days": str(period_days),
            "fixed": money(fixed), "variable": money(sum(breakdown)),
            "evp": [money(value) for value in breakdown] if adapter == ADCB_EVP and any(breakdown) else [],
        }


def money(amount):
    return format(abs(amount) if amount == 0 else amount, ".2f")


def render(batch, snapshot, *, created):
    """Return the provider filename, bytes, EDR count and serialized AED total."""
    data = snapshot["adcb"]
    employees = data["employees"]
    start, end = str(batch.period_start), str(batch.period_end)
    records = []
    total = Decimal(0)
    for employee in employees:
        person, routing, account = employee["recipient"]
        fixed, variable = employee["fixed"], employee["variable"]
        records.append(("EDR", person, routing, account, start, end, employee["days"],
                        fixed, variable, employee["unpaid_leave"]))
        total += Decimal(fixed) + Decimal(variable)
        if employee["evp"]:
            records.append(("EVP", person, routing, *employee["evp"]))

    count = len(employees)
    records.append(("SCR", data["employer_id"], ADCB_ROUTING, created.date().isoformat(), created.strftime("%H%M"),
                    start[5:7] + start[:4], str(count), money(total), "AED", data["funding_iban"]))
    filename = f"{data['employer_id']}{created:%y%m%d%H%M%S}.SIF"
    content = "".join(",".join(record) + "\r\n" for record in records).encode("ascii")
    return filename, content, count, money(total)


def creation_time(filename):
    if FILENAME.fullmatch(filename or ""):
        try:
            return datetime.strptime("20" + filename[13:-4], "%Y%m%d%H%M%S").replace(tzinfo=DUBAI)
        except ValueError:
            pass
    return None
