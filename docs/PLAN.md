# GCC Wage Protection System development plan

Each phase ends with implementation notes, test evidence, acceptance status and an update to [PROGRESS.md](PROGRESS.md). Stop for user approval before the next phase. Country production activation additionally requires the [format verification gate](../specs/README.md).

| Phase | Scope and implementation | Tests and acceptance |
| --- | --- | --- |
| 0 | Inspect bench and upstream controllers. Register jurisdiction and provider evidence. Define requirements, architecture and release gates. | Verify source locations, version pins and the requested site lookup. Review all six specification gaps and this plan. No runtime app tests in this phase. |
| 1 | Scaffold the public-source app, dependency declarations, GCC WPS module, Desk workspace, roles and base permissions. | Install, migrate twice and load the workspace independently on the approved v15 and v16 test sites. Verify role visibility. |
| 2 | Add seven master DocTypes, effective-date and link validation, safe seed data and native permissions. | Verify leading zeros, cross-company link rejection, permission isolation and non-overlapping rule versions. New installations have zero enabled production formats. |
| 3 | Add submitted-slip extraction, Payroll Entry action, normalized batches, validation, snapshotting and adapter registration. | Verify mixed statuses, concurrent creation, retries, cancellation, mapping exceptions, withheld pay, precision and private files with synthetic data. |
| 4 | Implement UAE provider variants for EDR, EVP, SCR and SIF. | Verify byte fixtures for accepted variants, EVP conditions, record count, totals, filename rules and target-provider sandbox or controlled acceptance. |
| 5 | Implement Oman SIF using the current authority baseline and selected bank. | Verify three-decimal reconciliation, roster inclusion, zero-pay reasons, payer rules, sequence collisions, and bank acceptance. |
| 6 | Implement Qatar SIF using the selected provider’s accepted QCB version. | Verify header, identity rules, account formats, allowances, deduction reasons, totals and bank acceptance. |
| 7 | Implement Saudi bank payroll export, evidence capture and Mudad status workflow. | Verify outgoing bank fixture, exact preservation of incoming bank artifact, duplicate feedback rejection and compliance/payment state independence. |
| 8 | Implement the LMRA EMS or approved provider workflow for Bahrain. | Verify current template, numeric cell precision, identifiers, line limits, allowed splits and evidence through test or controlled acceptance. |
| 9 | Implement Kuwait provider payroll export and KWPS status tracking. | Verify PAM binding, accepted file fixture, provider rejection/retry behavior and acceptance. |
| 10 | Link existing payroll accrual, bank vouchers and Bank Transactions. Support partial allocations and reversals. | Verify aggregate and employee-wise payroll, manual/pre-existing vouchers, no duplicate or excess allocations under concurrency, and native GL/reconciliation outcomes. |
| 11 | Add permitted payroll batch, exception, payment, compliance and reconciliation reports to the workspace. | Verify filters, totals, masking, file permissions and no cross-company rows in list, report or export paths. |
| 12 | Finish security, release documentation, synthetic fixtures and public release packaging. | Independently record both tested stacks and run suites. Verify install, upgrade, role boundaries, format allowlist, synthetic fixtures and public-repository content. Publish only to the approved destination. |

## Compatibility evidence

Run separate matching-major Frappe, ERPNext and HRMS stacks. Record exact versions and commits, Python/database versions, migration output and suite results per phase. Use the approved v16 site for site-specific acceptance and a separate v15 test environment. Exercise clean upstream payroll on both majors and, if applicable, run an additional interoperability suite on the approved target with its existing customizations. A successful v16 run does not establish v15 support.
