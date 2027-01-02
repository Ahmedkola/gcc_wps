# Phase 2 design proposal: master data and access control

**The owner approved the Phase 2 defaults for implementation.** This document defines the Phase 2 slice that satisfies WPS-02 and the Phase 2 row of [PLAN.md](PLAN.md). It adds only the seven approved master DocTypes. It does not implement extraction, batches, provider adapters, real production formats, attachment workflows, or accounting.

The proposal is based on the Phase 1 role scaffold and the source review in [BENCH_REVIEW.md](BENCH_REVIEW.md). The local v16 bench is Frappe 16.68.0 (`1e59ebb8`), ERPNext 16.64.0 (`d22758970c`), and HRMS 16.60.0 (`1b2d7e0`). The separate v15 bench is Frappe 15.133.1 (`ca31a75`), ERPNext 15.129.5 (`208e9fd`), and HRMS 15.64.15 (`cfb4a2a`). The local Frappe `frappe/model/db_query.py` and `permissions.py` on both benches expose list query conditions and document permission hooks; both layers are needed. ERPNext Company, Employee and Bank Account metadata plus HRMS Salary Component metadata are also inspected on both benches. Source anchors and exact upstream commits are recorded in [BENCH_REVIEW.md](BENCH_REVIEW.md). Neither a form rule nor a workspace rule is sufficient.

## Scope and common conventions

Use Frappe `Date` fields for validity boundaries, `Check` for flags, `Int` for explicitly integral values, `Link` for native identities, `Select` for closed enums, `Data` for opaque provider identifiers, and `Small Text` only for bounded human-readable rationale. Identifier, registration, IBAN, bank routing, provider code, and external account values are strings and must never be numerically coerced. Currency uses a `Link` to `Currency`; amounts and payroll values are not stored in these masters.

`valid_from` and `valid_to` are inclusive business dates in the configured jurisdiction's calendar; blank `valid_to` means open-ended. A record is effective when `valid_from <= as_of_date <= valid_to` (or no upper bound). Reject `valid_to < valid_from`. Adjacent intervals may meet on consecutive dates (`to=2027-03-31`, next `from=2027-04-01`); a shared date overlaps. Date basis is selected in the country configuration and is explicit: payroll period end, payment date, or another owner-approved country rule. Do not silently derive a date from server time.

No natural scope may have two active rows whose inclusive effective ranges intersect. Compare intervals as `a.from <= b.to` (with open end treated as infinity) and the symmetric condition. Inactive rows can retain historical overlaps only if marked inactive and never selected; reactivation runs the same overlap validation. Use MariaDB named locks keyed by normalized conflict scopes, acquired in sorted lexical order with bounded wait. Immediately after each successful acquisition, register one idempotent release callback on both `frappe.db.after_commit` and `frappe.db.after_rollback`, so a later lock timeout/exception releases any earlier lock on transaction completion. After acquiring all required locks, run a **current/locking read** (`SELECT ... FOR UPDATE`, not an ordinary consistent read) for every existing interval in each scope, then validate and write in the same transaction. This matters under InnoDB REPEATABLE READ: an earlier ordinary read in the request may have established a snapshot that does not include a contender which committed while this request waited for the named lock. The locking read sees the current committed state. Named locks are connection/session scoped, not transaction scoped. Do not manually commit or rollback inside validation; let Frappe complete the request transaction and run its completion callback. For non-sensitive deterministic scope keys, keep a unique `(scope_key, valid_from)` index as an exact-duplicate backstop. For scopes involving `payer_code`, the stored `scope_key` is random and cannot serve as that backstop; serialize and current-read check the natural fields under the non-reversible keyed conflict lock instead of persisting a payer-derived key. Frappe v15/v16 both expose these transaction callback managers and `for_update` reads in local `database.py`; verify exact adapter behavior on both supported stacks. If DB named locks are unavailable, use a persisted stable lock row and current locking read, not a read-before-lock check.

Acquire **all** locks required by a write in one global sorted order: old and new interval scope (for edits that move a row), target natural uniqueness scope, all linked parent-link scopes, then secondary uniqueness/conflict scopes; sort every complete key lexically before acquisition, not by category. Resolve candidate parent identities first, acquire locks, then locking/current-read the document and recheck that the old/new parent links are unchanged; if changed while waiting, let the transaction roll back/release and return a safe conflict for the caller to retry. Apply the same rule to enable/disable and natural-key edits. For employee identity uniqueness, use a separate conflict lock derived from country + identity type + a keyed digest of the normalized identifier; never include the identifier in the lock name, stored key, logs or error text. The digest secret must be stable across all workers; rotate only while WPS writes are quiesced so workers cannot use different lock names concurrently. For salary mappings, use a broader conflict scope `(company, format, component, direction)` that omits optional employer profile, so a company-wide mapping and an employer-specific mapping cannot concurrently create ambiguous active coverage. Re-read interval, parent and uniqueness candidates using locking/current reads after lock acquisition. If an additional uniqueness rule is introduced, it must name its lock key, participate in this sorted acquisition, and have a locking-read validation before it is considered safe.

Use database uniqueness where the key is deterministic and non-sensitive: unique `scope_key` for Export Format identity, and unique `(scope_key, valid_from)` for Country Configuration, Provider, Employee Profile exact starts, and Salary Component Mapping exact starts. Unique keys remain reserved for disabled rows too. WPS Employer Profile uses a random `scope_key`; enforce its exact natural key/start with the serialized locking/current-read check on `(company, employer_code, provider, payer_code, valid_from)` and never store a payer-derived index key. Employee cross-person identity uniqueness and company-wide/employer-specific mapping ambiguity use their additional conflict-lock/current-read checks. Active interval overlap still requires the interval current read; an exact unique index alone cannot prove non-overlap.

**Activity predicate.** WPS Settings is the singleton and has no interval; every production setting remains hard-disabled by Phase 2 code. For Country Configuration, Provider, Export Format, Employer Profile, Employee Profile, and Salary Component Mapping, `active(record, d)` means `disabled=0`, `valid_from <= d`, and (`valid_to` is empty or `d <= valid_to`), plus every linked effective parent is also active and covers the child's complete validity interval. A disabled/provisional draft is never effective and is never selected. A linked parent covers child `[a,b]` only when `parent.valid_from <= a` and parent has no end if child has no end, otherwise `child.valid_to <= parent.valid_to`. A record marked `synthetic_only=1`, or with a synthetic-only parent, is configuration-active only when `allow_synthetic_formats=1` and remains forever unusable by production selection. Native Company, Employee, Bank Account and Salary Component links must be enabled/current according to their own metadata; native records do not supply a WPS historical interval unless they have explicit employment dates.

