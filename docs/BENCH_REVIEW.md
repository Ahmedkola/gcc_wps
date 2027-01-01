# Bench and upstream source review

## Local runtime inventory

Inspected on 2027-01-01. The development bench used Python 3.14.

| Core app | Bench version | Branch and revision |
| --- | --- | --- |
| Frappe | 16.68.0 | version-16, `1e59ebb8` |
| ERPNext | 16.64.0 | version-16, `d22758970c` |
| HRMS | 16.60.0 | version-16, `1b2d7e0` |

The requested test site was identified during Phase 0. Its dedicated MariaDB instance was restored before Phase 1, and the foundation was validated with HRMS and frappe_pdc installed. The broader development bench included custom Payroll Entry events and an override from a salary advance app. These integrations motivate testing through normal document entry points. [Current verification](PROGRESS.md)

## Installed v16 source anchors

- [Payroll Entry controller](https://github.com/frappe/hrms/blob/1b2d7e0/hrms/payroll/doctype/payroll_entry/payroll_entry.py) — `on_submit` creates slips. `submit_salary_slips_for_employees` can set the submitted flag after partial success. `make_accrual_jv_entry` links the normal accrual. Cancellation also reaches linked slips, vouchers and ledger entries. `make_bank_entry` groups submitted slips, handles withholding and filters components before building a draft Journal Entry via `make_journal_entry`. `has_bank_entries` checks linked bank/cash entries without a submitted-status filter, so its result is a UI hint only.
- [Salary Slip](https://github.com/frappe/hrms/blob/1b2d7e0/hrms/payroll/doctype/salary_slip/salary_slip.py) and [Salary Detail](https://github.com/frappe/hrms/blob/1b2d7e0/hrms/payroll/doctype/salary_detail/salary_detail.json) — net, rounded and base totals are distinct. HRMS considers leave without pay, absences, deductions, flags and optional lending. Salary Detail fields store posted amounts and inclusion flags. Capture source totals as submitted and check run-level bank totals independently.
- [Salary Component](https://github.com/frappe/hrms/blob/1b2d7e0/hrms/payroll/doctype/salary_component/salary_component.py) — master rules can update Salary Structure values and have per-company accounting configuration. The v16 schema lists Earning, Deduction and Employer Contribution. Use a controlled mapping of actual slip details.
- [Employee](https://github.com/frappe/erpnext/blob/d22758970c/erpnext/setup/doctype/employee/employee.py) and [HRMS overrides](https://github.com/frappe/hrms/blob/1b2d7e0/hrms/hooks.py) — Employee supplies employment attributes and account metadata. HRMS overrides the Employee controller and adds Company events. Country-specific employee identifiers require explicit semantics beyond the generic employee number or passport fields.
- [Company](https://github.com/frappe/erpnext/blob/d22758970c/erpnext/setup/doctype/company/company.py) and [Bank Account](https://github.com/frappe/erpnext/blob/d22758970c/erpnext/accounts/doctype/bank_account/bank_account.json) — Company validates GL defaults and default currency. Bank Account stores institution, account/IBAN and separate linked GL account.
- [Journal Entry](https://github.com/frappe/erpnext/blob/d22758970c/erpnext/accounts/doctype/journal_entry/journal_entry.py) and [Bank Transaction](https://github.com/frappe/erpnext/blob/d22758970c/erpnext/accounts/doctype/bank_transaction/bank_transaction.py) — Journal Entry validates balancing, currencies, company and accounts, posts GL on submit and handles cancellation. Bank Transaction allocates standard vouchers and enforces duplicate voucher checks within a transaction and remaining bank allocation. WPS still needs source-level settlement uniqueness and evidence matching.

## v15 source comparison

Phase 0 reviewed upstream version-15 branch snapshots pinned by `git ls-remote`. Phase 1 used a separate v15 bench. [Current verification](PROGRESS.md)

- Frappe `ca31a75b8167ebee39522e189c6e44015534a615` has list permission hooks. Verify document and attachment permissions in the runtime suite and use common hooks in the shared app. [Database query permissions](https://github.com/frappe/frappe/blob/ca31a75b8167ebee39522e189c6e44015534a615/frappe/model/db_query.py#L880)
- ERPNext `208e9fd2b8e773413d5ff00c86dc39283496d8f7` has native Journal Entry submit/cancel, Employee account and IBAN fields and Company default currency and bank fields. [Journal Entry](https://github.com/frappe/erpnext/blob/208e9fd2b8e773413d5ff00c86dc39283496d8f7/erpnext/accounts/doctype/journal_entry/journal_entry.py#L211) · [Employee schema](https://github.com/frappe/erpnext/blob/208e9fd2b8e773413d5ff00c86dc39283496d8f7/erpnext/setup/doctype/employee/employee.json) · [Company schema](https://github.com/frappe/erpnext/blob/208e9fd2b8e773413d5ff00c86dc39283496d8f7/erpnext/setup/doctype/company/company.json)
- HRMS `cfb4a2a526bec9c09a9c7bba243f70329d219cd0` has bank and accrual paths, withholding support and Salary Slip net and rounded amounts. Its inspected Salary Component schema lacks the Employer Contribution option present in the local v16 checkout. Confirm relevant metadata and accounting behavior independently in each test stack and avoid binding to internal helper signatures. [Payroll Entry](https://github.com/frappe/hrms/blob/cfb4a2a526bec9c09a9c7bba243f70329d219cd0/hrms/payroll/doctype/payroll_entry/payroll_entry.py) · [Salary Slip](https://github.com/frappe/hrms/blob/cfb4a2a526bec9c09a9c7bba243f70329d219cd0/hrms/payroll/doctype/salary_slip/salary_slip.py) · [Salary Component schema](https://github.com/frappe/hrms/blob/cfb4a2a526bec9c09a9c7bba243f70329d219cd0/hrms/payroll/doctype/salary_component/salary_component.json)
