# WPS specification register

Research date 2027-01-01. These are public-source design baselines. All production formats are pending provider selection and verification. This register contains source links and engineering findings. Keep authenticated responses, unpublished bank templates and payroll data in authorized private storage.

## Production format gate

For each country, provider, channel and version, capture issuer, revision, effective date, enrolment requirements, accepted file extension and filename rules, encoding, BOM, delimiter/record layout, quoting and line endings. Record each field's type, length, requiredness, zero/padding rules, currency units and rounding, code lists, record limits, amount/row controls, exception rules and duplicate semantics. Pin the implementation and synthetic known-good bytes. Verify the chosen channel using bank validation evidence or a controlled provider acceptance test. Review status codes and identify evidence for a completed payment. Record approval and effective dates. Keep the server-side production gate closed until all required evidence is recorded.

## UAE — Phase 4

**Evidence.** CBUAE and MOHRE establish the agent-based wage protection system. ADCB PROCASH publishes two September 2026 guides. The standard SIF uses EDR and a final SCR. The EVP variant also places a breakdown immediately after each EDR with variable pay. The SCR counts EDRs and reconciles fixed plus variable pay in AED. Emirates Islamic businessONLINE is a separate provider baseline. [CBUAE UAEWPS](https://centralbank.ae/en/our-operations/payments-and-settlements/uae-wages-protection-system-uaewps/) · [MOHRE WPS](https://www.mohre.gov.ae/en/guidance-and-awareness-portal-new/wages-protection-system) · [ADCB SIF guide](https://www.adcb.com/en/multimedia/pdfs/2026/september/wps-file-creation-guide-en.pdf) · [ADCB EVP guide](https://www.adcb.com/en/multimedia/pdfs/2026/september/wps-file-creation-with-evp-en.pdf) · [Emirates Islamic SIF guide](https://beta.emiratesislamic.ae/-/media/ei/pdfs/business-online/salary-and-utility-payments/ei_businessonline_salary_wps_file_creation_user_guide.pdf)

**Selected.** ADCB PROCASH employer upload is the first channel. Both SIF variants have synthetic adapters. See the [ADCB setup and acceptance notes](../docs/ADCB_PROCASH.md).

**Needed for production.** Confirm the enrolled employer's variant, account and routing directory, salary-card rules, ASCII/CRLF assumptions, roster policy, file limits, duplicate handling and validation/settlement evidence. Obtain a provider-accepted synthetic file or a controlled validation result. Record which employer categories and dated MOHRE rules apply before adding compliance checks.

## Oman — Phase 5

**Evidence.** Use the Ministry/CBO 2023 Arabic SIF technical document as the public baseline. It defines CSV with header titles and values, employee records with beneficiary BIC and account/IBAN, and three-decimal OMR wage values. It distinguishes employer from payer and conditions different registered entities. The Ministry FAQ requires roster coverage for wage payment files, including zero-pay cases with explanations. The FAQ describes a sequence scope tied to wage month, while the 2023 PDF describes employer, bank and creation date. Confirm actual sequence rules. The older bilingual PDF is historical. Ministerial Decision 729/2024 supersedes 299/2023, which the FAQ still references. [Ministry WPS resources](https://www.mol.gov.om/pages/ABOUT-WPS) · [2023 technical PDF](https://staff.mol.gov.om/DSMVD/CMS/dynamicpagefile/wps_ar.pdf#page=4) · [Ministry FAQ](https://mol.gov.om/WpsFAQ) · [Ministry report listing Decision 729/2024](https://staff.mol.gov.om/DSMVD/CMS/WebSiteMediaAnnual/15062026%20124541%20%D9%85_5hvqmsku5hdjqsmhkjmhy1s5202652026124540%D8%A7%D9%84%D9%85%D9%88%D9%94%D8%AA%D9%85%D8%B1%20%D8%A7%D9%84%D8%B5%D8%AD%D9%81%D9%8A%202025.pdf#page=14) · [Decision 729/2024 text](https://qanoon.om/p/2024/mol20240729/)

**Needed.** The Ministry links a sample CSV whose download returned a rejection page during the review. Obtain the current bank-issued template and a validated synthetic sample. Confirm sequence scope, delimiter/encoding, bank codes, payer eligibility, roster exceptions, basic salary interpretation and notes/payment codes. [Ministry sample link](https://staff.mol.gov.om/DSMVD/CMS/DynamicPageFile/SIF_1212635_BMCT_20170726_001.csv)

## Qatar — Phase 6

**Evidence.** QCB identifies WPS as a joint wage-monitoring system with the Ministry of Labour. QNB publishes a QCB-circulated SIF format with version-dependent validation. It documents employer/payer information, monthly totals, employee identity and account fields, and columns for allowances and deduction reason. Commercial Bank publishes its own guide and an online SIF tool. Establishment ID width and padding need to be tested against the channel's filename and record rules. [QCB retail payment systems](https://www.qcb.gov.qa/en/Pages/Retail-payment-systems.aspx) · [QNB WPS SIF format](https://www.qnb.com/sites/qnb/qnbqatar/document/en/enWPSSIFNew) · [Commercial Bank WPS guide](https://www.cbq.com.qa/-/media/project/cbq/cbqwebsite/documents/cib-wps-guide.pdf)

**Needed.** Confirm target bank, active and retired versions, exact headers and codes, QID/visa rules, account/pay-card representation, transport settings, allowance/reason mapping and accepted fixture with return evidence.

## Saudi Arabia — Phase 7

**Evidence.** HRSD directs employer wage compliance uploads to Mudad and describes period/type selection, compliance review and justifications. Al Rajhi distinguishes employer payroll input, bank feedback on execution, and its digitally signed WPS file. The bank also advertises direct Mudad submission for enrolled customers. The design preserves incoming authenticated files unchanged and records source, receipt and Mudad outcome. [HRSD wage file upload](https://www.hrsd.gov.sa/en/ministry-services/services/%D8%B1%D9%81%D8%B9-%D9%85%D9%84%D9%81-%D8%AD%D9%85%D8%A7%D9%8A%D8%A9-%D8%A7%D9%84%D8%A3%D8%AC%D9%88%D8%B1) · [Al Rajhi payroll](https://www.alrajhibank.com.sa/en/Business/Cash-Management/Payroll) · [Al Rajhi direct Mudad workflow](https://alrajhibank.com.sa/Business/Cash-Management/payroll/WPS)

**Needed.** Target bank's employer-input layout and onboarding rules, synthetic input and result cases, exact status semantics, documentation for the signed response and confirmation of manual or bank-managed Mudad filing. Use private authorized access for authentic artifacts. A file digest records integrity and cannot establish bank authorship.

## Bahrain — Phase 8

**Evidence.** LMRA and BENEFIT document the enhanced WPS 2.0 workflow through EMS and approved payment providers. The January 2026 LMRA manual, sections 8–10, describes the downloadable EMS template, fixed/social/variable pay, maker/checker, split recipient accounts, a 1,000-transaction limit and distinct processing/settlement statuses. Confirm the limit and accepted splits against the selected channel. The linked workbook could not be inspected from the research tool. [LMRA launch](https://blog.lmra.gov.bh/en/2025/10/21/lmra-launches-the-enhanced-wages-protection-system/) · [BENEFIT WPS 2.0](https://benefit.bh/others/wps/Default) · [LMRA WPS manual v2](https://lmra-portal.techbay.io/file/2026-10/wps-user-manual-eng-1.pdf#page=18)

**Needed.** Download the current template from the target EMS account or supply the approved provider alternative. Confirm workbook format, cell types, identity/pass-through fields, BHD amount representation, valid splits, rejection and settlement evidence and justification handling.

## Kuwait — Phase 9

**Evidence.** The Central Bank of Kuwait announced KWPS on 28 September 2026, with local bank processing and Public Authority for Manpower compliance oversight. Commercial Bank of Kuwait's onboarding instructions specify a nine-digit PAM file number for its enrolment. Public onboarding material does not supply a verified exporter schema for that channel. [Central Bank launch](https://www.cbk.gov.kw/en/cbk-news/announcements-and-press-releases/press-releases/2026/09/202609280825-cbk-launches-kuwait-wage-payment-system-kwps) · [Commercial Bank of Kuwait salary onboarding](https://trading.cbk.com/Corporate-Banking/Corporate-Online-Banking/Kuwait-Wages-Protection-System-WPS)

**Needed.** Identify the active KWPS-enabled bank channel and obtain its current salary template, PAM binding and worker identity rules, KWD units and scale, amendment rules, accepted synthetic file, and status and settlement evidence. Confirm explicitly that the chosen salary upload channel submits through KWPS.
