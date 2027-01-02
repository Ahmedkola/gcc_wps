"""Native payroll smoke test. Run on a sanctioned synthetic database."""
from unittest.mock import patch

import frappe

from gcc_wps.batches.adapters import FIXTURE_SITES


def make(doctype, **values):
    doc = frappe.new_doc(doctype)
    doc.update(values)
    return doc.insert()


def run():
    if frappe.local.site not in FIXTURE_SITES:
        raise RuntimeError("Run Phase 3 only on an authorized synthetic site.")
    frappe.set_user("Administrator")
    frappe.flags.in_test = True
    # Native HRMS commits after creating and submitting slips. Keep its
    # business logic while containing this smoke test in one transaction.
    with patch.object(frappe, "in_test", True, create=True), patch.object(frappe.db, "commit"):
        try:
            submit_synthetic_payroll()
        finally:
            frappe.db.rollback()


def submit_synthetic_payroll():
    if not frappe.db.exists("Warehouse Type", "Transit"):
        make("Warehouse Type", name="Transit", warehouse_type="Transit")
    if not frappe.db.exists("Gender", "Female"):
        make("Gender", gender="Female")
    dates = frappe._dict(start_date="2027-01-01", end_date="2027-01-31")
    if not frappe.db.exists("Fiscal Year", "WPS Native FY 2027") and not frappe.db.exists(
        "Fiscal Year", {"year_start_date": ("<=", dates.start_date), "year_end_date": (">=", dates.end_date)}
    ):
        make("Fiscal Year", year="WPS Native FY 2027", year_start_date=dates.start_date, year_end_date="2027-12-31")
    holiday = make("Holiday List", holiday_list_name="WPS Native Synthetic Holidays",
                   from_date=dates.start_date, to_date=dates.end_date)
    company = make("Company", company_name="WPS Native Synthetic", abbr="WNST",
                   country="India", default_currency="INR", default_holiday_list=holiday.name)
    employee = make("Employee", first_name="Synthetic Payroll", company=company.name,
                    date_of_joining=dates.start_date, date_of_birth="1990-01-01",
                    gender="Female", status="Active", naming_series="HR-EMP-")
    if frappe.db.exists("DocType", "Holiday List Assignment"):
        make("Holiday List Assignment", applicable_for="Employee", assigned_to=employee.name,
             holiday_list=holiday.name, from_date=dates.start_date).submit()
    parent = frappe.db.get_value("Account", {"company": company.name, "root_type": "Liability",
                                              "is_group": 1})
    payable = make("Account", account_name="WPS Payroll Payable", company=company.name,
                   parent_account=parent,
                   account_type=None if frappe.__version__.startswith("15.") else "Payable")
    expense = frappe.db.get_value("Account", {"company": company.name, "root_type": "Expense", "is_group": 0})
    component = make("Salary Component", salary_component="WPS Synthetic Base", salary_component_abbr="WSB",
                     type="Earning", accounts=[dict(company=company.name, account=expense)])
    structure = make("Salary Structure", name="WPS Synthetic Structure", company=company.name,
                     payroll_frequency="Monthly", currency="INR", is_active="Yes", salary_slip_based_on_timesheet=0,
                     earnings=[dict(salary_component=component.name, amount=100)])
    structure.submit()
    make("Salary Structure Assignment", employee=employee.name, company=company.name, base=100,
         salary_structure=structure.name, from_date=dates.start_date, currency="INR",
         payroll_payable_account=payable.name).submit()
    cost_center = frappe.db.get_value("Cost Center", {"company": company.name, "is_group": 0})
    entry = frappe.get_doc(dict(doctype="Payroll Entry", company=company.name, payroll_frequency="Monthly",
                                currency="INR", exchange_rate=1, salary_slip_based_on_timesheet=0, start_date=dates.start_date,
                                end_date=dates.end_date, posting_date=dates.end_date, cost_center=cost_center,
                                payroll_payable_account=payable.name))
    entry.fill_employee_details()
    entry.insert()
    entry.submit()
    entry.submit_salary_slips()
    slips = frappe.get_all("Salary Slip", filters={"payroll_entry": entry.name, "docstatus": 1}, pluck="name")
    assert slips, entry.reload().error_message or "Native Payroll Entry did not submit salary slips"
    print(f"Native HRMS submitted Payroll Entry and {len(slips)} Salary Slip(s). Rolling back the fixtures.")
