# GCC WPS architecture

## Existing payroll and accounting

See [bench and upstream source evidence](BENCH_REVIEW.md) for paths, version pins and compatibility gaps.

| Standard record | Behavior and WPS integration |
| --- | --- |
| Payroll Entry | Submitting Payroll Entry starts Salary Slip creation, with asynchronous paths for larger runs. Subsequent slip submission handles individual failures and creates the standard accrual from successful slips. Check submitted source slips, expected roster, linkage, dates and accrual independently. Expose an explicit Prepare WPS Batch action after processing. |
| Salary Slip | HRMS calculates components, pay days, gross pay, deductions, net pay, optional rounded pay and base currency amounts. Read submitted values and detail rows. Carry source period, frequency, currency and eligibility, including withheld pay. Preserve working days, payment days, unpaid leave and absences as distinct facts. |
| Salary Component and Salary Detail | The master holds formulas, flags, component type and per-company accounts. Read posted detail amounts and the detail inclusion context. Map the component and earning/deduction direction to explicit WPS categories. Employer contributions, statistical components, accounting-only amounts and loan recovery require explicit classification. |
| Employee | Use the Employee link, company, name, employment dates and standard account/IBAN fields where the provider approves their semantics. HRMS overrides Employee with its EmployeeMaster subclass. Keep statutory and provider identity fields in an effective-dated WPS profile. Resolve historical roster and accounts as of the format’s specified date. |
| Company and Bank Account | Company supplies country and base currency. Company.default_bank_account is a GL Account link. Bank Account supplies actual institution/account metadata. Employer establishment and payer identity are distinct from Company and need explicit scoping. |
| Journal Entry and Bank Transaction | Payroll Entry's standard accrual posts via Journal Entry. Its standard bank routine produces a draft Bank/Cash Entry for the applicable run group and uses component/accounting filters. ERPNext owns GL validation, posting, cancellation and bank transaction allocation. Match the correct payroll payable and bank rows rather than assuming the run's bank voucher total equals the sum of file amounts. |

## Proposed DocTypes

| DocType | Scope and fields |
| --- | --- |
| WPS Settings | System defaults, activation and retention controls without company banking data. |
| WPS Country Configuration | Country, currency, timezone and effective-dated rule set with provenance, roster and date basis. |
| WPS Provider | Country, bank link where applicable, provider type, channel and status. |
| WPS Export Format | Country/provider/channel, immutable version, adapter key, date range, allowed currency, representation, documented approval and evidence reference. |
| WPS Employer Profile | Company, country, registration, payer identity, approved provider/channel options and linked Bank Account(s), effective dates. Verify company, account and currency relationships. |
| WPS Employee Profile | Company, employer, Employee, ID type/value, approved routing or beneficiary account reference and effective dates. Use an explicit provider account override where needed. |
| WPS Salary Component Mapping | Company, format, Salary Component, direction, category, inclusion policy and effective dates. Explicitly handle unmapped nonzero components. |
| WPS Batch | Company, employer/payer, provider/channel, currency, processing period, source Payroll Entry/scope, format version, revision, totals and private artifact link. Validate and submit a locked snapshot. |
| WPS Batch Line | Child record with Employee, Salary Slip when payable, source period and normalized amounts. Record covered roster entries and justification. Store resolved recipient details under restricted access. Allow representation of permitted splits with an explicit source entitlement. |
| WPS Provider Event | Batch, event origin, provider reference/status, timestamp, affected lines, private evidence, import identity and reviewer. Stores Mudad or authority status where needed. |
| WPS Settlement | Company, provider evidence and settlement date, amount/currency, submitted Journal Entry and Bank Transaction links as applicable. Child allocations reference batch lines and the underlying source entitlement, with per-allocation amounts and reversals. |
| WPS Audit Event | Append-only through app services with actor, event type, timestamp, scoped record, result and masked references. Avoid salary rows, account IDs and attachment contents in operational logs. |

## Preparation and rendering

1. Authorize the actor and company before loading Payroll Entry, Employee or Salary Slip details. Build the expected roster from the approved employer/period rule. Record missing, draft, cancelled or withheld slips as scoped exceptions. Generate positive payment instructions only from eligible submitted slips. Represent mandated zero-pay coverage with explicit roster-only rows and a justified reason where the format requires it.
2. Normalize into one batch scope per company, legal employer, payer/payment account, provider/channel, currency, period and format revision. Keep component totals, explicit payable amount, pay/absence facts, references and identity as typed inputs. Preserve source values for comparison. Use Decimal from canonical decimal strings and the approved currency unit, file scale and rounding rule. Respect ERP precision separately. Never derive a regulatory field by silently truncating or substituting another field.
3. Apply country semantics, then provider-specific field, count, byte and filename rules. Reject undefined mappings, conflicting rules, unsupported currency or unexplained differences. Snapshot effective-dated rules and input identifiers on approval. Recheck source, specification activation and permissions immediately before generation. Reserve a stable request identity and filename sequence atomically for safe retries. Concurrent requests must converge on the same successful artifact or an explicit new revision.
4. Persist private Frappe File attachments. Record artifact integrity digest, normalized row count, totals and generation identity. Classify manual delivery and provider receipts separately. Amend or supersede by creating traceable revisions. If the source changes or cancels after external submission, surface a review task and preserve the submitted artifact and evidence.

## Settlement and reconciliation

Confirm provider execution with scoped evidence. A file upload or regulator compliance receipt cannot confirm employee settlement. Track line-level success, partial success, rejection, return and reversal independently of ERP posting. Link the existing HRMS accrual and match existing posted bank vouchers before permitting a new posting.

For an exact full-run match, evaluate the native Payroll Entry bank voucher path. For partial amounts, use a normal permission-controlled ERPNext Journal Entry bank voucher with reviewed payable rows, employee party, dimensions and FX as applicable. Validate and submit through ERPNext. Route group-level receipts without line evidence to review. Reconcile the voucher through native Bank Transaction allocation.

Use unique scoped provider transaction references and atomic reservation/locking by source entitlement and matched voucher row. Count prior allocations across batch revisions and manual/external vouchers. Hold a payment if its amount would exceed the remaining source entitlement or bank voucher availability. Distinguish split payments from retries and retain compensating reversal history. Existing unlinked vouchers and unmatched evidence require finance review before opening another payment. Validate the interaction with standard direct payroll bank posting on both supported versions before enabling assisted posting.

## Access and public distribution

Proposed roles are WPS Configuration Manager, WPS Payroll Maker, WPS Payroll Approver, WPS Finance and WPS Auditor. Company User Permissions plus app checks protect linked records, list views, reports, background jobs, API actions and files. Sensitive artifacts attach to restricted parents. Verify direct file access, sharing, report printing and scheduled jobs on both versions. Mask logs and lists, require appropriate approver roles for bank evidence and retain artifacts according to the agreed policy. Keep authentic bank files and private templates outside the public repository. [Frappe hooks and document permissions](https://docs.frappe.io/framework/user/en/python-api/hooks)
