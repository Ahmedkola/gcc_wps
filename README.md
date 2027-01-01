# GCC Wage Protection System

A standalone Frappe app for GCC payroll exports and wage payment tracking. The foundation provides a role-restricted Desk workspace. Payroll export, provider adapters and settlement are planned in later phases.

Use matching major releases of Frappe, ERPNext and Frappe HR. From a Bench where all three apps and this source checkout are available, install on an approved test site.

```sh
bench --site your-test-site install-app gcc_wps
bench --site your-test-site migrate
```

Assign a WPS role to a Desk user to show the workspace. Assign access to Payroll Entry, Salary Slip and Journal Entry through the standard roles and Company permissions. WPS roles alone do not grant access to those records.

See the [development plan](docs/PLAN.md), [verification status](docs/PROGRESS.md) and [specification register](specs/README.md). The source uses GPL-3.0-only. [Licence](license.txt)
