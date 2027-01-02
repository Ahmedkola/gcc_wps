"""Phase 3 executable adapters are explicitly registered synthetic fixtures."""
import json
from decimal import Decimal

import frappe

FIXTURE_KEY = "phase3-synthetic-json-v1"
FIXTURE_PREFIX = "WPS-PHASE3-"
FIXTURE_SITES = {
    "gcc-wps-v15-test.localhost", "pdc-v16-test.localhost",
    "gcc-wps-phase3-v15-fresh.localhost", "gcc-wps-phase3-v16-fresh.localhost",
}
SCALE = Decimal("0.001")


def fixture_allowed(company, roster, employer, provider, country, export_format):
    if frappe.local.site not in FIXTURE_SITES or frappe.conf.get("wps_phase3_synthetic_fixture") != 1:
        return False
    settings = frappe.db.get_singles_dict("WPS Settings", for_update=True)
    return (
        int(settings.get("allow_synthetic_formats") or 0) == 1
        and not int(settings.get("production_formats_enabled") or 0)
        and not int(settings.get("production_environment") or 0)
        and not export_format.production_approved
        and company.startswith(FIXTURE_PREFIX)
        and roster and all(employee.startswith(FIXTURE_PREFIX) for employee in roster)
        and all(doc.synthetic_only and not doc.disabled for doc in (employer, provider, country, export_format))
        and export_format.adapter_key in REGISTRY
    )


def fixture_json(batch, lines):
    amounts = [line["payable"] for line in lines]
    total = sum(map(Decimal, amounts), Decimal(0))
    return json.dumps({
        "fixture": FIXTURE_KEY,
        "revision": batch.name,
        "amounts": amounts,
        "count": len(amounts),
        "total": format(total, ".3f"),
    }, sort_keys=True, separators=(",", ":")).encode() + b"\n"


REGISTRY = {FIXTURE_KEY: fixture_json}
