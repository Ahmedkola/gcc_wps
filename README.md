# GCC Wage Protection System

A standalone Frappe app for GCC payroll exports and wage payment tracking. The app includes a role-restricted Desk workspace, company-scoped configuration, and WPS batch preparation from submitted payroll. Artifact generation is available for synthetic testing. Production exports remain disabled pending provider verification and approval of the payable-amount policy.

Use matching major releases of Frappe, ERPNext and Frappe HR. From a Bench where all three apps and this source checkout are available, install on an approved test site.

```sh
bench --site your-test-site install-app gcc_wps
bench --site your-test-site migrate
```

Assign a WPS role to a Desk user to show the workspace and grant access to the relevant companies. Give each user the standard roles and Company permissions they need for Payroll Entry, Salary Slip and Journal Entry. A WPS Payroll Maker can use **Prepare WPS Batch** on a submitted Payroll Entry once the applicable WPS configuration is in place.

The [ADCB PROCASH setup guide](docs/ADCB_PROCASH.md) covers synthetic UAE SIF generation with or without an EVP breakdown.

See the [development plan](docs/PLAN.md), [verification status](docs/PROGRESS.md) and [specification register](specs/README.md). The source uses GPL-3.0-only. [Licence](license.txt)
