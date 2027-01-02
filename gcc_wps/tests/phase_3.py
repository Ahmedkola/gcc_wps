"""Run against sanctioned synthetic sites with bench execute gcc_wps.tests.phase_3.run."""
import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from urllib.parse import quote
from uuid import uuid4

import frappe
from frappe.app import application
from hrms.payroll.doctype.salary_withholding.salary_withholding import _update_payment_status_in_payroll
from werkzeug.test import Client
from werkzeug.wrappers import Response

from gcc_wps.batches.adapters import FIXTURE_KEY, FIXTURE_PREFIX, FIXTURE_SITES
from gcc_wps.batches.permissions import APPROVER, BATCH, LINE, MAKER
from gcc_wps.masters.constants import EMPLOYEE, FORMAT
from gcc_wps.tests.phase_2 import SyntheticRecords, rejected as raises


class Fixtures(SyntheticRecords):
    def __init__(self):
        super().__init__()
        self.prefix = FIXTURE_PREFIX + uuid4().hex[:10]

    def master_data(self, doctype, **overrides):
        if doctype == FORMAT:
            overrides.setdefault("adapter_key", FIXTURE_KEY)
        return super().master_data(doctype, **overrides)

    def employee(self, suffix):
        doc = self.native("Employee", suffix, first_name="WPS Synthetic", status="Active",
                          company=self.company_a, date_of_joining="2027-01-01")
        self.master(EMPLOYEE, employee=doc.name, identity_value=f"000-SYN-{suffix}")
        return doc.name

    def payroll(self, suffix, employees):
        doc = self.native("Payroll Entry", suffix, company=self.company_a, currency=self.currency,
                          start_date="2027-01-01", end_date="2027-01-31", payroll_frequency="Monthly",
                          docstatus=1, salary_slips_submitted=1)
        for idx, employee in enumerate(employees, 1):
            self.native("Payroll Employee Detail", f"{suffix}-roster-{idx}", parent=doc.name,
                        parenttype=doc.doctype, parentfield="employees", idx=idx, employee=employee)
        return doc.name

    def slip(self, suffix, payroll, employee, pay="12.000", **overrides):
        values = dict(company=self.company_a, currency=self.currency, employee=employee, payroll_entry=payroll,
                      start_date="2027-01-01", end_date="2027-01-31", payroll_frequency="Monthly",
                      net_pay=pay, rounded_total=pay, gross_pay=pay, total_deduction=0,
                      total_working_days=31, payment_days=27, leave_without_pay=1, absent_days=2,
                      unmarked_days=1, status="Submitted", docstatus=1)
        doc = self.native("Salary Slip", suffix, **(values | overrides))
        self.native("Salary Detail", f"{suffix}-detail", parent=doc.name, parenttype=doc.doctype,
                    parentfield="earnings", idx=1, salary_component=self.component, amount=pay,
                    docstatus=doc.docstatus)
        return doc.name

    def cleanup(self):
        frappe.set_user("Administrator")
        frappe.db.rollback()
        batches = frappe.get_all(BATCH, filters={"company": self.company_a}, pluck="name")
        for name in batches:
            frappe.db.delete("Comment", {"reference_doctype": BATCH, "reference_name": name})
            for file in frappe.get_all("File", filters={"attached_to_doctype": BATCH, "attached_to_name": name},
                                       pluck="name"):
                doc = frappe.get_doc("File", file)
                frappe.db.delete("File", {"name": file})
                if not frappe.db.exists("File", {"file_url": doc.file_url}):
                    doc.delete_file_data_content()
            frappe.db.delete(LINE, {"parent": name, "parenttype": BATCH})
            frappe.db.delete(BATCH, {"name": name})
        frappe.db.commit()
        super().cleanup()


