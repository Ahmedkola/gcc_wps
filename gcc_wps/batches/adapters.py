"""Executable adapters are restricted to explicitly opted-in synthetic payroll."""
import json
from decimal import Decimal

import frappe

from gcc_wps.batches import adcb

FIXTURE_KEY = "phase3-synthetic-json-v1"
FIXTURE_PREFIX = "WPS-PHASE3-"
FIXTURE_SITES = {
    "gcc-wps-v15-test.localhost", "pdc-v16-test.localhost",
    "gcc-wps-phase3-v15-fresh.localhost", "gcc-wps-phase3-v16-fresh.localhost",
}
SCALE = Decimal("0.001")
ADCB_FIXTURE_PREFIX = "WPS-PHASE4-"


def fixture_basis(entry, roster, headers, employer, provider, country, export_format):
    adapter = export_format.adapter_key
    if adapter not in REGISTRY or frappe.local.site not in FIXTURE_SITES:
        return None
    if adapter in adcb.ADCB_FORMATS:
        prefix, flag = ADCB_FIXTURE_PREFIX, "wps_phase4_adcb_fixture"
    else:
        prefix, flag = FIXTURE_PREFIX, "wps_phase3_synthetic_fixture"
    if frappe.conf.get(flag) != 1:
        return None
    if (not entry.company.startswith(prefix) or not entry.name.startswith(prefix)
            or not roster or not all(name.startswith(prefix) for name in roster)
            or not all(header.name.startswith(prefix) for header in headers)):
        return None
    settings = frappe.db.get_singles_dict("WPS Settings", for_update=True)
    if (
        int(settings.get("allow_synthetic_formats") or 0) == 1
        and not int(settings.get("production_formats_enabled") or 0)
        and not int(settings.get("production_environment") or 0)
        and not export_format.production_approved
        and all(doc.synthetic_only and not doc.disabled for doc in (employer, provider, country, export_format))
    ):
        return adapter
    return None


def fixture_json(batch, snapshot, *, created=None):
    lines = snapshot["lines"]
    amounts = [line["payable"] for line in lines]
    total = sum(map(Decimal, amounts), Decimal(0))
    content = json.dumps({
        "fixture": FIXTURE_KEY,
        "revision": batch.name,
        "amounts": amounts,
        "count": len(amounts),
        "total": format(total, ".3f"),
    }, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    return f"wps-synthetic-{batch.name}.json", content, len(amounts), format(total, ".3f")


REGISTRY = {FIXTURE_KEY: fixture_json, adcb.ADCB_SIF: adcb.render, adcb.ADCB_EVP: adcb.render}
