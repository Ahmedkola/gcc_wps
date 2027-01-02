from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

import frappe
from frappe.utils import password

from gcc_wps.masters.constants import (
    CONFIGURATION_MANAGER, COUNTRY, EMPLOYEE, EMPLOYER, FINANCE, FORMAT, MAPPING,
    MASTERS, PROVIDER, SETTINGS, SENSITIVE_FIELDS,
)


TEST_SITES = {
    "gcc-wps-v15-test.localhost", "pdc-v16-test.localhost",
    "gcc-wps-phase2-v15-fresh.localhost", "gcc-wps-phase2-v16-fresh.localhost",
}


def protect_site():
    site = frappe.local.site
    if site not in TEST_SITES:
        raise RuntimeError("Run the synthetic WPS suite on an authorized Phase 2 test site.")
    frappe.set_user("Administrator")


class SyntheticRecords:
    def __init__(self):
        self.prefix = "WPS-SYN-" + uuid4().hex[:10]
        self.entries = []
        self.original_synthetic_setting = frappe.db.get_single_value(SETTINGS, "allow_synthetic_formats", cache=False)

    def native(self, doctype, suffix, **values):
        name = self.prefix + "-" + suffix
        doc = frappe.get_doc({"doctype": doctype, "name": name, **values})
        doc.db_insert()
        self.entries.append((doc.doctype, doc.name))
        return doc

    def master(self, doctype, **values):
        doc = frappe.get_doc(self.master_data(doctype, **values)).insert()
        self.entries.append((doc.doctype, doc.name))
        return doc

    def user(self, suffix, roles, company=None):
        email = f"{self.prefix.lower()}-{suffix}@example.com"
        key, secret = uuid4().hex, uuid4().hex
        user = frappe.get_doc({
            "doctype": "User", "name": email, "email": email, "first_name": "WPS Synthetic",
            "full_name": "WPS Synthetic", "api_key": key, "enabled": 1, "user_type": "System User",
        })
        user.db_insert()
        self.entries.append(("User", user.name))
        for index, role in enumerate(roles, 1):
            self.native("Has Role", f"{suffix}-role-{index}", role=role, parent=user.name,
                parenttype="User", parentfield="roles", idx=index)
        if hasattr(password, "set_api_secret"):
            password.set_api_secret(user.name, secret)
        else:
            password.set_encrypted_password("User", user.name, secret, "api_secret")
        if company:
            grant = frappe.get_doc({
                "doctype": "User Permission", "user": user.name, "allow": "Company",
                "for_value": company, "apply_to_all_doctypes": 1, "hide_descendants": 1,
            }).insert(ignore_permissions=True)
            self.entries.append(("User Permission", grant.name))
        return user.name, f"token {key}:{secret}"

    def create_graph(self):
        country = self.native("Country", "country", country_name=self.prefix, code="qx")
        country_b = self.native("Country", "country-b", country_name=self.prefix + "-B", code="qz")
        currency = self.native("Currency", "currency", currency_name=self.prefix, enabled=1)
        currency_b = self.native("Currency", "currency-b", currency_name=self.prefix + "-B", enabled=1)
        self.country = country.name
        self.country_code = "QX"
        self.country_b = country_b.name
        self.currency = currency.name
        self.currency_b = currency_b.name
        self.company_a = self.native(
            "Company", "company-a", company_name=self.prefix + "-A", country=self.country,
            default_currency=self.currency,
        ).name
        self.company_b = self.native(
            "Company", "company-b", company_name=self.prefix + "-B", country=self.country,
            default_currency=self.currency,
        ).name
        self.account_a = self.native(
            "Bank Account", "bank-a", account_name=self.prefix + "-BANK-A",
            company=self.company_a, is_company_account=1,
        ).name
        self.account_b = self.native(
            "Bank Account", "bank-b", account_name=self.prefix + "-BANK-B",
            company=self.company_b, is_company_account=1,
        ).name
        self.employee_a = self.native(
            "Employee", "employee-a", first_name="Synthetic A", employee_name="Synthetic A",
            status="Active", company=self.company_a, date_of_joining="2027-01-01",
        ).name
        self.employee_b = self.native(
            "Employee", "employee-b", first_name="Synthetic B", employee_name="Synthetic B",
            status="Active", company=self.company_b, date_of_joining="2027-01-01",
        ).name
        self.component = self.native(
            "Salary Component", "salary-component", salary_component=self.prefix, type="Earning",
        ).name

        settings = frappe.get_doc(SETTINGS)
        settings.allow_synthetic_formats = 1
        settings.save()
        self.rule = self.master(COUNTRY)
        self.provider = self.master(PROVIDER)
        self.format = self.master(FORMAT)
        self.employer_a = self.master(EMPLOYER)
        self.employer_b = self.master(
            EMPLOYER, company=self.company_b, payer_company=self.company_b, bank_account=self.account_b,
        )
        self.employee_profile = self.master(EMPLOYEE)
        self.mapping = self.master(MAPPING)

    def master_data(self, doctype, **overrides):
        data = {
            "doctype": doctype, "country": self.country, "valid_from": "2027-01-01",
            "disabled": 0, "valid_to": "2027-12-31",
        }
        if doctype in (COUNTRY, PROVIDER, FORMAT, EMPLOYER):
            data.update(currency=self.currency, synthetic_only=1)
        if doctype == COUNTRY:
            data.update(
                country_code=self.country_code, rule_family="wage_protection", timezone="UTC",
                date_basis="payment_date", source_reference="Synthetic test",
            )
        elif doctype == PROVIDER:
            data.update(
                provider_code="0001-A", provider_name="Synthetic Provider", provider_type="other",
                channel_code="0002.B", channel_name="Synthetic Channel", channel_mode="employer_upload",
                source_reference="Synthetic test",
            )
        elif doctype == FORMAT:
            data.update(
                provider=self.provider.name, format_code="TEST", version="0001",
                date_basis="payment_date", evidence_reference="Synthetic test",
            )
        elif doctype == EMPLOYER:
            data.update(
                company=self.company_a, payer_company=self.company_a, provider=self.provider.name,
                bank_account=self.account_a, employer_code="0003-C", legal_name="Synthetic Employer",
                registration_type="TEST", registration_id="00001234-._ / test-construct",
                payer_code="00005678-._ / payer-test",
            )
        elif doctype == EMPLOYEE:
            data.update(
                company=self.company_a, employer_profile=self.employer_a.name, employee=self.employee_a,
                identity_type="TEST", identity_value="0000123456789012345678900000000000000000000000.X",
                account_type="provider_reference", account_value="00009012!._ - synthetic",
                account_currency=self.currency,
            )
        elif doctype == MAPPING:
            data.update(
                company=self.company_a, employer_profile=self.employer_a.name, export_format=self.format.name,
                salary_component=self.component, direction="earning", provider_category="000A",
                inclusion_policy="include",
            )
        return {**data, **overrides}

    def cleanup(self):
        frappe.set_user("Administrator")
        frappe.db.rollback()
        for doctype, name in reversed(self.entries):
            if doctype == "User":
                frappe.db.delete("Has Role", {"parent": name, "parenttype": "User"})
                frappe.db.delete("__Auth", {"doctype": "User", "name": name})
                frappe.clear_cache(user=name)
            frappe.db.delete(doctype, {"name": name})
        frappe.db.set_single_value(SETTINGS, "allow_synthetic_formats", self.original_synthetic_setting)
        frappe.db.commit()