| Master | Active/effective predicate |
| --- | --- |
| WPS Settings | No dated active state. Phase 2 production flags must remain `0`; `allow_synthetic_formats` can only affect synthetic configuration. |
| WPS Country Configuration | Not disabled and date-effective for its country + rule family. |
| WPS Provider | Not disabled and date-effective, with a full-interval active `wage_protection` Country Configuration parent for its country. |
| WPS Export Format | Not disabled and date-effective, with full-interval active Provider/Country parents. Synthetic config is selectable only if synthetic formats are allowed. Production-selectable is always false in Phase 2. |
| WPS Employer Profile | Not disabled and date-effective, with full-interval active Provider/Country parents and current valid Company, payer Company and Bank Account relations. |
| WPS Employee Profile | Not disabled and date-effective, with full-interval active Employer Profile/Provider/Country parents and matching Employee/company. |
| WPS Salary Component Mapping | Not disabled and date-effective, with full-interval active Export Format and, if present, Employer Profile parents. |

Each DocType has `name` as its immutable Frappe primary identity, `owner`, `creation`, `modified`, `modified_by`, `docstatus` as supplied by Frappe. Add `disabled` (`Check`, required, default 1) to configurable records where applicable. Masters are not submitted documents; `docstatus` is not a lifecycle mechanism. A normal write cannot set `production_formats_enabled` or `production_environment` to 1, cannot set `production_approved` to 1, and cannot enable a non-synthetic format in Phase 2. These guards are server-side and run for all supported create/update routes. Even if a stale/legacy database row contains any of those flags as 1, Phase 2 selection uses an unconditional closed production gate and returns no production-usable format. A future phase must implement an explicit migration and release gate before changing that policy.

## Seven master DocTypes

### 1. WPS Settings — global singleton

One singleton record; there is no Company scope. Configuration Manager may read or change it; Administrator has Frappe's native superuser bypass.

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `production_formats_enabled` | Check | yes, default 0 | Global kill switch. Phase 2 keeps this false on install and upgrade. |
| `allow_synthetic_formats` | Check | yes, default 0 | Allows explicitly synthetic-only configuration for non-production demonstrations/tests. Never treated as production approval. |
| `production_environment` | Check | yes, default 0 | Operator assertion; must also remain false on fresh install and upgrade. |
| `retention_days` | Int | no | Deferred policy setting; unset in Phase 2 and has no runtime effect until a later phase. |

The global production gate is necessary but not sufficient: the selected format and its provider/country must also be active and approved. Phase 2 must not expose any operation that generates a payroll file.

### 2. WPS Country Configuration — global jurisdiction rules

One temporal stream per country and rule family; country configuration is global because the country-level law and date basis apply across employers. Provider-specific differences belong to Provider and Export Format.

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `country` | Link → Country | yes | Jurisdiction identity. |
| `country_code` | Data | yes | Stable ISO-style code snapshot/key; uppercase, exact length and uniqueness validated. |
| `rule_family` | Select | yes | `wage_protection`, `roster`, `identity`, or `calendar`; controlled choices, no arbitrary executable policy. |
| `currency` | Link → Currency | yes | Default expected currency, not a conversion instruction. |
| `timezone` | Data | yes | IANA timezone identifier; validated against installed timezone database. |
| `date_basis` | Select | yes | `payroll_period_end`, `payment_date`, or `owner_defined`; `owner_defined` requires rationale. |
| `valid_from` | Date | yes | Inclusive start. |
| `valid_to` | Date | no | Inclusive end. |
| `source_reference` | Small Text | yes | Public authority/provider source citation or private evidence reference token, not an attachment. |
| `source_revision` | Data | no | Revision/effective reference. |
| `approved_by` | Link → User | no | Required before an operational rule is enabled. |
| `approved_on` | Datetime | no | Set server-side with approver. |
| `disabled` | Check | yes, default 1 | Inactive until reviewed. |
| `synthetic_only` | Check | yes, default 0 | Blocks production selection when checked. |
| `scope_key` | Data, read-only | yes | Canonical key: country + rule family. Unique per interval start. |

Natural identity: `(country, rule_family, valid_from)` unique; effective ranges for `(country, rule_family)` may not overlap while enabled. Country and currency links must exist and be enabled. This configuration does not claim that a public baseline is a provider-accepted file format.

### 3. WPS Provider — global provider/channel catalog

Provider is globally identified; a particular employer's permitted provider binding is stored on its Employer Profile. A provider can operate multiple channels, which are distinct natural identities.

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `country` | Link → Country | yes | Provider jurisdiction. |
| `provider_code` | Data | yes | Stable operator code; preserve exact string. |
| `provider_name` | Data | yes | Display name. |
| `provider_type` | Select | yes | `bank`, `exchange_house`, `government_portal`, `approved_agent`, `other`. |
| `channel_code` | Data | yes | Exact channel identifier, distinct from provider. |
| `channel_name` | Data | yes | Display name. |
| `bank` | Link → Bank | no | Required when `provider_type=bank`; otherwise optional only where product policy says the channel is bank-operated. |
| `channel_mode` | Select | yes | `employer_upload`, `bank_managed`, `portal`, `other`. |
| `currency` | Link → Currency | yes | Supported settlement currency for this channel. |
| `valid_from` | Date | yes | Inclusive start. |
| `valid_to` | Date | no | Inclusive end. |
| `source_reference` | Small Text | yes | Public source or private evidence token. |
| `disabled` | Check | yes, default 1 | Inactive by default. |
| `synthetic_only` | Check | yes, default 0 | Excludes provider from production use. |
| `scope_key` | Data, read-only | yes | Canonical `(country, provider_code, channel_code)` key. |

Natural identity: `(country, provider_code, channel_code, valid_from)` unique. Enabled effective periods for the provider/channel identity cannot overlap. Validate that the linked Bank is valid when required; validate currency and country against the effective country configuration, without assuming the bank's home country is necessarily the employer jurisdiction.

### 4. WPS Export Format — immutable version catalog

