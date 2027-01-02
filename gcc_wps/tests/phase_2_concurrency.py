import os
import threading
from concurrent.futures import ThreadPoolExecutor
from time import monotonic
from unittest.mock import patch

import frappe

from gcc_wps.masters.constants import EMPLOYEE, EMPLOYER, FORMAT, MAPPING, PROVIDER
from gcc_wps.masters.documents import WPSMaster
from gcc_wps.masters.locking import acquire, lock_key, locks_for
from gcc_wps.tests.phase_2 import SyntheticRecords, protect_site


def run():
    """Run MariaDB schedules using two independent Frappe connections per race."""
    protect_site()
    suite = SyntheticRecords()
    site = frappe.local.site
    sites_path = os.path.abspath(frappe.local.sites_path)
    try:
        suite.create_graph()
        frappe.db.commit()

        def spawn(executor, action, ready=None, events=None):
            def execute():
                frappe.init(site, sites_path=sites_path, force=True)
                frappe.connect()
                frappe.set_user("Administrator")
                frappe.db.sql("SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                connection = frappe.db.sql("SELECT CONNECTION_ID()")[0][0]
                if ready is not None:
                    ready.append(connection)
                    events.set()
                try:
                    return action()
                finally:
                    frappe.db.rollback()
                    frappe.destroy()

            return executor.submit(execute)

        def wait_for_lock(connection, waiter):
            deadline = monotonic() + 4
            while monotonic() < deadline:
                state = frappe.db.sql(
                    "SELECT STATE FROM information_schema.PROCESSLIST WHERE ID = %s", connection,
                )
                if state and state[0][0] and "user lock" in state[0][0].lower():
                    return
                if waiter.done():
                    raise AssertionError(f"Contender completed before acquiring the shared lock: {waiter.result()}")
                threading.Event().wait(0.02)
            raise AssertionError("Contender did not wait on a MariaDB user lock")

        def write(spec, commit=True):
            try:
                if isinstance(spec, tuple):
                    doctype, name, fields = spec
                    doc = frappe.get_doc(doctype, name)
                    doc.update(fields)
                    doc.save()
                else:
                    doc = suite.master(**spec)
                if commit:
                    frappe.db.commit()
                else:
                    frappe.db.rollback()
                return "commit" if commit else "rollback"
            except frappe.ValidationError as exc:
                frappe.db.rollback()
                return type(exc).__name__

        def race(label, first, second, expected, *, commit=True, third=None):
            winner_holds_locks = threading.Event()
            release_winner = threading.Event()
            connected = threading.Event()
            connections = []
            order = []
            validate = WPSMaster.validate

            def pause(doc):
                if threading.current_thread().name.startswith("wps-winner"):
                    order.append("first locks acquired")
                    winner_holds_locks.set()
                    assert release_winner.wait(10)
                    order.append("first current read/write")
                else:
                    order.append("contender current read/write")
                return validate(doc)

            with (
                ThreadPoolExecutor(1, thread_name_prefix="wps-winner") as first_executor,
                ThreadPoolExecutor(2, thread_name_prefix="wps-contender") as second_executor,
                patch.object(WPSMaster, "validate", pause),
            ):
                first_future = spawn(first_executor, lambda: write(first, commit))
                try:
                    assert winner_holds_locks.wait(10), first_future.result()
                    second_future = spawn(second_executor, lambda: write(second), connections, connected)
                    assert connected.wait(10)
                    wait_for_lock(connections[0], second_future)
                    order.append("second blocked")
                    if third:
                        third_ready = threading.Event()
                        third_id = []
                        third_future = spawn(second_executor, lambda: write(third), third_id, third_ready)
                        assert third_ready.wait(10)
                        wait_for_lock(third_id[0], third_future)
                        order.append("third blocked")
                finally:
                    release_winner.set()
                first_result, second_result = first_future.result(), second_future.result()
                if second_result == "TimestampMismatchError":
                    order.append("second received safe snapshot conflict and retried")
                    second_result = spawn(second_executor, lambda: write(second)).result()
                actual = (first_result, second_result)
                assert actual == expected, (label, actual, order)
                if third:
                    third_result = third_future.result()
                    if third_result == "TimestampMismatchError":
                        order.append("third received safe snapshot conflict and retried")
                        third_result = spawn(second_executor, lambda: write(third)).result()
                    assert third_result == "commit", (label, order)
            print(f"{label}: {'; '.join(order)}; outcomes={actual}" + ("; third committed" if third else ""))

        def provider(code, start="2027-02-01", end="2027-04-30", **fields):
            return dict(doctype=PROVIDER, provider_code=suite.prefix, channel_code=code,
                valid_from=start, valid_to=end, **fields)

        conflict = "ValidationError"
        race("Empty scope overlap", provider("EMPTY"), provider("EMPTY", "2027-03-01"), ("commit", conflict))
        race("Empty scope adjacent", provider("ADJ", end="2027-03-31"),
            provider("ADJ", "2027-04-01"), ("commit", "commit"))
        race("Rollback release", provider("ROLL"), provider("ROLL", "2027-03-01"), ("rollback", "commit"), commit=False)

        frappe.db.rollback()
        for code, expected in (("EMPTY", 1), ("ADJ", 2), ("ROLL", 1)):
            assert frappe.db.count(PROVIDER, {
                "provider_code": suite.prefix, "channel_code": code, "disabled": 0,
            }) == expected
        frappe.db.rollback()

        snapshot_ready = threading.Event()
        prior_commit = threading.Event()

        def stale_reader():
            previous = frappe.db.count(PROVIDER, {"provider_code": suite.prefix, "channel_code": "SNAP"})
            assert previous == 0
            snapshot_ready.set()
            assert prior_commit.wait(10)
            assert frappe.db.count(PROVIDER, {"provider_code": suite.prefix, "channel_code": "SNAP"}) == 0
            return write(provider("SNAP", "2027-03-01"))

        with ThreadPoolExecutor(2) as executor:
            stale = spawn(executor, stale_reader)
            try:
                assert snapshot_ready.wait(10)
                assert spawn(executor, lambda: write(provider("SNAP"))).result() == "commit"
            finally:
                prior_commit.set()
            stale_result = stale.result()
            assert stale_result in (conflict, "TimestampMismatchError"), stale_result
            assert spawn(executor, lambda: write(provider("SNAP", "2027-03-01"))).result() == conflict
        print(f"Stale snapshot: ordinary reads saw zero rows before and after commit; result={stale_result}; fresh retry rejected overlap")

        def committed_provider(code, **fields):
            spec = provider(code, **fields)
            doc = suite.master(**spec)
            frappe.db.commit()
            return doc

        move = committed_provider("MOVE-A")
        race("Move wins destination and frees source",
            (PROVIDER, move.name, {"channel_code": "MOVE-B"}), provider("MOVE-B", "2027-03-01"),
            ("commit", conflict), third=provider("MOVE-A", "2027-03-01"))
        race("Create wins reversed destination", provider("MOVE-C", "2027-03-01"),
            (PROVIDER, move.name, {"channel_code": "MOVE-C"}), ("commit", conflict))

        draft = committed_provider("DRAFT", disabled=1)
        race("Reactivation and overlapping create",
            (PROVIDER, draft.name, {"disabled": 0}), provider("DRAFT", "2027-03-01"), ("commit", conflict))
        draft = committed_provider("DRAFT-ADJ", disabled=1, end="2027-03-31")
        race("Reactivation and adjacent create",
            (PROVIDER, draft.name, {"disabled": 0}), provider("DRAFT-ADJ", "2027-04-01"), ("commit", "commit"))
        draft = committed_provider("DRAFT-DUP", disabled=1)
        assert write(provider("DRAFT-DUP", disabled=1)) == conflict

        employee_a = suite.native(
            "Employee", "race-employee", first_name="Synthetic Race", employee_name="Synthetic Race",
            status="Active", company=suite.company_a, date_of_joining="2027-01-01",
        ).name
        component = suite.native(
            "Salary Component", "race-component", salary_component=suite.prefix + " race", type="Earning",
        ).name
        frappe.db.commit()
        first = dict(doctype=EMPLOYEE, employee=employee_a, valid_from="2027-03-01", valid_to="2027-04-30")
        second = dict(doctype=EMPLOYEE, employee=suite.employee_b, company=suite.company_b,
            employer_profile=suite.employer_b.name, valid_from="2027-04-01", valid_to="2027-06-30")
        # Use an identity other than the active baseline profile's identity.
        first["identity_value"] = second["identity_value"] = "000000-SYN-CONCURRENT"
        race("Secondary employee identity", first, second, ("commit", conflict))
        assert write({**second, "valid_from": "2027-05-01"}) == "commit"
        race("Secondary company-wide mapping",
            dict(doctype=MAPPING, salary_component=component, employer_profile=None, valid_from="2027-03-01"),
            dict(doctype=MAPPING, salary_component=component, valid_from="2027-04-01"), ("commit", conflict))

        a = dict(doctype=EMPLOYER, employer_code="PAYER RACE", payer_code="000-SYN-PAYER-A")
        b = dict(doctype=EMPLOYER, employer_code="PAYER RACE", payer_code="000-SYN-PAYER-B")
        first_keys = locks_for(frappe.get_doc(suite.master_data(**a)))
        second_keys = locks_for(frappe.get_doc(suite.master_data(**b)))
        assert len(first_keys - second_keys) == len(second_keys - first_keys) == 1
        assert all(a["payer_code"] not in key and b["payer_code"] not in key for key in first_keys | second_keys)
        race("Different payer conflict keys", a, b, ("commit", "commit"))

        employer = suite.master(EMPLOYER, employer_code="PARENT", valid_from="2027-03-01")
        replacement = suite.master(FORMAT, version="RACE")
        frappe.db.commit()
        race("Employer shorten and employee enable",
            (EMPLOYER, employer.name, {"valid_to": "2027-05-01"}),
            dict(doctype=EMPLOYEE, employer_profile=employer.name, employee=employee_a,
                valid_from="2027-06-01", identity_value="000-SYN-PARENT"), ("commit", conflict))
        race("Mapping enable prevents format retirement",
            dict(doctype=MAPPING, export_format=replacement.name, salary_component=component, valid_from="2027-06-01"),
            (FORMAT, replacement.name, {"disabled": 1}), ("commit", conflict))

        timeout_ready = threading.Event()
        timeout_release = threading.Event()
        earlier, contested = sorted((lock_key("timeout", suite.prefix, "a"), lock_key("timeout", suite.prefix, "b")))

        def hold_contested():
            acquire([contested])
            timeout_ready.set()
            assert timeout_release.wait(12)
            frappe.db.commit()

        def partially_acquire():
            try:
                acquire([earlier, contested])
            except frappe.TimestampMismatchError:
                assert frappe.db.sql("SELECT IS_USED_LOCK(%s) = CONNECTION_ID()", earlier)[0][0] == 1
                frappe.db.rollback()
                assert frappe.db.sql("SELECT IS_FREE_LOCK(%s)", earlier)[0][0] == 1
                return
            raise AssertionError("Contender acquired a lock held beyond the timeout")

        with ThreadPoolExecutor(2) as executor:
            holding = spawn(executor, hold_contested)
            try:
                assert timeout_ready.wait(10)
                spawn(executor, partially_acquire).result()
            finally:
                timeout_release.set()
            holding.result()
        assert frappe.db.sql("SELECT IS_FREE_LOCK(%s)", contested)[0][0] == 1
        print("Partial acquisition timeout: contender acquired first lock, timed out on second, rolled back, and both locks became free")
    finally:
        suite.cleanup()