@contextmanager
def rejected(exc=frappe.ValidationError):
    try:
        yield
    except exc:
        frappe.clear_messages()
    else:
        raise AssertionError(f"Expected {exc.__name__}")


def run_integrity():
    """Run using bench --site SITE execute gcc_wps.tests.phase_2.run_integrity."""
    from gcc_wps.masters.selection import select_production_format

    protect_site()
    suite = SyntheticRecords()
    try:
        names = frappe.get_all("DocType", filters={"module": "GCC Wage Protection System"}, pluck="name")
        assert set(names) - {"WPS Batch", "WPS Batch Line"} == set(MASTERS), names
        for doctype in MASTERS:
            meta = frappe.get_meta(doctype)
            assert all(not getattr(perm, right) for perm in meta.permissions for right in (
                "delete", "export", "share", "import", "report", "print", "submit", "cancel",
            ))
            for key in SENSITIVE_FIELDS.get(doctype, ()):
                assert meta.get_field(key).permlevel == 1
        for doctype in (COUNTRY, PROVIDER, EMPLOYEE, MAPPING):
            assert frappe.db.has_index(f"tab{doctype}", "wps_unique_scope_start")
        assert frappe.get_meta(FORMAT).get_field("scope_key").unique

        suite.create_graph()
        for doc in (suite.employer_a, suite.employee_profile):
            reread = frappe.get_doc(doc.doctype, doc.name)
            for field in SENSITIVE_FIELDS[doc.doctype]:
                assert reread.get(field) == doc.get(field), field

        for doctype in set(MASTERS) - {SETTINGS}:
            with rejected():
                suite.master(doctype, valid_from="2027-06-02", valid_to="2027-06-01")
            with rejected():
                suite.master(doctype, disabled=1)
        for parent in (suite.rule, suite.provider, suite.format, suite.employer_a):
            with rejected():
                parent.disabled = 1
                parent.save()
            parent.reload()
        with rejected():
            suite.master(EMPLOYEE, employee=suite.employee_b, valid_from="2027-04-01")
        with rejected():
            suite.master(EMPLOYEE, account_currency=suite.currency_b, valid_from="2027-04-01")
        with rejected():
            suite.master(EMPLOYEE, company=suite.company_b, employee=suite.employee_b, valid_from="2027-04-01")
        with rejected():
            suite.master(EMPLOYER, bank_account=suite.account_b, valid_from="2027-04-01")
        party_account = suite.native(
            "Bank Account", "party-bank", account_name=suite.prefix + "-PARTY",
            company=suite.company_a, is_company_account=0,
        )
        with rejected():
            suite.master(EMPLOYER, payer_code="0000-SYN-PARTY", bank_account=party_account.name)
        with rejected():
            suite.master(EMPLOYER, payer_code="0000-SYN-DIFFERENT", valid_from="2027-02-01", valid_to=None)

        departed = suite.native(
            "Employee", "historical-employee", first_name="Synthetic Historical",
            employee_name="Synthetic Historical", status="Left", company=suite.company_a,
            date_of_joining="2027-02-01", relieving_date="2027-07-31",
        )
        suite.master(
            EMPLOYEE, employee=departed.name, identity_value="000-SYN-HIST",
            valid_from="2027-02-01", valid_to="2027-07-31",
        )
        with rejected():
            suite.master(
                EMPLOYEE, employee=departed.name, identity_value="000-SYN-HIST-LATE",
                valid_from="2027-08-01", valid_to="2027-08-10",
            )
        with rejected():
            suite.master(MAPPING, employer_profile=None, valid_from="2027-03-01")
        with rejected():
            suite.master(MAPPING, direction="deduction", valid_from="2027-04-01")
        with rejected():
            suite.master(EMPLOYEE, company=suite.company_b, employee=suite.employee_b,
                employer_profile=suite.employer_b.name, valid_from="2027-02-01")
        with rejected():
            suite.master(EMPLOYEE, identity_type="ANOTHER", valid_from="2027-02-01")
        with rejected():
            suite.master(PROVIDER, valid_from="2027-12-31", valid_to=None)
        suite.master(COUNTRY, rule_family="roster", valid_from="2027-05-01", valid_to="2027-06-01")
        suite.master(COUNTRY, rule_family="roster", valid_from="2027-06-02", valid_to="2027-07-01")
        with rejected():
            suite.master(COUNTRY, rule_family="roster", valid_from="2027-06-01", valid_to="2027-06-30")
        draft = suite.master(PROVIDER, disabled=1, valid_from="2027-02-01")
        draft.disabled = 0
        with rejected():
            draft.save()

        with rejected():
            suite.format.evidence_reference = "Attempted change"
            suite.format.save()
        suite.format.reload()
        suite.mapping.disabled = 1
        suite.mapping.save()
        suite.format.disabled = 1
        suite.format.save()
        with rejected():
            suite.format.disabled = 0
            suite.format.save()
        suite.format.reload()
        suite.master(FORMAT, version="0002", supersedes_format=suite.format.name)
        with rejected():
            suite.master(FORMAT, version="0003", synthetic_only=0)
        with rejected():
            suite.master(FORMAT, version="0004", disabled=1, production_approved=1)

        for field in ("production_environment", "production_formats_enabled"):
            settings = frappe.get_doc(SETTINGS)
            settings.set(field, 1)
            with rejected():
                settings.save()
            frappe.db.set_single_value(SETTINGS, field, 1)
        frappe.db.set_value(FORMAT, suite.format.name, "production_approved", 1)
        assert select_production_format(
            country=suite.country, provider=suite.provider.name, format_code="TEST", as_of_date="2027-03-01",
        ) is None
    finally:
        frappe.db.rollback()
    print("Phase 2 schema, date validation, identifiers, relationships, format lifecycle and production gate passed.")