One immutable version applies to one country, provider, channel and format code. A new specification revision is a new record, never an edit to an enabled or previously approved record. Provider evidence can be private; persist only a reference token and its digest if useful, never the file contents in public source or ordinary fields.

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `country` | Link → Country | yes | Must match provider country. |
| `provider` | Link → WPS Provider | yes | Exact channel record. |
| `format_code` | Data | yes | Stable family, e.g. `SIF`; not an implementation promise. |
| `version` | Data | yes | Issuer's exact version/revision string. |
| `valid_from` | Date | yes | Inclusive use start. |
| `valid_to` | Date | no | Inclusive use end. |
| `currency` | Link → Currency | yes | Must match provider channel currency unless a reviewed exception is recorded. |
| `date_basis` | Select | yes | `payroll_period_end`, `payment_date`, or `owner_defined`; must be consistent with applicable country rule. |
| `adapter_key` | Data | no | Reserved key; Phase 2 leaves blank and does not load code or activate an adapter. |
| `supersedes_format` | Link → WPS Export Format | no | Replacement lineage. Must point to an older same-country/provider/format version; no cycles. |
| `evidence_reference` | Small Text | yes | Private evidence reference or public source citation. |
| `evidence_digest` | Data | no | SHA-256 hex digest for an externally held evidence artifact. |
| `production_approved` | Check | yes, default 0 | Server-controlled approval; Phase 2 never sets true via seed. |
| `approved_by` | Link → User | no | Required if production approved. |
| `approved_on` | Datetime | no | Server-set with approver. |
| `synthetic_only` | Check | yes, default 0 | True for demonstration fixtures; prohibits production use. |
| `disabled` | Check | yes, default 1 | Inactive by default. |
| `scope_key` | Data, read-only | yes | Canonical `(country, provider, format_code, version)` identity. |
| `content_fingerprint` | Data, read-only | no | Hash of all immutable semantics listed below, set at first approval/activation. |

Natural identity is `(country, provider, format_code, version)` and is unique regardless of disabled state; disabling never frees a name/version or same-start key. An effective period is unique per that exact identity. If the issuer reuses a version string with changed bytes/rules, create a new internal `version` suffix and cite the issuer revision; do not overwrite. Once a format has ever been enabled or approved, its identity and content fields (`country`, `provider`, format/version, dates, currency, date basis, evidence reference/digest, synthetic status, adapter key, `supersedes_format`) are immutable. Retirement is one-way: first disable its active mappings, then set `disabled=1`; never reactivate a retired format. Correct or restore by creating a new version with `supersedes_format` pointing to the retired row. Before first activation, Configuration Manager may edit a disabled draft but exact identity/same-start uniqueness still applies. Phase 2 never enables a real format, so these lifecycle tests use synthetic data and do not imply production approval.

### 5. WPS Employer Profile — company-scoped legal employer and payer identity

Company-specific identity and permitted payer relationship. Multiple legitimate employers can exist for one Company; the employer and payer may differ only where jurisdiction and provider policy allow it.

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `company` | Link → Company | yes | Legal ERP company. |
| `country` | Link → Country | yes | Must match Company country (or be explicitly owner-approved if the ERP entity is cross-border). |
| `employer_code` | Data | yes | Stable local code. |
| `legal_name` | Data | yes | Legal employer label. |
| `registration_type` | Data | yes | Country-defined kind of establishment/employer registration. |
| `registration_id` | Data | yes | Opaque string; preserve leading zeroes. Sensitive identifier. |
| `payer_company` | Link → Company | yes | Company legally making payment; may equal `company`. |
| `payer_code` | Data | yes | Provider/authority payer identifier, opaque string. Sensitive identifier. |
| `provider` | Link → WPS Provider | yes | Authorized provider/channel. |
| `bank_account` | Link → Bank Account | yes | WPS funding account. |
| `currency` | Link → Currency | yes | Must match provider and account/company currency policy. |
| `valid_from` | Date | yes | Inclusive start. |
| `valid_to` | Date | no | Inclusive end. |
| `disabled` | Check | yes, default 1 | Inactive by default. |
| `synthetic_only` | Check | yes, default 0 | Excludes test identity from production. |
| `scope_key` | Data, read-only | yes | Random opaque internal key, not derived from payer or registration identifiers. Natural identity is validated from the source fields under a non-sensitive conflict lock. |

Natural identity: `(company, employer_code, provider, payer_code, valid_from)` unique. Active intervals for the exact employer/payer/provider scope cannot overlap. The visible/stored `scope_key` is random and opaque; it must not encode or hash a low-entropy `payer_code`. Validate linked Company and payer Company existence; country consistency; Bank Account's `company` equals payer Company; Bank Account not disabled and its linked GL Account currency where configured; provider country and currency; matching WPS country rule over the active interval. Do not infer that Company.default_bank_account is a Bank Account: upstream Company points its default to a GL Account. Never expose full registration or payer identifiers to users without company grant and an appropriate role.

### 6. WPS Employee Profile — company/employer-scoped employee identity

Effective-dated WPS identity and payout routing profile. Identity values are strings. Phase 2 stores setup values only; later batch snapshot code must apply the appropriate boundary date and snapshot the resolved values under its own permissions.

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `company` | Link → Company | yes | Must match Employee.company. |
| `employer_profile` | Link → WPS Employer Profile | yes | Must be valid for company and effective period. |
| `employee` | Link → Employee | yes | Native HRMS employee identity. |
| `country` | Link → Country | yes | Must match employer profile. |
| `identity_type` | Data | yes | Country/provider-defined code; string. |
| `identity_value` | Data | yes | Opaque string, sensitive. Preserve leading zeroes and significant spaces only if provider rules permit. |
| `beneficiary_name` | Data | no | Optional provider-facing value; follow country rules. |
| `account_type` | Select | yes | `employee_account`, `pay_card`, `provider_reference`, `other`. |
| `account_value` | Data | yes | Opaque account/IBAN/routing token; highly sensitive. |
| `account_currency` | Link → Currency | yes | Until a format link exists in a later phase, must equal Employer Profile `currency`, Provider `currency`, and every effective `wage_protection` WPS Country Configuration `currency` covering the whole profile interval. No implicit FX. |
| `valid_from` | Date | yes | Inclusive start. |
| `valid_to` | Date | no | Inclusive end. |
| `source_reference` | Small Text | no | Provenance/approval reference, not account contents. |
| `disabled` | Check | yes, default 1 | Inactive by default. |
| `scope_key` | Data, read-only | yes | Canonical `(company, employer_profile, employee, identity_type)` key. |

Natural identity: `(company, employer_profile, employee, identity_type, valid_from)` unique even when disabled; effective ranges for `(company, employer_profile, employee, identity_type)` cannot overlap. Also reject two active routing records for the same employee/profile/date unless the owner approves an account-sequence policy. Validate Employee.company, Employer Profile.company/country, employee employment bounds where available (`valid_from` no earlier than `date_of_joining`, and no later validity than a set `relieving_date`), and employer/provider country. Two distinct employees may not share an active `(country, identity_type, identity_value)` interval; disabled identity rows do not reserve an identity across employees, but same natural key/start remains unique. The Phase 2 default is country-wide identity uniqueness.

