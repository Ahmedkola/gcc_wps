# Requirements matrix

The following are planned acceptance requirements. The technical specification register records which sources can support development and what is still needed to approve each production variant. [Specification register](../specs/README.md)

| ID | Requirement | Phase | Acceptance evidence |
| --- | --- | --- | --- |
| WPS-01 | Public-source standalone app with Frappe, ERPNext and HRMS, independently verified on v15 and v16. | 1–12 | Installation, repeat migration and test records for pinned stacks. Public release contains source, documentation and synthetic fixtures. |
| WPS-02 | Multi-company, multi-employer and multi-provider configuration with versioned country, format and component mapping rules. | 2 | Two companies and providers operate independently. Overlapping effective dates and mismatched links fail. |
| WPS-03 | Read submitted HRMS results and preserve input lineage. A Payroll Entry may have draft or failed slips even with its submission flag set. | 3 | Mixed-status payroll produces a coverage exception. Draft/cancelled slips cannot fund payment instructions. |
| WPS-04 | Capture roster exceptions, including mandatory zero-pay rows where a format requires them. | 3, 5, 8 | Explicit roster-only row with approved reason and zero funds. Missing slip is visible and distinguishable from a calculated zero. |
| WPS-05 | Preserve IDs and routing values as strings, use Decimal and apply format-specific units, scale and rounding. | 3–10 | Leading zero and long ID cases round-trip. Record count and serialized totals match. Unrepresentable values or unexplained differences block export. |
| WPS-06 | UAE bank-specific EDR, EVP and SCR output. | 4 | Verified provider bytes including ordering, filename, account lengths, variable-pay behavior and control totals. |
| WPS-07 | Oman unified SIF CSV. | 5 | Approved OMR precision, BIC, payer, filename sequence, payment type, roster coverage and bank acceptance. |
| WPS-08 | Qatar versioned SIF CSV. | 6 | Accepted QCB/provider version, payer and beneficiary identifiers, amounts, allowance and deduction codes, and bank acceptance. |
| WPS-09 | Saudi approved bank payroll input and Mudad compliance tracking. | 7 | Bank input accepted. Bank-returned authenticated file retained byte-for-byte. Bank execution and Mudad outcomes tracked separately. |
| WPS-10 | Bahrain approved salary template and LMRA/provider workflow. | 8 | Selected EMS or provider template accepted. Maker, checker, settlement and any justification evidence represented. |
| WPS-11 | Kuwait provider-approved KWPS payroll. | 9 | Provider confirms its KWPS-enabled channel, establishment binding, syntax and result evidence. |
| WPS-12 | Private artifacts, company permissions, role separation and audit history. | 1–12 | Unauthorized direct file access, reports, REST, background requests and cross-company links denied. Authorized actions attributable. |
| WPS-13 | Format activation requires source provenance, byte-level rules, known-good fixture and authorized provider validation. | 3–9 | Missing, expired, disabled or mismatched format selection blocks production generation server-side. |
| WPS-14 | Distinguish export, delivery, acceptance, execution, accounting and reconciliation. | 3, 7–11 | Export and portal receipt leave payment unconfirmed. WPS status updates create no accrual. |
| WPS-15 | Confirm and allocate full or partial payments against source entitlements and native vouchers. | 10 | Duplicate evidence, excess allocation and competing postings fail. Rejected and reversed portions retain lineage. |
| WPS-16 | Native reporting for coverage, batch audit, provider status, payments and bank reconciliation. | 11 | Role/company report boundaries, currency subtotals and traceability to source records verified. |

## Open decisions and inputs

| Needed from project owner | Milestone |
| --- | --- |
| Use separate v15 and v16 test sites. | Use both sites for phase verification |
| Review the scaffold's provisional publisher and GPL-3.0-only licence. Public source is assumed. Desk access remains role controlled. | Before tagging a release |
| First intended provider and upload channel in each country, and the legal employer registrations and payer arrangements to support. | Before each adapter is designed |
| Provider pack for each target, including exact schema and effective date, synthetic accepted/rejected examples or a test channel, and response/status documentation. | Before approving a production format |
| Payroll policy for payable amount when Salary Slip net, rounded amount and the native payroll bank voucher differ. Confirm days, deductions and component classifications per provider, zero and withheld treatment, off-cycle runs and multiple slips per period. | Before accepting the common engine and each provider mapping |
| Finance authorization and evidence for settlement date, existing manual vouchers, aggregate/employee-wise accounting, FX and fees, and approval to post any new bank voucher. | Before accounting acceptance |
| Operational approvers and retention period for real files, evidence and access logs by jurisdiction and company. | Before production release |