def run_routes():
    """Exercise native v1 REST and RPC routes through Frappe's WSGI application."""
    import json
    from unittest.mock import patch

    from frappe.app import application
    from frappe.utils.background_jobs import execute_job
    from werkzeug.test import Client
    from werkzeug.wrappers import Response

    from gcc_wps.masters.permissions import bulk_update_permission
    from gcc_wps.masters.routes import run_queued_update

    protect_site()
    site = frappe.local.site
    suite = SyntheticRecords()
    try:
        suite.create_graph()
        maker, maker_token = suite.user("maker", ["WPS Payroll Maker"], suite.company_a)
        _, maker_b_token = suite.user("maker-b", ["WPS Payroll Maker"], suite.company_b)
        _, no_grant = suite.user("no-grant", ["WPS Payroll Maker"])
        _, no_role = suite.user("no-role", [], suite.company_a)
        _, neither = suite.user("neither", [])
        _, system = suite.user("system", ["System Manager"], suite.company_a)
        _, system_mixed = suite.user("system-mixed", ["System Manager", CONFIGURATION_MANAGER], suite.company_a)
        _, finance = suite.user("finance", [FINANCE], suite.company_a)
        config, config_token = suite.user(
            "config", [CONFIGURATION_MANAGER, "HR User", "Accounts User"], suite.company_a,
        )
        bulk_form = frappe.get_doc("Bulk Update").as_dict()
        unrelated = frappe.get_doc({**bulk_form, "document_type": "Company"})
        expect_defer = None if frappe.__version__.startswith("15.") else True
        assert bulk_update_permission(unrelated) is expect_defer
        bulk_form.update(document_type=EMPLOYER, field="legal_name", update_value="Denied")
        frappe.db.commit()

        def http(method, path, token, params=None, payload=None):
            def open_request():
                client = Client(application, Response, use_cookies=False)
                response = client.open(
                    path, method=method, headers={
                        "Authorization": token, "X-Frappe-Site-Name": site, "Accept": "application/json",
                    }, query_string=params, json=payload, buffered=True,
                )
                try:
                    return response.status_code, response.get_data(as_text=True), response.get_json(silent=True)
                finally:
                    response.close()

            with ThreadPoolExecutor(max_workers=1) as executor:
                return executor.submit(open_request).result()

        def rpc(http_method, endpoint, token, **fields):
            path = f"/api/method/{endpoint}"
            return http(http_method, path, token, params=fields) if http_method == "GET" else http(
                http_method, path, token, payload=fields,
            )

        path = "/api/resource/" + quote(EMPLOYER)
        document_path = lambda name: path + "/" + quote(name)
        employer_a, employer_b = suite.employer_a.name, suite.employer_b.name
        names = json.dumps({"name": ["in", [employer_a, employer_b]]})
        safe = json.dumps(["name", "legal_name"])
        restricted = json.dumps(["name", "registration_id"])
        secrets = [suite.employer_a.registration_id, suite.employer_a.payer_code, suite.account_a]

        def assert_denied(response):
            assert 400 <= response[0] < 500, response
            assert all(secret not in response[1] for secret in secrets), response[0]

        result = http("GET", path, maker_token, params={"filters": names, "fields": safe})
        assert result[0] == 200 and [row["name"] for row in result[2]["data"]] == [employer_a], result
        result = http("GET", path, maker_b_token, params={"filters": names, "fields": safe})
        assert result[0] == 200 and [row["name"] for row in result[2]["data"]] == [employer_b], result
        for token in (no_grant, system_mixed):
            response = http("GET", path, token, params={"filters": names, "fields": safe})
            assert response[0] == 200 and response[2]["data"] == [], response
        for token in (neither, no_role, system):
            assert_denied(http("GET", path, token, params={"filters": names, "fields": safe}))
        assert_denied(http("GET", path, maker_token, params={"filters": names, "fields": restricted}))

        readers = (
            lambda name, token: http("GET", document_path(name), token),
            lambda name, token: rpc("GET", "frappe.client.get", token, doctype=EMPLOYER, name=name),
            lambda name, token: rpc("GET", "frappe.desk.form.load.getdoc", token, doctype=EMPLOYER, name=name),
        )
        for read in readers:
            response = read(employer_a, maker_token)
            assert response[0] == 200 and employer_a in response[1], response
            assert all(secret not in response[1] for secret in secrets), response
            for token in (no_grant, no_role, system_mixed, system, maker_b_token):
                assert_denied(read(employer_a, token))
            assert_denied(read(employer_b, maker_token))
            missing = read("WPS-SYN-missing", maker_token)
            if missing[0] < 400:
                assert missing[2].get("message") in (None, []) and not missing[2].get("data"), missing
            else:
                assert_denied(missing)

        response = http("GET", document_path(employer_a), config_token)
        assert response[0] == 200 and response[2]["data"]["registration_id"] == secrets[0], response
        finance_employee = http("GET", "/api/resource/" + quote(EMPLOYEE) + "/" + suite.employee_profile.name, finance)
        assert finance_employee[0] >= 400 and suite.employee_profile.identity_value not in finance_employee[1], finance_employee

        for method in ("frappe.desk.reportview.get", "frappe.desk.reportview.get_list", "frappe.desk.reportview.get_count"):
            response = rpc("GET", method, no_grant, doctype=EMPLOYER, filters=names, fields=safe)
            assert response[0] == 200 and employer_a not in response[1] and employer_b not in response[1], response
            assert_denied(rpc("GET", method, maker_token, doctype=EMPLOYER, filters=names, fields=restricted))
        for token in (no_grant, maker_b_token):
            response = rpc(
                "GET", "frappe.client.get_value", token, doctype=EMPLOYER, fieldname="legal_name",
                filters=json.dumps({"name": employer_a}),
            )
            assert response[0] == 200 and response[2].get("message") in ({}, None), response
        assert_denied(rpc(
            "GET", "frappe.client.get_value", maker_token, doctype=EMPLOYER,
            fieldname="registration_id", filters=json.dumps({"name": employer_a}),
        ))

        search_args = {"doctype": EMPLOYER, "txt": "Synthetic Employer"}
        link = "frappe.desk.search.search_link"
        response = rpc("GET", link, maker_token, **search_args)
        assert response[0] == 200 and employer_a in response[1] and employer_b not in response[1], response
        assert all(secret not in response[1] for secret in secrets), response
        response = rpc("GET", link, no_grant, **search_args)
        assert response[0] == 200 and employer_a not in response[1], response
        assert_denied(rpc("GET", link, no_role, **search_args))
        provider_filters = {"company": suite.company_a, "as_of_date": "2027-02-01"}
        response = rpc("GET", link, maker_token, doctype=PROVIDER, txt="Synthetic", filters=json.dumps(provider_filters))
        assert response[0] == 200 and suite.provider.name in response[1], response
        for filters in (
            {**provider_filters, "company": suite.company_b}, {**provider_filters, "as_of_date": "2029-01-01"}, {},
        ):
            response = rpc("GET", link, maker_token, doctype=PROVIDER, txt="Synthetic", filters=json.dumps(filters))
            assert response[0] == 200 and suite.provider.name not in response[1], response

        attempted = "WPS-SYN-FORGED-SECRET"
        assert_denied(http("PUT", document_path(employer_a), maker_token, payload={"payer_code": attempted}))
        assert_denied(http("PUT", document_path(employer_b), config_token, payload={"legal_name": "Denied"}))
        assert_denied(http("PUT", document_path("WPS-SYN-missing"), config_token, payload={"legal_name": "Denied"}))
        assert_denied(http("PUT", document_path(employer_a), config_token, payload={"bank_account": suite.account_b}))
        instance = suite.master_data(EMPLOYER, disabled=1, employer_code="0004-REST")
        assert_denied(http("POST", path, maker_token, payload=instance))
        response = http("POST", path, config_token, payload=instance)
        assert response[0] == 200 and response[2]["data"]["registration_id"] == secrets[0], response
        new_name = response[2]["data"]["name"]
        suite.entries.append((EMPLOYER, new_name))
        response = http("PUT", document_path(new_name), config_token, payload={"legal_name": "Synthetic REST update"})
        assert response[0] == 200 and response[2]["data"]["legal_name"] == "Synthetic REST update", response

        save = "frappe.desk.form.save.savedocs"
        desk_doc = suite.master_data(
            EMPLOYER, disabled=1, employer_code="0005-DESK", __islocal=1, name="new-wps-employer-profile-1",
        )
        assert_denied(rpc("POST", save, maker_token, doc=json.dumps(desk_doc), action="Save"))
        response = rpc("POST", save, config_token, doc=json.dumps(desk_doc), action="Save")
        assert response[0] == 200, response
        desk_name = response[2]["docs"][0]["name"]
        suite.entries.append((EMPLOYER, desk_name))

        export = "frappe.desk.reportview.export_query"
        export_args = {"doctype": EMPLOYER, "fields": safe, "file_format_type": "CSV"}
        assert_denied(rpc("POST", export, maker_token, **export_args))
        response = rpc("POST", export, system_mixed, **export_args)
        assert response[0] == 200 and employer_a not in response[1] and employer_b not in response[1], response
        data_export = "frappe.core.doctype.data_import.data_import.download_template"
        template_args = {
            "doctype": EMPLOYER,
            "export_fields": json.dumps({EMPLOYER: ["name", "legal_name"]}),
            "export_records": "all",
        }
        assert_denied(rpc("GET", data_export, maker_token, **template_args))
        response = rpc("GET", data_export, system_mixed, **template_args)
        assert response[0] == 200 and employer_a not in response[1] and employer_b not in response[1], response
        response = rpc(
            "POST", "frappe.handler.run_doc_method", system_mixed,
            method="bulk_update", docs=frappe.as_json(bulk_form),
        )
        assert_denied(response)

        bulk = "frappe.desk.doctype.bulk_update.bulk_update.submit_cancel_or_update_docs"
        response = rpc("POST", bulk, config_token, doctype=EMPLOYER,
            docnames=[employer_a, employer_b, "WPS-SYN-missing"], action="update", data={"legal_name": "Synthetic bulk"})
        assert response[0] == 200 and response[2]["message"] == [employer_b, "WPS-SYN-missing"], response
        frappe.db.rollback()
        assert frappe.db.get_value(EMPLOYER, employer_a, "legal_name") == "Synthetic bulk"
        assert frappe.db.get_value(EMPLOYER, employer_b, "legal_name") == "Synthetic Employer"
        assert run_queued_update(EMPLOYER, [employer_b], {"legal_name": "Denied"}, None, config) == [employer_b]
        queued_names = [employer_a, employer_b, *[f"WPS-SYN-missing-{i}" for i in range(18)]]
        with patch("frappe.enqueue") as enqueue:
            response = rpc("POST", bulk, config_token, doctype=EMPLOYER, docnames=queued_names,
                action="update", data={"legal_name": "Synthetic worker"}, actor="Administrator")
            assert response[0] == 200, response
            enqueue.assert_called_once()
        worker = enqueue.call_args.args[0]
        job = enqueue.call_args.kwargs.copy()
        assert job.pop("queue") == "short" and job.pop("timeout") == 1000
        assert job["actor"] == config
        with ThreadPoolExecutor(1) as executor:
            failed = executor.submit(
                execute_job, site, worker, None, "WPS synthetic bulk worker", job, config,
            ).result()
        assert failed == queued_names[1:], failed
        frappe.db.rollback()
        assert frappe.db.get_value(EMPLOYER, employer_a, "legal_name") == "Synthetic worker"
        assert frappe.db.get_value(EMPLOYER, employer_b, "legal_name") == "Synthetic Employer"
        frappe.set_user(maker)
        projected = frappe.get_list(EMPLOYER, filters={"name": ["in", [employer_a, employer_b]]},
            fields=["name", "registration_id"])
        assert projected == [{"name": employer_a}], projected
        assert not frappe.has_permission(EMPLOYER, "print", doc=employer_a)
        assert not frappe.has_permission(EMPLOYER, "share", doc=employer_a)
        assert not frappe.has_permission(EMPLOYER, "import", doc=employer_a)
        assert not frappe.has_permission("Bulk Update", "write")
        frappe.set_user("Administrator")
        assert frappe.get_doc(EMPLOYER, employer_a).has_permission("read")
    finally:
        suite.cleanup()
    print("Phase 2 REST, Desk, Report Builder, Link, Company grants, field permissions, export and bulk routes passed.")