### 7. WPS Salary Component Mapping — company/format-scoped classification

Explicit mapping from a native Salary Component to a provider format category and direction. It is intentionally not a payroll calculator or inclusion engine in Phase 2.

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `company` | Link → Company | yes | Scope owner. |
| `country` | Link → Country | yes | Must match format. |
| `employer_profile` | Link → WPS Employer Profile | no | If specified, mapping applies only to this employer; otherwise company-wide. |
| `export_format` | Link → WPS Export Format | yes | Immutable version. |
| `salary_component` | Link → Salary Component | yes | Standard HRMS component. |
| `direction` | Select | yes | `earning`, `deduction`, `employer_contribution`, `other`; validate against source component type independently on v15 and v16. |
| `provider_category` | Data | yes | Exact format category/code, opaque string. |
| `inclusion_policy` | Select | yes | `include`, `exclude`, `review_required`. |
| `valid_from` | Date | yes | Inclusive start; on enable, cannot predate format validity. |
| `valid_to` | Date | no | Inclusive end; on enable, cannot exceed format validity. |
| `disabled` | Check | yes, default 1 | Inactive by default. |
| `scope_key` | Data, read-only | yes | Canonical `(company, employer_profile-or-*, export_format, salary_component, direction)` key; it contains no employee, bank, registration or payer identifier. |

Natural identity includes the exact scope and `valid_from`; active intervals for that scope cannot overlap. A company-wide row and employer-specific row may not both cover a date for the same company/format/component/direction; Phase 2 rejects that ambiguity instead of silently preferring one. The broader mapping conflict scope must be locked and current-read checked alongside the exact interval scope. Company must match Employer Profile when provided; employer provider/country and selected format must match; Salary Component must exist and type must fit the selected direction. Provider category is not inferred from component label.

## Relationship integrity

All relationship checks run on server-side validate and again immediately before activation. Validate links by loading the referenced documents with permission-aware checks for interactive users, then apply invariant checks even in trusted migration/system paths.

An enabled child may not merely overlap its parent's dates: the parent must cover the child's entire interval under the predicate above. This applies Provider → applicable Country Configuration, Export Format → Provider and Country Configuration, Employer Profile → Provider and Country Configuration, Employee Profile → Employer Profile/Provider/Country Configuration, and Salary Component Mapping → Export Format plus optional Employer Profile. An open-ended child therefore requires every effective parent interval to be open-ended. Disabled drafts may point to disabled or not-yet-effective parents and may be edited, but cannot be enabled until the whole chain passes containment and status checks. A disabled parent cannot be newly activated while an active child points to it.

Parent date/status changes use the same conflict protocol: all child create/update/enable operations first lock their parent-link scope; a parent edit locks that same stable scope and uses locking/current reads to enumerate all affected active direct children. It rejects a proposed interval/status that would leave any child uncovered or disable an active parent. Children cannot slip in between enumeration and write because their path requires the same lock. Where a child has multiple effective parents (Mapping has Format and sometimes Employer), acquire every parent-link lock in the global sorted order. Parent changes are atomic document writes; never manually commit. If the implementation cannot reliably identify and lock all direct child scopes on a parent edit, it must deny that edit rather than leave a dangling active child.

| Relationship | Required invariant |
| --- | --- |
| Employer Profile → Company / payer Company | Both exist; employer country is consistent with legal company policy; payer is explicitly represented, not inferred from company default. |
| Employer Profile → WPS Provider / Country Configuration | Provider and profile country align; profile currency equals Provider currency and the effective `wage_protection` country currency; each parent is enabled/effective for the full profile interval. |
| Employer Profile → Bank Account | Account's Company equals payer Company; account active; currency is compatible with Employer Profile, Provider, and any enabled format. |
| Employee Profile → Company / Employee | Employee.company equals profile.company; profile employer belongs to same company; no cross-company employee link. |
| Employee Profile → Employer / Provider / Country | Employer and profile country align; provider is reached through employer; identity/account uniqueness validated in effective scope. |
| Employee Profile → currency | Account currency matches profile provider/format policy; no implicit FX. |
| Salary Component Mapping → Company / Employer / Format | Company matches optional employer and format's country/provider chain; format is effective for mapping dates. |
| Salary Component Mapping → Salary Component | Link exists; direction and inclusion choices are valid for the component metadata on each supported HRMS major. |

The linked ERPNext Bank Account has a `disabled` flag and may link to a GL Account; validate it is not disabled and its owning Company equals the payer Company. For the account currency, validate the linked GL Account's `account_currency` where configured. The Bank Account itself does not provide a WPS-effective-date interval in the inspected v15/v16 metadata, so Phase 2 validates its current enabled/company/currency relationship at every WPS save/enable; historical bank-account dating is out of scope. WPS document reads must not expand the linked Bank Account into the WPS response; the native Bank Account's own DocPerms govern separate direct reads.

Do not hardcode a rule that the WPS employer is always the ERP Company, that payer always equals employer, or that payer account currency always equals base currency. Require an explicit relationship and reject combinations that violate the selected provider/format rule. No Phase 2 validation creates or changes ERPNext accounting records.

## Grants and document permissions

Company grants are standard Frappe `User Permission` records for `Company`, created and maintained by an authorized administrator. For WPS data, a grant means the user may work with that company's scope only when their WPS role also grants the requested operation. A user with a WPS role and no Company grant sees and accesses no company-scoped record. Global records (Country Configuration, Provider, Export Format and Settings) have general read/write permission only for Configuration Manager; operational roles receive only the specific safe `select` permission needed for native Link choices. Administrator has Frappe's native superuser bypass.

The owner approved the following baseline for Phase 2. WPS role permissions compose additively: a user's effective WPS rights are the union of their WPS roles, but every Company-scoped operation still requires a matching Company User Permission. No WPS role and no Company grant means no company data. A user with the System Manager role is not a WPS operator, even if someone also assigns a WPS role; app document permission hooks deny direct reads/writes and permission query conditions return no rows for that account. This closes Frappe's System Manager `can_export` shortcut for WPS DocTypes. Administrator remains the native exception described below. There is no separation-of-duties enforcement between WPS roles in Phase 2 because no production approval action exists.

