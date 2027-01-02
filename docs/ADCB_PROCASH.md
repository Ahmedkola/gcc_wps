# ADCB PROCASH SIF

The Phase 4 implementation covers the September 2026 ADCB employer-upload SIF guides. The two formats use separate adapter keys. Artifact generation runs on the app's allowlisted test sites with synthetic records and requires the `wps_phase4_adcb_fixture` process or site setting and **Allow Synthetic Formats** in WPS Settings. Use the `WPS-PHASE4-` prefix for synthetic Company, Payroll Entry, Employee and Salary Slip names. The bench test sets up its own records and opt-in. [Standard SIF guide](https://www.adcb.com/en/multimedia/pdfs/2026/september/wps-file-creation-guide-en.pdf) · [SIF with EVP guide](https://www.adcb.com/en/multimedia/pdfs/2026/september/wps-file-creation-with-evp-en.pdf)

## Synthetic configuration

- Use country code `AE`, currency `AED` and timezone `Asia/Dubai`. Set the provider code to `ADCB`, channel code to `PROCASH`, provider type to bank and channel mode to employer upload. Mark the country configuration, provider, employer and each format synthetic.
- Set the employer registration type to `MOHRE`. Enter the employer establishment number as a string of up to 13 digits. Use a company-owned Bank Account for the same company as the employer, linked to the provider's Bank and carrying the funding IBAN. The SCR uses ADCB routing code `600310101`.
- Set each employee profile's identity type to `MOHRE` and enter the 14-digit employee identifier and nine-digit WPS routing code as strings. Use an unspaced uppercase UAE IBAN for an employee account, or a numeric salary-card value of up to 23 digits. The candidate pads numeric cards to 23 digits. The maker's Payroll Entry roster must match the employer profiles effective on the format's rule date.
- Choose the adapter key and set effective component mappings. Explicitly assign each nonzero component affecting net pay to a supported category. A mapped deduction reduces its assigned category. Non-pay components require explicit exclusion. The candidate blocks negative category totals, extra precision, unallocated amounts, loan repayments, mismatched net and rounded pay, and conflicts with an observed bank voucher.

| Adapter key | Included component categories | Output |
| --- | --- | --- |
| `uae-adcb-procash-sif-2026-09` | `fixed`, `variable` | One EDR per employee with aggregate variable pay, then SCR |
| `uae-adcb-procash-evp-2026-09` | `fixed`, `housing`, `conveyance`, `medical`, `annual_passage`, `overtime`, `other`, `leave_encashment` | One EVP directly after each EDR with positive variable pay, then SCR |

Use **Prepare WPS Batch** on a submitted monthly Payroll Entry and select the employer and format. An independent WPS Payroll Approver approves the snapshot and generates the private artifact. The candidate requires a complete calendar month and positive, submitted salary slips. It uses calendar days for the date span and whole unpaid-leave days from the slip. Withheld, zero-pay, off-cycle and ambiguous coverage cases are left for review.

The candidate writes headerless ASCII with CRLF, a final line ending and two-decimal amounts. The filename uses the padded employer ID and the Dubai generation date and time through seconds. The SCR records the corresponding date and hour/minute, counts EDRs and sums serialized fixed and variable pay. If two generations claim the same employer filename in the same second, retry after that second. A retry on a generated revision verifies and reuses its existing artifact. Generating a file leaves dispatch and payment unconfirmed.

## Production acceptance

The byte fixtures verify the public-guide implementation using invented payroll records. The selected employer and channel still need ADCB confirmation of accepted account and routing values, record limits, byte conventions, duplicate handling and response evidence. The owner also needs to approve payable and voucher reconciliation, employer assignment, and the treatment of withheld, zero-pay and off-cycle cases. Obtain an accepted provider fixture or controlled validation result before production activation. Keep genuine payroll and bank responses in authorized private storage.