def run_migration_preservation():
    """Migrate twice with an operator draft and explicit Company grant in place."""
    import subprocess

    protect_site()
    site = frappe.local.site
    bench_path = Path(frappe.local.sites_path).resolve().parent
    suite = SyntheticRecords()
    try:
        suite.country = suite.native("Country", "country", country_name=suite.prefix, code="qx").name
        suite.country_code = "QX"
        suite.currency = suite.native(
            "Currency", "currency", currency_name=suite.prefix, enabled=1,
        ).name
        company = suite.native(
            "Company", "company", company_name=suite.prefix, country=suite.country,
            default_currency=suite.currency,
        ).name
        draft = suite.master(COUNTRY, disabled=1)
        user, _ = suite.user("migration", [CONFIGURATION_MANAGER], company)
        grant_fields = ["name", "allow", "for_value", "applicable_for", "hide_descendants"]
        original_grant = frappe.db.get_value("User Permission", {"user": user}, grant_fields)
        frappe.db.commit()

        for _ in range(2):
            subprocess.run(["bench", "--site", site, "migrate"], cwd=bench_path, check=True,
                stdout=subprocess.DEVNULL, timeout=180)
            frappe.db.rollback()
            assert frappe.db.get_value(COUNTRY, draft.name, ["disabled", "scope_key"]) == (
                1, draft.scope_key,
            )
            assert frappe.db.get_value("User Permission", {"user": user}, grant_fields) == original_grant
            for flag in ("production_formats_enabled", "production_environment"):
                assert int(frappe.db.get_single_value(SETTINGS, flag, cache=False)) == 0
        print("Two migrations preserved the synthetic disabled draft, Company grant and closed production defaults.")
    finally:
        suite.cleanup()