| Role | Global settings/catalog | Company-scoped masters | Sensitive fields | Intended use |
| --- | --- | --- | --- | --- |
| WPS Configuration Manager | Read/write Country Configuration, Provider, Export Format; read/write global Settings | Read/write Employer Profile, Employee Profile and Mapping only for granted Companies | Full for granted Companies | Configure and maintain master data. No production approval action exists in Phase 2. |
| WPS Payroll Maker | No catalog CRUD; `select` lookup only through safe active values | Read; Employee Profile and Mapping read-only; no Employer Profile edit | Sensitive fields omitted | Later prepare payroll input. Phase 2 grants no batch action. |
| WPS Payroll Approver | No global CRUD; `select` lookup only through safe active values | Read-only for granted Companies | Sensitive fields omitted in the Phase 2 default | Independent review role; no Phase 2 production approval operation. |
| WPS Finance | No global CRUD | Read Employer Profile and currency for granted Companies; no funding-account link or employee identity/account access by default | Sensitive fields omitted | Later financial scope only. |
| WPS Auditor | No CRUD; safe `select` lookup only | Read-only for granted Companies | Sensitive fields omitted | Review configuration and lineage. |
| System Manager | No WPS access under the approved baseline, even with a WPS role | No WPS access | No WPS sensitive values | Platform administration does not create a Company grant or WPS authorization. |
| Administrator | Native Frappe superuser bypass applies | Native access to all records | Native access to all fields | Trusted break-glass account; this bypass is not an app-generated, auditable WPS action. |

| DocType | Configuration Manager | Payroll Maker | Payroll Approver | Finance | Auditor |
| --- | --- | --- | --- | --- | --- |
| WPS Settings | Read, update; no create/delete | None | None | None | None |
| WPS Country Configuration | Create, read, update, select; no delete | Select safe values only | Select safe values only | Select safe values only | Select safe values only |
| WPS Provider | Create, read, update, select; no delete | Select safe values only | Select safe values only | Select safe values only | Select safe values only |
| WPS Export Format | Create, read, update, select; no delete | Select safe values only | Select safe values only | Select safe values only | Select safe values only |
| WPS Employer Profile | Create, read, update, select; no delete | Read/select only | Read/select only | Read/select only | Read/select only |
| WPS Employee Profile | Create, read, update, select; no delete | Read/select only | Read/select only | None | Read/select only |
| WPS Salary Component Mapping | Create, read, update, select; no delete | Read/select only | Read/select only | None | Read/select only |

For all five WPS roles, unspecified rights are denied; all company-scoped read/select/create/update operations require the Company grant. `write` includes update only; Frappe `create` is separately granted as shown. No WPS role has delete, submit, cancel, amend, import, export, share, report, or the core `Bulk Update` DocType permission. Sensitive fields (`registration_id`, `payer_code`, `bank_account`, `identity_value`, `account_value`) have their own permlevel: Configuration Manager receives field read/select/write; all other WPS roles receive no access and fields are omitted from their returned documents. Configuration Manager may create/update those values only on a company-granted record. App document permission hooks and list query conditions deny WPS access when the System Manager role is present, preventing the native `can_export` shortcut from returning WPS rows. Administrator has native bypass and cannot be claimed to obey these DocPerms.

Ordinary System Manager gets no WPS access under this approved baseline, including when combined with a WPS role. Frappe's native permission code returns an allow for the `Administrator` user before ordinary permission evaluation (verified in v15/v16 `frappe/permissions.py`), so application hooks cannot honestly promise to audit or block every native Administrator read. WPS-owned actions (such as a future explicit approval service) must record the actor and event, but that does not turn native Administrator access into an audited operation. Restricted users without a Company grant have zero company-scoped visibility and cannot create a record by guessing a Company name.

Field-level treatment: `registration_id`, `payer_code`, `bank_account` (the funding account Link), `identity_value`, `account_value`, and any future full banking identifiers are sensitive. Native Frappe field permission levels are the baseline: assign these fields to a restricted permlevel and grant `read`/`select` at that level only to Configuration Manager in the Phase 2 default; an owner may approve other roles before implementation. In both pinned sources, `Document.apply_fieldlevel_read_permissions` removes fields above the caller's readable permlevels; `frappe/api/v1.py::read_doc` and `frappe/client.py` document reads call the field permission handling, and DB query code checks selected field permlevels. Unauthorized callers should receive the field omitted, never a masked stand-in. Do not assume masked native REST or direct form serialization. Never put full values in list columns, Link titles, autocomplete results, global search, dashboard counts, exception text, logs, audit descriptions, or validation errors. If product requires a masked view, build it as a separate allowlisted projection in a supported app-owned route. Do not log submitted field values. Validation errors use field names and generic relationship descriptions, not the rejected identifier or the existence/details of another company's record.

## Server-side enforcement on Frappe v15 and v16

Use native DocPerm role permissions as the first gate, then app enforcement hooks for company scope and sensitive fields. Keep the hook signatures supported on both pinned majors and verify them against local source before implementation.

