"""Exercise both synthetic ADCB variants through WPS batch actions and private downloads."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from unittest.mock import patch

import frappe
from frappe.app import application
from werkzeug.test import Client
from werkzeug.wrappers import Response

from gcc_wps.batches import adcb, api
from gcc_wps.batches.adapters import ADCB_FIXTURE_PREFIX, FIXTURE_SITES
from gcc_wps.batches.permissions import APPROVER, BATCH, MAKER
from gcc_wps.masters.constants import COUNTRY, EMPLOYEE, EMPLOYER, FORMAT, MAPPING, PROVIDER, SETTINGS
from gcc_wps.masters.selection import select_production_format
from gcc_wps.tests.phase_2 import rejected
from gcc_wps.tests.phase_3 import Fixtures

FUNDING_IBAN = "AE092030000000000000123"
EMPLOYEE_IBAN = "AE392030000000000000456"


class ADCBFixtures(Fixtures):
    def __init__(self):
        super().__init__()
        self.prefix = ADCB_FIXTURE_PREFIX + self.prefix.rsplit("-", 1)[-1]

    def setup(self):
        self.country = "United Arab Emirates"
        self.country_code = "AE"
        self.currency = "AED"
        self.company_a = self.native("Company", "company", company_name=self.prefix, country=self.country,
                                     default_currency=self.currency).name
        bank = self.native("Bank", "bank", bank_name=self.prefix).name
        self.account_a = self.native("Bank Account", "funding", company=self.company_a, bank=bank,
                                     account_name=self.prefix, is_company_account=1, iban=FUNDING_IBAN).name
        self.component = self.native("Salary Component", "fixed", salary_component=self.prefix, type="Earning").name
        overtime = self.native("Salary Component", "overtime", salary_component=self.prefix + "-ot", type="Earning").name
        deduction = self.native("Salary Component", "deduction", salary_component=self.prefix + "-ded",
                                type="Deduction").name
        frappe.db.set_single_value(SETTINGS, "allow_synthetic_formats", 1)
        self.master(COUNTRY, timezone="Asia/Dubai")
        self.provider = self.master(PROVIDER, provider_code="ADCB", channel_code="PROCASH", provider_type="bank", bank=bank)
        self.employer_a = self.master(EMPLOYER, registration_type="MOHRE", registration_id="12345")
        self.formats = []
        for adapter, code, category in ((adcb.ADCB_SIF, "SIF", "variable"), (adcb.ADCB_EVP, "SIF-EVP", "overtime")):
            self.format = self.master(FORMAT, adapter_key=adapter, format_code=code)
            self.formats.append(self.format.name)
            for component, bucket, direction in ((self.component, "fixed", "earning"),
                                                 (overtime, category, "earning"), (deduction, "fixed", "deduction")):
                self.master(MAPPING, salary_component=component,
                            provider_category=bucket, direction=direction)
        employees = []
        for index, account_type, account in ((1, "employee_account", EMPLOYEE_IBAN), (2, "pay_card", "00045")):
            employee = self.native("Employee", str(index), first_name="WPS Synthetic", status="Active",
                                   company=self.company_a, date_of_joining="2027-01-01").name
            self.employee_a = employee
            self.master(EMPLOYEE, employee=employee, identity_type="MOHRE", identity_value=f"{index:014d}",
                        account_type=account_type, account_value=account, routing_code="012345678")
            employees.append(employee)
        payroll = self.payroll("monthly", employees)
        slip = self.slip("slip-1", payroll, employees[0], pay="100.00", net_pay="113.34", rounded_total="113.34",
                         gross_pay="115.34", total_deduction="2.00")
        for field, component, amount, idx in (("earnings", overtime, "15.34", 2),
                                               ("deductions", deduction, "2.00", 1)):
            self.native("Salary Detail", field, parent=slip, parenttype="Salary Slip", parentfield=field,
                        idx=idx, salary_component=component, amount=amount, docstatus=1)
        self.slip("slip-2", payroll, employees[1], pay="42.00", leave_without_pay=0)
        return payroll


def run():
    if frappe.local.site not in FIXTURE_SITES:
        raise RuntimeError("Run Phase 4 only on an authorized synthetic site.")
    frappe.set_user("Administrator")
    suite = ADCBFixtures()
    try:
        payroll = suite.setup()
        maker, _ = suite.user("maker", [MAKER, APPROVER, "HR Manager", "Accounts User"], suite.company_a)
        approver, approver_token = suite.user("approver", [APPROVER, "HR Manager", "Accounts User"], suite.company_a)
        no_grant, no_grant_token = suite.user("no-grant", [APPROVER, "HR Manager", "Accounts User"])
        frappe.db.commit()

        def prepare(export_format, payment_date="2027-01-31", **extra):
            return api.prepare(payroll, suite.employer_a.name, export_format, payment_date, **extra)

        def operation(user, action, *args, **kwargs):
            frappe.set_user(user)
            try:
                result = action(*args, **kwargs)
                frappe.db.commit()
                return result
            except Exception:
                frappe.db.rollback()
                raise

        gated = operation(maker, prepare, suite.formats[0])
        assert not frappe.db.get_value(BATCH, gated, "payable_total")
        with patch.dict(frappe.conf, {"wps_phase4_adcb_fixture": 1}):
            sif = operation(maker, prepare, suite.formats[0], supersedes=gated)
            evp = operation(maker, prepare, suite.formats[1])
            with rejected(frappe.PermissionError):
                operation(maker, api.approve, sif)
            with rejected():
                operation(approver, api.generate, sif)
            for batch in (sif, evp):
                operation(approver, api.approve, batch)
            with rejected(frappe.PermissionError):
                operation(no_grant, api.generate, sif)

            created = datetime(2027, 2, 1, 13, 14, 15, tzinfo=adcb.DUBAI)
            with patch.object(api, "datetime", wraps=datetime) as clock:
                clock.now.return_value = created
                sif_file = operation(approver, api.generate, sif)
                with rejected():
                    operation(approver, api.generate, evp)
                clock.now.return_value = created + timedelta(seconds=1)
                evp_file = operation(approver, api.generate, evp)
                assert operation(approver, api.generate, sif) == sif_file
                revised = operation(maker, prepare, suite.formats[0], payment_date="2027-01-30", supersedes=sif)
                operation(approver, api.approve, revised)
                clock.now.return_value = created + timedelta(seconds=2)
                with patch.object(api, "persist", side_effect=frappe.ValidationError), rejected():
                    operation(approver, api.generate, revised)
                revision_file = operation(approver, api.generate, revised)

            first = b"EDR,00000000000001,012345678,AE392030000000000000456,2027-01-01,2027-01-31,31,98.00,15.34,1\r\n"
            second = b"EDR,00000000000002,012345678,00000000000000000000045,2027-01-01,2027-01-31,31,42.00,0.00,0\r\n"
            breakdown = b"EVP,00000000000001,012345678,0.00,0.00,0.00,0.00,15.34,0.00,0.00\r\n"
            control = b"SCR,0000000012345,600310101,2027-02-01,1314,012027,2,155.34,AED,AE092030000000000000123\r\n"
            for file, stamp, content in (
                (sif_file, "270201131415", first + second + control),
                (evp_file, "270201131416", first + breakdown + second + control),
                (revision_file, "270201131417", first + second + control),
            ):
                artifact = frappe.get_doc("File", file)
                assert artifact.is_private and artifact.owner == "Administrator"
                assert artifact.file_name == f"0000000012345{stamp}.SIF", artifact.file_name
                assert artifact.get_content() in (content, content.decode("ascii"))
                batch = frappe.get_doc(BATCH, artifact.attached_to_name)
                assert (batch.artifact_count, batch.artifact_total) == (2, "155.34")
                assert (batch.dispatch_state, batch.payment_state) == ("Not dispatched", "Unconfirmed")

            site = frappe.local.site

            def request(method, url, token, **kwargs):
                with Client(application, Response, use_cookies=False).open(
                    url, method=method, headers={"Authorization": token, "X-Frappe-Site-Name": site},
                    buffered=True, **kwargs,
                ) as response:
                    return response.status_code

            with ThreadPoolExecutor(max_workers=1) as executor:
                assert executor.submit(request, "GET", artifact.file_url, approver_token).result() == 200
                assert executor.submit(request, "GET", artifact.file_url, no_grant_token).result() >= 400
                assert executor.submit(
                    request, "POST", "/api/resource/File", approver_token,
                    json={"file_url": artifact.file_url, "is_private": 1},
                ).result() >= 400

            # A funding account change invalidates approved bytes, even when the linked account stays the same.
            frappe.set_user("Administrator")
            frappe.db.set_value("Bank Account", suite.account_a, "iban", EMPLOYEE_IBAN)
            frappe.db.commit()
            with rejected():
                operation(approver, api.generate, revised)

            frappe.set_user("Administrator")
            slip = suite.prefix + "-slip-1"
            frappe.db.set_value("Salary Slip", slip, {"leave_without_pay": "0.5", "status": "Withheld"})
            frappe.db.commit()
            blocked = operation(maker, prepare, suite.formats[0], supersedes=revised)
            draft = frappe.get_doc(BATCH, blocked)
            assert draft.payable_total is None
            assert set(draft.lines[0].issues.split(", ")) == {"adcb_requires_positive_submitted_pay", "adcb_unpaid_leave"}
            with rejected():
                operation(approver, api.approve, blocked)

        assert select_production_format(country=suite.country, provider=suite.provider.name,
                                        format_code="SIF", as_of_date="2027-01-31") is None
        assert not adcb.valid_iban("AE002030000000000000123")
        print("ADCB SIF and EVP byte, workflow, and production-gate checks passed.")
    finally:
        suite.cleanup()