def run():
    site = frappe.local.site
    if site not in FIXTURE_SITES:
        raise RuntimeError("Run Phase 3 only on an authorized synthetic site.")
    frappe.set_user("Administrator")
    suite = Fixtures()
    get_site_config = frappe.get_site_config

    def fixture_config(*args, **kwargs):
        config = frappe._dict(get_site_config(*args, **kwargs))
        if frappe.local.site == site:
            config.wps_phase3_synthetic_fixture = 1
        return config

    def http(method, path, token, payload=None, params=None):
        response = Client(application, Response, use_cookies=False).open(
            path, method=method, headers={"Authorization": token, "X-Frappe-Site-Name": site},
            json=payload, query_string=params, buffered=True,
        )
        try:
            return response.status_code, response.get_json(silent=True), response.get_data()
        finally:
            response.close()

    def rpc(action, token, **values):
        return http("POST", f"/api/method/gcc_wps.batches.api.{action}", token, payload=values)

    def ok(response):
        assert response[0] == 200, (response[0], response[1] and response[1].get('exception'))
        return response[1]["message"]

    def rejected(response):
        assert response[0] >= 400, response[:2]

    def parallel(call):
        barrier = Barrier(2)

        def invoke():
            barrier.wait(timeout=10)
            return call()

        return [job.result(timeout=30) for job in (executor.submit(invoke), executor.submit(invoke))]

    try:
        suite.create_graph()
        draft_format = suite.master(FORMAT, version="DRAFT", disabled=1)
        suite.master(FORMAT, version="FUTURE", disabled=1, valid_from="2027-02-01")
        maker, maker_token = suite.user("maker", [MAKER, APPROVER, "HR Manager", "Accounts User"], suite.company_a)
        approver_user, approver = suite.user("approver", [APPROVER, "HR Manager", "Accounts User"], suite.company_a)
        _, foreign = suite.user("foreign", [MAKER, APPROVER, "HR Manager"], suite.company_b)
        _, no_grant = suite.user("no-grant", [MAKER, APPROVER, "HR Manager"])
        _, no_native = suite.user("no-native", [MAKER, APPROVER], suite.company_a)
        _, no_wps = suite.user("no-wps", ["HR Manager"], suite.company_a)
        labels = ("draft", "cancelled", "missing", "wrong", "multiple", "duplicate", "withheld", "zero")
        employees = {label: suite.employee(label) for label in labels}
        mixed = suite.payroll("mixed", [*employees.values(), employees["duplicate"]])
        suite.slip("draft-slip", mixed, employees["draft"], docstatus=0, status="Draft")
        suite.slip("cancelled-slip", mixed, employees["cancelled"], docstatus=2, status="Cancelled")
        suite.slip("wrong-slip", mixed, employees["wrong"], currency="WPS-WRONG")
        for idx in range(2):
            suite.slip(f"multiple-slip-{idx}", mixed, employees["multiple"])
        hold = suite.slip("withheld-slip", mixed, employees["withheld"], status="Withheld")
        withholding = frappe._dict(employee=employees["withheld"], salary_withholding=suite.prefix + "-hold",
                           salary_withholding_cycle=suite.prefix + "-cycle")
        frappe.db.set_value("Salary Slip", hold, {key: value for key, value in withholding.items() if key != "employee"})
        suite.slip("zero-slip", mixed, employees["zero"], pay="0")
        clean = suite.payroll("clean", [suite.employee_a, employees["withheld"], employees["zero"]])
        payable_account = suite.native("Account", "payable", company=suite.company_a,
                                       account_currency=suite.currency).name
        frappe.db.set_value("Payroll Entry", clean, "payroll_payable_account", payable_account)
        clean_slip = suite.slip("clean-slip", clean, suite.employee_a, pay="12.001")
        # Move these two coverage cases to the clean run only after checking the mixed run.

        def prepare(token, payroll=clean, **extra):
            return rpc("prepare", token, **(dict(payroll_entry=payroll, employer_profile=suite.employer_a.name,
                        export_format=suite.format.name, payment_date="2027-01-31") | extra))

        batch_url = "/api/resource/" + quote(BATCH)
        frappe.db.commit()
        with patch.object(frappe, "get_site_config", fixture_config), ThreadPoolExecutor(max_workers=3) as executor:
            call = lambda fn, *args, **kwargs: executor.submit(fn, *args, **kwargs).result(timeout=30)
            for token in (foreign, no_grant, no_native, no_wps, approver):
                rejected(call(prepare, token))
            rejected(call(http, "GET", "/api/method/gcc_wps.batches.api.prepare", maker_token,
                          params={"payroll_entry": clean}))
            option_args = dict(payroll_entry=clean, employer_profile=suite.employer_a.name)
            assert ok(call(rpc, "format_options", maker_token, **option_args)) == []
            compatible = ok(call(rpc, "format_options", maker_token, payment_date="2027-01-31", **option_args))
            assert compatible == [
                {"id": suite.format.name, "code": "TEST", "version": "0001", "status": "Synthetic only"},
                {"id": draft_format.name, "code": "TEST", "version": "DRAFT", "status": "Draft only"},
            ]
            for token in (foreign, no_grant, no_native, no_wps, approver):
                rejected(call(rpc, "format_options", token, payment_date="2027-01-31", **option_args))
            rejected(call(rpc, "format_options", maker_token, payroll_entry=clean,
                          employer_profile=suite.employer_b.name, payment_date="2027-01-31"))
            mixed_batch = ok(call(prepare, maker_token, mixed))
            mixed_doc = frappe.get_doc(BATCH, mixed_batch)
            rows = {line.employee: line for line in mixed_doc.lines}
            for label, issue in zip(labels, ("draft_slip", "cancelled_slip", "missing_slip", "wrong_scope",
                                             "multiple_slips", "duplicate_roster"), strict=False):
                assert issue in rows[employees[label]].issues, (label, rows[employees[label]].issues)
            assert all(not rows[employees[status]].payable for status in ("draft", "cancelled"))
            assert rows[employees["withheld"]].coverage == "withheld"
            assert Decimal(rows[employees["withheld"]].payable) == 0
            assert rows[employees["zero"]].coverage == "zero_calculated"
            rejected(call(rpc, "approve", approver, name=mixed_batch))
            frappe.db.rollback()

            _update_payment_status_in_payroll([withholding])
            frappe.db.commit()
            rejected(call(prepare, maker_token, mixed))
            released = ok(call(prepare, maker_token, mixed, supersedes=mixed_batch))
            released_doc = frappe.get_doc(BATCH, released)
            line = next(line for line in released_doc.lines if line.employee == employees["withheld"])
            assert line.coverage == "submitted" and Decimal(line.payable) == 12
            assert withholding["salary_withholding"] in released_doc.snapshot
            assert withholding["salary_withholding_cycle"] in released_doc.snapshot
            assert withholding["salary_withholding"] not in call(http, "GET", batch_url + "/" + released, maker_token)[2].decode()
            _update_payment_status_in_payroll([withholding], cancel=True)
            frappe.db.commit()
            reversed_name = ok(call(prepare, maker_token, mixed, supersedes=released))
            reversed_doc = frappe.get_doc(BATCH, reversed_name)
            line = next(line for line in reversed_doc.lines if line.employee == employees["withheld"])
            assert line.coverage == "withheld" and Decimal(line.payable) == 0

            for field in ("withheld", "zero"):
                frappe.db.set_value("Salary Slip", f"{suite.prefix}-{field}-slip", "payroll_entry", clean)
            frappe.db.commit()
            requests = parallel(lambda: prepare(maker_token))
            name = ok(requests[0])
            assert ok(requests[1]) == name
            rejected(call(prepare, maker_token, payment_date="2027-02-01"))
            doc = frappe.get_doc(BATCH, name)
            assert doc.prepared_by == maker and doc.revision == 1
            assert [line.payable for line in doc.lines] == ["12.001", "0.000", "0.000"]
            assert doc.net_total == "24.001" and doc.rounded_total == "24.001"
            assert doc.erp_voucher_state == "none_observed"
            assert doc.payable_total == "12.001" and not doc.erp_voucher_total
            assert Decimal(doc.lines[0].payment_days) == 27
            response = call(http, "GET", batch_url + "/" + name, maker_token)
            assert response[0] == 200 and "snapshot" not in response[1]["data"]
            assert suite.employee_profile.account_value.encode() not in response[2]
            rejected(call(http, "GET", batch_url + "/" + name, foreign))
            rejected(call(http, "GET", "/api/resource/" + quote(LINE) + "/" + doc.lines[0].name, foreign))
            rejected(call(http, "GET", "/api/resource/" + quote(LINE), maker_token,
                          params={"parent": "Salary Slip"}))
            listing = call(http, "GET", batch_url, foreign, params={"filters": json.dumps({"name": name})})
            assert listing[0] == 200 and listing[1]["data"] == []
            rejected(call(http, "PUT", batch_url + "/" + name, maker_token, {"phase_state": "Approved"}))
            rejected(call(http, "POST", batch_url, maker_token, {"company": suite.company_a}))
            rejected(call(rpc, "approve", maker_token, name=name))
            rejected(call(rpc, "approve", no_native, name=name))
            rejected(call(rpc, "generate", approver, name=name))
            assert ok(call(rpc, "approve", approver, name=name)) == name
            results = parallel(lambda: rpc("generate", approver, name=name))
            file = ok(results[0])
            assert ok(results[1]) == file
            frappe.db.rollback()
            stored = frappe.get_doc("File", file)
            assert stored.is_private and stored.owner == "Administrator"
            assert frappe.db.get_value(BATCH, name, "docstatus") == 1
            with raises():
                frappe.delete_doc("File", file, ignore_permissions=True)
            frappe.db.rollback()
            assert stored.exists_on_disk()
            rejected(call(http, "PUT", batch_url + "/" + name, approver, {"phase_state": "Prepared"}))
            assert frappe.db.count("File", {"attached_to_doctype": BATCH, "attached_to_name": name}) == 1
            assert call(http, "GET", stored.file_url, approver)[0] == 200
            rejected(call(http, "GET", stored.file_url, foreign))
            rejected(call(http, "GET", stored.file_url, no_grant))
            rejected(call(http, "POST", "/api/resource/File", approver,
                          {"file_url": stored.file_url, "is_private": 1}))
            assert json.loads(stored.get_content())["total"] == "12.001"
            grant = frappe.get_doc("User Permission", {"user": approver_user, "allow": "Company"})
            grant.delete(ignore_permissions=True)
            frappe.db.commit()
            rejected(call(http, "GET", stored.file_url, approver))
            rejected(call(rpc, "generate", approver, name=name))
            new_grant = frappe.get_doc({
                "doctype": "User Permission", "user": approver_user, "allow": "Company",
                "for_value": suite.company_a, "apply_to_all_doctypes": 1, "hide_descendants": 1,
            }).insert(ignore_permissions=True)
            suite.entries.append(("User Permission", new_grant.name))
            frappe.db.commit()
            assert ok(call(rpc, "generate", approver, name=name)) == file
            assert frappe.db.get_value(BATCH, name, ["dispatch_state", "payment_state"]) == (
                "Not dispatched", "Unconfirmed",
            )
            frappe.db.set_value("Salary Slip", clean_slip, "docstatus", 2)
            frappe.db.commit()
            rejected(call(rpc, "generate", approver, name=name))
            rejected(call(prepare, maker_token))
            superseding = ok(call(prepare, maker_token, supersedes=name))
            assert superseding != name
            assert ok(call(prepare, maker_token, supersedes=name)) == superseding

            frappe.db.set_value("Salary Slip", clean_slip, {"docstatus": 1, "rounded_total": "12.000"})
            frappe.db.set_value("WPS Salary Component Mapping", suite.mapping.name, "disabled", 1)
            frappe.db.commit()
            bad = ok(call(prepare, maker_token, supersedes=superseding))
            line = frappe.get_doc(BATCH, bad).lines[0]
            assert "component_mapping" in line.issues and "fixture_net_rounded_mismatch" in line.issues
            rejected(call(rpc, "approve", approver, name=bad))

            frappe.db.set_value("WPS Salary Component Mapping", suite.mapping.name, "disabled", 0)
            frappe.db.set_value("Salary Slip", clean_slip, {"net_pay": "12.0001", "rounded_total": "12.0001"})
            frappe.db.commit()
            precision = ok(call(prepare, maker_token, supersedes=bad))
            assert "fixture_precision" in frappe.get_doc(BATCH, precision).lines[0].issues
            rejected(call(rpc, "approve", approver, name=precision))
            frappe.db.set_value("Salary Slip", clean_slip, {"net_pay": "12.001", "rounded_total": "12.001"})
            voucher = suite.native("Journal Entry", "voucher", company=suite.company_a,
                                   voucher_type="Bank Entry", docstatus=1)
            suite.native("Journal Entry Account", "voucher-row", parent=voucher.name, parenttype=voucher.doctype,
                         parentfield="accounts", idx=1, account=payable_account, account_currency=suite.currency,
                         reference_type="Payroll Entry", reference_name=clean, debit_in_account_currency="10",
                         docstatus=1)
            frappe.db.commit()
            mismatch = ok(call(prepare, maker_token, supersedes=precision))
            voucher_batch = frappe.get_doc(BATCH, mismatch)
            assert voucher_batch.erp_voucher_state == "submitted_candidate"
            assert Decimal(voucher_batch.erp_voucher_total) == 10
            assert "fixture_voucher_reconciliation" in voucher_batch.issues
            rejected(call(rpc, "approve", approver, name=mismatch))

            frappe.db.set_single_value("WPS Settings", "allow_synthetic_formats", 0)
            frappe.db.commit()
            business = ok(call(prepare, maker_token, supersedes=mismatch))
            business_doc = frappe.get_doc(BATCH, business)
            assert "business_payable_unresolved" in business_doc.issues
            assert not business_doc.payable_total and Decimal(business_doc.erp_voucher_total) == 10
            rejected(call(rpc, "approve", approver, name=business))

            frappe.db.set_value("WPS Country Configuration", suite.rule.name, "date_basis", "payroll_period_end")
            frappe.db.set_value(FORMAT, suite.format.name, "date_basis", "payroll_period_end")
            frappe.db.commit()
            assert ok(call(rpc, "format_options", maker_token, **option_args)) == [compatible[0]]

            frappe.db.set_value("Payroll Entry", clean, "docstatus", 2)
            frappe.db.commit()
            rejected(call(prepare, maker_token, supersedes=business))
    finally:
        if hasattr(suite, "company_a"):
            suite.cleanup()
    print("Phase 3 routes, coverage, revisions, reconciliation and private fixture checks passed.")