1. **List and report queries:** register `permission_query_conditions` for all company-scoped WPS DocTypes. Return a condition that permits only records whose `company` (or linked Employer Profile's company) is in the caller's explicit Company grants. No grant returns `1=0`. Global catalog query conditions allow Configuration Manager's setup access; operational `select` searches return only safe active values. Do not grant ordinary System Manager a WPS exception. Administrator is subject to Frappe's native bypass. Test `frappe.get_list`, list views, reports, link search and REST list calls. Do not use `get_all` in user-facing code because it bypasses permissions; any internal `get_all` must be justified and must reapply company checks before returning data.
2. **Direct form, REST and document reads:** implement `has_permission` hooks for company-scoped WPS doctypes, checking role, operation, record company, and Company grant. For child/linked scopes, resolve the parent under controlled access. Use normal `get_doc`/`check_permission` paths; never rely on hidden buttons or client scripts. Expected route outcomes are specified in the route matrix below.
3. **Writes:** in `validate` and before insert/update, require role and Company grant, check company remains authorized, verify every linked record's scope, and reject client-supplied immutable scope keys/approval metadata. Frappe document insert/save and exposed REST writes are in scope for these checks. The WPS roles do not get the native `Bulk Update` DocType permission; add a DocType-specific `has_permission` denial when a Bulk Update form targets one of the seven WPS masters so its `get_all` name enumeration cannot disclose other-company document names. The generic whitelisted `submit_cancel_or_update_docs` helper is a separate core route: it accepts names from its caller and calls `doc.save()` per name. Treat it as repeated document writes, not an atomic WPS bulk feature; each save must run normal WPS permission, Company grant, validation and locking. It may partially succeed and commits each row; return only the caller-supplied failed names. Test this behavior and the enqueued path, which Frappe runs under the initiating user. Do not claim a DocType controller can intercept trusted server code calling `frappe.db.set_value`, direct SQL, or other permission-bypassing database methods: the local v15/v16 `Database.set_value` performs a database update, not a document permission/controller validation. Keep such calls out of WPS services and treat code with direct DB access as trusted application code. Phase 2 provides no WPS import/bulk workflow. Do not trust `ignore_permissions=True` from a public method; migrations use a narrow internal service with explicit invariant checks.
4. **Linked lookups:** use Frappe's native `select` permission and standard Link search path first. Local v15/v16 DB query/link-search code checks `select` or `read` permission and applies permission query conditions; permission levels also govern field selection. Give a WPS operational role `select` only on safe catalog/target DocTypes and retain Company-scoped query conditions. Add a custom `get_query` or app-owned lookup only where the native search cannot enforce the selected Company/parent relationship or would expose an unsafe title. Filter results before returning options; revalidate every forged link on save. Do not create custom endpoints for every Link by default.
5. **Sensitive data:** omit restricted fields from native list views, search fields, titles, reports and exports. Verify native `frappe.client.get`, `get_list(fields=...)`, `get_value`, `search_link`, direct form serialization and REST document responses with unauthorized users. The supported surface is limited to these standard routes plus app-owned routes with a strict allowlist and explicit authorization. Fail closed by removing/restricting an exposed route or omitting sensitive fields if any tested core API returns a permlevel-protected value to an unauthorized user. Do not patch core serializers broadly or promise that every arbitrary API can be made safe by controller validation.
6. **Files and workspace:** Phase 2 has no attachments. Workspace and role visibility only decide what links appear in Desk; they do not authorize API calls, queries, direct forms or writes. Future attachments must inherit parent company permissions and have direct File route tests before any attachment workflow exists.
7. **Trusted system paths:** migrations and background work run with elevated context in Frappe. Explicitly establish actor/system purpose, select only intended records, re-run integrity checks, and avoid serializing raw identifiers into logs. No Phase 2 scheduler or background export is proposed.

Source anchors checked on the local v16 checkout `/home/ahmed/frappe-bench/apps` and v15 checkout `/home/ahmed/gcc-wps-v15-bench/apps`: `frappe/permissions.py::has_permission` and the Administrator early allow; `frappe/permissions.py::can_export` (System Manager export shortcut); `frappe/model/db_query.py::get_permission_query_conditions` and field checks; `frappe/model/document.py::apply_fieldlevel_read_permissions`; `frappe/api/v1.py::{document_list,read_doc,create_doc,update_doc}`; `frappe/desk/form/load.py::getdoc`; `frappe/client.py::{get,get_list,get_value}`; `frappe/desk/search.py::search_link`; `frappe/desk/reportview.py::{get,get_list,get_count,export_query,_export_query}` and its `can_export` check; `frappe/desk/doctype/bulk_update/bulk_update.py::{BulkUpdate.bulk_update,submit_cancel_or_update_docs}`; and `frappe/database/database.py` transaction callbacks and `for_update` reads. The source contains `permission_query_conditions` and `has_permission` hooks; query conditions feed DB query paths, while document permission hooks cover individual documents. Both DB query implementations check selected field levels. The standard Link search code uses `select` permission where applicable. These mechanisms must be paired with controller validation because link lookups and crafted document writes may take different routes. Trusted server code that directly changes the DB is outside controller validation. The source establishes available mechanisms only; test each supported public route on both pinned sites rather than assuming behavior from API names.

## Fresh install, Phase 1 upgrade, seeds and production gate

On a fresh install, create the seven DocTypes and role permission metadata, then initialize the singleton with `production_formats_enabled=0`, `production_environment=0`, `allow_synthetic_formats=0`. Do not seed any enabled real format, provider acceptance claim, real employer, employee, registration, account or identifier. Phase 2 seeds no WPS business-master rows; only the existing role fixture is installed. Tests create synthetic-only rows transactionally and remove them afterward.

On Phase 1 upgrade, create singleton/defaults idempotently with the same closed gates; do not infer approval from existing roles, company settings or upstream bank accounts. Existing Phase 1 role fixtures remain unchanged. Migration/repeated `bench migrate` must not re-enable any format or change operator-entered records. Production enablement is blocked in Phase 2 regardless of singleton values because there is no implemented exporter and no production-approved format. Server-side selectors return no production-usable version.

`production_formats_enabled=1` must require a later phase, owner approval of target country/provider/channel evidence and format acceptance, a real test on the selected provider route, independent approver, and explicit release gate implementation. Phase 2 seed fixtures remain role-only, as in Phase 1. Only synthetic-only test records may be used in tests; tests should create their data transactionally and clean up without storing real payroll data.

## Testable acceptance criteria for the implementation phase

The Phase 2 implementation tests use the approved role, field and cardinality defaults. Each criterion must pass on both pins in [PROGRESS.md](PROGRESS.md). Source inspection establishes that the framework offers the named hooks and native route mechanisms; it does not prove the custom app's behavior. Runtime test evidence is required for every acceptance item below.

### Supported route behavior

| Route | No WPS role or no Company grant | Wrong Company / missing record | Sensitive field requested explicitly |
| --- | --- | --- | --- |
| Desk list and `/api/resource/<DocType>` list; `frappe.get_list` | With no DocType read/select grant, framework denies. With a WPS read/select role but no Company grant, return an empty result. | Wrong-company rows are filtered out; a nonexistent filter/name produces no row. | A list projection naming a restricted permlevel field is rejected by field permission checks; the field must never be returned. |
| Desk form `frappe.desk.form.load.getdoc`; `frappe.client.get`; `/api/resource/<DocType>/<name>` GET | Direct document read is denied when the role/Company check fails. | Wrong Company is denied. Missing record follows the native missing-document response. Do not promise same HTTP status or exception body across route/version. | Full document serialization omits fields above readable permlevel. No masked substitute. |
| `frappe.client.get_value` | No doctype read permission is denied. A read-capable user with no Company grant gets an empty/`None` result after scoped filtering. | Wrong Company gives empty/`None`; absent record likewise has no value. | Explicitly requesting a field above the caller's permlevel is denied by query field permission; no value is returned. |
| Native `search_link` / Link autocomplete | No `select`/`read` permission is denied by the native search route. | With select permission but no matching Company/parent scope, return no options; missing records return no option. | Search fields and titles are safe non-sensitive fields only; sensitive permlevel fields cannot be selected or used as link titles. |
| Desk form create/save; REST resource POST/PUT | Missing create/write permission is denied. Roles in the matrix without create/update remain denied even if they can read. | A Company-granted Config Manager may write only inside the grant. A forged or wrong-company linked reference is rejected with a generic validation/permission error. A missing target on PUT follows native missing-document behavior. | Non-reader cannot set sensitive values. WPS controller rejects attempted sensitive changes by a role without field write; no submitted value is echoed. |
| Report Builder query route (`frappe.desk.reportview.get`, `get_list`, `get_count`) | WPS read roles may query only where DocType `read` is granted; no grant is denied. | No Company grant/wrong Company produces empty scoped results. | Same selected-field permlevel checks apply; restricted fields are denied. No saved WPS reports are registered. |
| CSV/report export (`frappe.desk.reportview.export_query`, Data Export), print, share, import | Ordinary WPS roles lack these rights; export is denied by native permission. System Manager's framework `can_export` shortcut may pass that check, but WPS permission query conditions return no rows for that account. | No WPS data is produced or changed. | No sensitive field can be exported. No WPS File attachments exist in Phase 2. Administrator is the native bypass exception. |
| Core Bulk Update UI (`Bulk Update.bulk_update`) | WPS roles lack `Bulk Update.write`; additionally deny when `document_type` is one of the seven WPS masters before name enumeration. | No WPS documents are enumerated or changed. | No data returned. |
| Generic `submit_cancel_or_update_docs` helper | It is a generic whitelisted core route, not WPS bulk UX. Target `doc.save()` denies roles without WPS write; a Company-granted Config Manager can update only allowed rows. | Each caller-supplied name is checked independently. Wrong-company/missing names are returned only as failed names; successful rows may commit while others fail. The route is explicitly non-atomic. | Normal field permlevels and WPS validation apply. It returns no WPS field data. |

Framework source evidence: both pinned `frappe/api/v1.py` resource handlers call DocType permission checks and field-level serialization (`read_doc`, `update_doc`, `create_doc`, `document_list`); both pinned `frappe/desk/form/load.py` form loaders check read permission then apply field-level read filtering; `frappe/client.py` implements `get`, `get_list`, and `get_value`; `frappe/desk/search.py` implements `search_link`; `frappe/desk/reportview.py` implements Report Builder query and export routes; and `frappe/model/db_query.py` applies query conditions and field-level checks. `reportview._export_query` checks export permission. In both pinned `frappe/desk/doctype/bulk_update/bulk_update.py`, `BulkUpdate.bulk_update` checks Bulk Update write then enumerates with `get_all`, while `submit_cancel_or_update_docs` reaches per-document `save()` and commits each document. Background job enqueue stores the initiating user. Frappe v15/v16 may return different status codes/messages for missing versus denied documents, so acceptance checks data disclosure and permission outcome rather than asserting identical transport shapes. Runtime proof is still required for the custom Company checks, custom DocPerms and route behavior on both pins. Administrator is outside ordinary WPS route guarantees because native Frappe grants its user bypass.

### Schema and temporal integrity

- Fresh install creates exactly `WPS Settings`, `WPS Country Configuration`, `WPS Provider`, `WPS Export Format`, `WPS Employer Profile`, `WPS Employee Profile`, and `WPS Salary Component Mapping`. No other WPS DocType is introduced in Phase 2. DocPerms and field permlevels match the approved baseline table exactly; all configurable records default `disabled=1`, Settings production flags default `0`, and sensitive fields have restricted permlevel read/select/write only for Configuration Manager. Verify unique indexes: Export Format `scope_key`; Country Configuration, Provider, Employee Profile and Salary Component Mapping `(scope_key, valid_from)`; WPS Employer Profile natural exact key is serialized/current-read checked because its visible scope key is random. All natural exact-start checks apply to disabled incumbents.
- All identifier/account fields (`registration_id`, `payer_code`, `identity_value`, `account_value`, codes) are `Data` strings. `00001234`, long values and punctuation round-trip exactly through authorized create/save/read. Unauthorized field reads omit or deny according to the route matrix.
- For every master with `valid_from`/`valid_to`, invalid date order fails; dates are inclusive; adjacent dates succeed; same-day and open-ended overlaps fail for active records. Same natural scope and same `valid_from` is unique even if either row is disabled. Disabled intervals do not participate in active-overlap selection, but reactivation runs full overlap and parent checks.
- Parent containment is tested for every listed edge: active child start/end must fit wholly inside each effective parent interval. An open-ended child requires open-ended parents. Disabled draft children may point to disabled parents but cannot enable. Parent disable/date shortening that would strand any active child is rejected; parent and child writes racing use one shared parent-link lock and locking current read.
- Employee `account_currency` equals Employer Profile currency, Provider currency, and every effective `wage_protection` Country Configuration currency over the entire Employee Profile interval. Employer Profile currency likewise equals its Provider and applicable country currency. Employer Bank Account's owning Company equals payer Company, its `disabled` is false, and its linked GL Account currency (when configured) matches profile currency. Cross-company, cross-provider, country, currency, format, employer and Salary Component links fail with safe generic errors.
- Format natural identity is unique even when disabled; version content is immutable after first activation/approval. Retirement is one-way and is blocked until active mappings are disabled; a retired version cannot reactivate. A replacement must be a distinct version linking `supersedes_format` to the prior one. A same-version duplicate or same-start duplicate including a disabled row fails.

### Deterministic concurrency tests

Use two independent database connections and explicit barriers; capture each transaction's lock/acquire/read/write/commit-or-rollback order. Each test runs on both database pins with the actual Frappe callback lifecycle, not mocked locking.

- **Initially empty scope:** T1 acquires the scope lock and pauses at a barrier before insert. T2 begins the same overlapping create and blocks. T1 inserts and commits. T2 acquires the lock, performs a locking/current read, sees T1's row, and rejects without inserting. Exactly one active row remains. Re-run with disjoint adjacent intervals; both commit.
- **Stale snapshot while waiting:** T2 performs an ordinary consistent read before lock acquisition (establishing its REPEATABLE READ snapshot), pauses. T1 locks, inserts a conflicting row and commits. T2 then acquires the named lock; its post-lock `FOR UPDATE` current read must see T1 and reject. This proves an earlier snapshot cannot authorize an overlap.
- **Scope move into contested destination:** T1 moves a record from scope A into B; T2 creates an overlapping B row. In schedule one, T1 wins B's lock, commits the move, and T2's current read rejects its create. In schedule two, T2 wins B's lock and commits; T1's current read rejects the move. In neither schedule can two overlapping B rows commit. Also start T3 creating an interval in A while T1 holds A's move lock: T3 waits, T1 commits the move, then T3 current-reads A as free and commits. This is a legal two-transaction outcome. Test move A→B and B→A with the same global lexical lock ordering.
- **Reactivation versus create:** disabled T1 row and new T2 overlapping create race. Exactly one may activate/insert; the loser sees current state and rejects. If their intervals are adjacent, both may succeed. A same-natural-key/same-start insert is rejected even when the incumbent is disabled.
- **Secondary constraints:** concurrent Employee Profiles for two employees with the same country/type/identity overlapping intervals yield one rejection under the identity conflict lock. Concurrent company-wide and employer-specific Salary Component Mappings for the same company/format/component/direction/date yield one rejection under the broader mapping conflict lock. A nonoverlapping identity interval succeeds. Payer conflict tests use different payer codes and verify no code appears in lock names/logs.
- **Parent mutation:** T1 shortens/disables an Employer Profile or Export Format while T2 creates/enables a child. Both operations acquire the shared parent-link lock. One sees current state and rejects if a child would be uncovered; both may commit only when the final active graph remains fully contained.
- **Release and timeout:** force T1 commit and rollback separately; T2 waiting on each lock must acquire it after the matching `after_commit`/`after_rollback` callback releases it. Hold a lock past the proposed 5-second bound; T2 returns a safe lock-timeout conflict, writes nothing, and releases any earlier locks it acquired. Verify callbacks release all locks after partial acquisition errors and exception paths, without manual commit.

### Access, companies and routes

- Exercise every route in the supported route matrix with Company A/Company B users. No WPS role and no Company grant: no data; WPS role without grant: company lists/searches empty and direct reads/writes denied; grant without a WPS role: denied. User with A only: A allowed as role permits, B filtered/denied, and forged B links rejected. Do not assert identical HTTP status/error serialization between v15/v16; assert permission denial/no disclosure.
- Verify WPS role composition is additive but never bypasses Company grant. Under the approved baseline, System Manager alone or combined with a WPS role gets no WPS rows or direct document access; test Data Export's native System Manager shortcut separately and confirm its WPS query is empty. Administrator's native bypass is documented and tested as a framework fact, not a WPS-audited action. WPS-owned privileged actions, if any, record actor; Phase 2 has no production approval operation.
- For the standard Desk document route, `frappe.client.get`, and REST resource GET, authorized company users receive permitted data and restricted fields are omitted. Wrong-company reads are permission-denied; absent names follow framework missing-document behavior. Verify native route outcome separately on each pin; do not normalize by globally overriding framework errors.
- For Desk and REST resource list, `frappe.get_list`, and report-view list route, a WPS read role without Company grant gets empty rows; wrong-company rows are absent. Explicit sensitive permlevel fields in list projection are denied, never returned. `get_value` for a restricted explicit field is denied; a permitted field under an empty Company scope returns no value. Native `search_link` with no select/read grant is denied; with select but no matching company/parent it returns no options; safe labels only.
- For Desk create/save and REST resource POST/PUT, unauthorized `create`/`write` is denied. Config Manager can create/update only within granted companies. Missing PUT target follows native missing behavior; wrong-company and forged parent links fail safely. Attempts by non-sensitive readers to write protected fields fail and do not echo submitted values.
- Report export, print/export, share and import are denied for all WPS roles. No saved WPS reports or WPS bulk UI exist. Verify the core Bulk Update UI is denied for WPS targets before enumeration. Exercise the generic helper with mixed Company A/B caller-supplied names: Configuration Manager A may update A rows; B and missing names fail without disclosure; successful rows can commit while failed rows remain unchanged, and enqueued runs retain the initiating user and the same per-row checks. Workspace visibility changes do not alter any server permission outcome.
- Exercise absent name versus wrong-company existing name and verify neither errors nor timing/content expose sensitive identifiers or cross-company values. Native route response codes/messages may differ by pinned version; record the observed result rather than requiring identical shapes.

### Seeds, upgrade and compatibility

- Fresh install and Phase 1 upgrade each have two successive migrations on v15 and v16. Both paths create the exact seven masters and roles; only existing role fixtures are seeded. Create synthetic-only test records transactionally, then clean them up. No realistic identifiers, accounts, employers or employee profiles are fixtures.
- Through all supported UI/API writes, including Administrator's normal Desk/REST document save, Phase 2 rejects attempts to set `production_formats_enabled=1`, `production_environment=1`, `production_approved=1`, or to enable a non-synthetic format. Selection also rejects production use if stored flags are stale/legacy `1`; synthetic-only records cannot pass the production selector. Trusted direct database calls remain outside the user-facing enforcement boundary, but stale values created that way still cannot open production selection. Repeated migration preserves operator-entered disabled records and never opens any gate.
- Migrate twice after fresh install and twice after upgrade; compare role permissions, field permlevels, DocType count, natural uniqueness, gates, and synthetic fixtures before/after. Reimporting role fixtures does not alter Company User Permissions or grants.
- Record route outcomes, concurrency schedules, exact Frappe/ERPNext/HRMS commits, MariaDB/Python versions and migration results for each pin. Source evidence for framework hooks/serialization is documented above; custom permissions, transaction-lock behavior, routes and install/upgrade outcomes require runtime proof. A successful major does not establish the other major.

## Owner approval

The owner approved implementation with the defaults above. The following questions summarize the scope of that decision.

1. Confirm the practical role/field matrix, additive WPS-role composition/no separation-of-duties in Phase 2, whether System Manager accounts are denied WPS even when combined with a WPS role, whether Payroll Maker may maintain profiles/mappings, whether Finance needs the funding-account Link/value, and whether any role beyond Configuration Manager receives sensitive permlevel access.
2. Confirm jurisdiction policy around cross-border ERP Companies, employer/payer cardinality, concurrent providers/channels, multiple employer registrations, and whether Employer/Provider/Country currency must match with no FX. The schema permits distinct provider/payer scopes but forbids overlap within the same natural scope.
3. Confirm whether an employee may have simultaneous account routes and whether identity-value uniqueness is country-wide across employers. Proposed defaults are one active route and country/type identity uniqueness.
4. Confirm the accepted effective-date basis per country. `payroll_period_end` and `payment_date` are supported; any third basis needs a named owner-defined policy.
5. Confirm global catalog visibility preferences. Proposed default is no general catalog read for operational roles; native `select` lookups may expose safe labels under Company and relationship filters.
6. Confirm one-way format retirement. Proposed default is that an activated/approved version cannot be reactivated; a replacement is a new version linked by `supersedes_format`.

The synthetic-only seed policy is fixed for this phase: no operational or demonstration master data fixtures; only the existing role fixture. Production activation is also fixed outside Phase 2, regardless of manually changed settings. Lock choice is an engineering verification item for the pinned MariaDB stacks, not an owner policy decision.

Later phases own source payroll extraction and coverage, normalized batches, adapter implementation and verified real schemas, file attachment workflows, delivery/provider status, accounting and reconciliation. This design intentionally creates none of those workflows.
