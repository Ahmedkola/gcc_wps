# Progress

## Phase 4 — ADCB PROCASH synthetic SIF implemented

The owner selected ADCB PROCASH as the first UAE channel. The app can generate the September 2026 EDR/SCR variant and the EDR/EVP/SCR variant through the existing maker/approver flow on test sites. It uses effective-dated employee routing, the linked employer Bank Account IBAN, version-specific component mappings, exact AED cents and reconciled SCR totals. Artifacts are private. The UAE generation timestamp determines the filename. A same-second filename collision fails safely, and retries verify the existing bytes. [Setup and acceptance notes](ADCB_PROCASH.md)

The ADCB suite passed on both Phase 3 fresh test sites after migration. It checks exact SIF bytes for both variants, filename collisions, same-minute revisions with identical bytes, rollback and retry, stale funding details, withheld and fractional leave cases, private HTTP downloads, blocked file aliases and the closed production gate. The Phase 3 synthetic suite and native payroll submission smoke passed on both sites. The Phase 2 integrity and route suites passed on both migrated Phase 2 fresh sites.

```sh
# From each matching v15 or v16 bench using its corresponding synthetic site.
bench --site "$phase3_fresh_site" migrate
bench --site "$phase3_fresh_site" execute gcc_wps.tests.phase_4.run
bench --site "$phase3_fresh_site" execute gcc_wps.tests.phase_3.run
bench --site "$phase3_fresh_site" execute gcc_wps.tests.phase_3_native.run
bench --site "$phase2_fresh_site" migrate
bench --site "$phase2_fresh_site" execute gcc_wps.tests.phase_2.run_integrity
bench --site "$phase2_fresh_site" execute gcc_wps.tests.phase_2.run_routes
```

Production remains closed. ADCB acceptance evidence for the enrolled channel, confirmation of byte and routing conventions, and approved payable and roster policies are pending. Emirates Islamic remains a specification baseline.

## Phase 3 — Batch preparation and synthetic artifacts approved

The owner accepted Phase 2 and approved Phase 3 after independent verification on both supported major versions. Phase 3 adds the native **Prepare WPS Batch** action on submitted Payroll Entry and app-owned WPS Batch and WPS Batch Line DocTypes. Payroll Entry continues to use its installed controller.

- Expected coverage comes from the recorded Payroll Entry employee rows. The extractor compares linked and overlapping same-company slips, preserves submitted amounts and pay-day facts, and records missing, draft, cancelled, duplicate, withheld, zero and wrong-scope cases. Effective employer, employee, channel, format and component mapping inputs feed the revision snapshot. A disabled format may be inspected as an unresolved draft configuration.
- Preparation requires a WPS Payroll Maker. Approval and generation require a WPS Payroll Approver who did not prepare the revision. Operations check explicit Company grants and applicable native payroll permissions. Approval submits the revision and records its input digest. Native submitted-document attachment protection guards the artifact before Frappe touches the file. A changed input, including payment date, requires explicitly naming the latest batch to supersede. A concurrent MariaDB snapshot conflict on a POST can retry once in a fresh transaction, including authorization checks.
- Business payable is unresolved. Net, rounded net and an observable native Bank/Cash Entry payable-row candidate are separate values. Voucher candidates require native Journal Entry read access. An absent, restricted or ambiguous candidate has no amount. A candidate does not allocate payment or establish the payable amount.
- The one registered JSON adapter is a synthetic fixture with a dedicated site allowlist, process/site opt-in, synthetic configuration and reserved fixture source names. It requires exact three-decimal representation, equal net and rounded amounts, mapped components that reconcile to the submitted totals, and agreement with any observed voucher candidate. It writes zero for withheld and calculated-zero fixture rows. These fixture semantics carry no jurisdiction or provider approval. Production selection remains closed.
- Fixture generation records the bytes' SHA-256 digest, size, row count and total on the revision, with a private File owned by the system account and attached to the restricted batch. A retry checks the bytes and metadata. Dispatch and payment remain independent. The suite tests native resource reads, direct writes, restricted child routes, private downloads, duplicate attachments blocked file deletion and revoked Company grants.
- The production review needs an owner-approved payable and voucher matching policy, employer assignment for mixed-employer Payroll Entries, and treatment of off-cycle slips, withholding release and required zero-pay reasons. Keep production exports disabled until those rules are explicit. Current preparation reports overlapping same-employee slips and incomplete employer coverage for review. Tests seed isolated synthetic records directly to exercise source scenarios, including combinations native HRMS normally prevents. The suite uses in-process HTTP through Frappe's WSGI application. Large-run load testing and external provider validation remain outside the verification performed.

| Major | Frappe | ERPNext | HRMS | Runtime |
| --- | --- | --- | --- | --- |
| v15 | `ca31a75b8167ebee39522e189c6e44015534a615` | `208e9fd2b8e773413d5ff00c86dc39283496d8f7` | `cfb4a2a526bec9c09a9c7bba243f70329d219cd0` | Python 3.12.16, MariaDB 11.8.6 |
| v16 | `1e59ebb8121933131de8bea83d58e8e6c80ac43b` | `d22758970c61af330a666f1e2720eb8ed78750c4` | `1b2d7e034e0de8e30a9e513541d7741710587ad5` | Python 3.14.10, MariaDB 11.8.6 |

Both Payroll Entry and Salary Slip controller and schema pairs were reviewed at those pins. Both stacks link slips to Payroll Entry, store withholding on the slip, and distinguish net, rounded pay and Bank/Cash Entry inputs. The v16 slip also has employer contribution detail rows. GCC WPS verification used the shared, uncommitted working tree over `c27adcd`.

```sh
cd /home/ahmed/gcc-wps-v15-bench
bench --site gcc-wps-v15-test.localhost migrate
bench --site gcc-wps-v15-test.localhost migrate
bench --site gcc-wps-v15-test.localhost execute gcc_wps.tests.phase_3.run
bench --site gcc-wps-v15-test.localhost execute gcc_wps.tests.phase_2.run_integrity
bench --site gcc-wps-v15-test.localhost execute gcc_wps.tests.phase_2.run_routes

cd /home/ahmed/frappe-bench
bench --site pdc-v16-test.localhost migrate
bench --site pdc-v16-test.localhost migrate
bench --site pdc-v16-test.localhost execute gcc_wps.tests.phase_3.run
bench --site pdc-v16-test.localhost execute gcc_wps.tests.phase_2.run_integrity
bench --site pdc-v16-test.localhost execute gcc_wps.tests.phase_2.run_routes
```

Both upgrade sites completed two migrations and passed the focused Phase 3 suite plus the Phase 2 integrity and route regressions. Both new sites completed fresh installation, two consecutive migrations and the focused Phase 3 suite. The final native attachment-protection schema was also migrated twice on all four sites.

Fresh installs used separate databases on an isolated MariaDB socket. Run the fresh-site commands from the corresponding bench, with `site` set to `gcc-wps-phase3-v15-fresh.localhost` or `gcc-wps-phase3-v16-fresh.localhost`. Set `test_db_socket`, `test_db_admin` and `test_db_auth` for the isolated database's local authentication. The suite opts in to the fixture only in its WSGI process.

```sh
bench new-site "$site" --db-socket "$test_db_socket" \
  --db-root-username "$test_db_admin" --db-root-password "$test_db_auth" \
  --admin-password "$(openssl rand -hex 24)" \
  --install-app erpnext --install-app hrms --install-app gcc_wps
bench --site "$site" migrate
bench --site "$site" migrate
bench --site "$site" execute gcc_wps.tests.phase_3.run
```

### Independent QA corrections

- For a submitted Salary Slip, current HRMS status controls withholding. The pinned HRMS release and reversal helper updates the status while keeping its withholding and cycle links. Both links are retained in the restricted snapshot. The route suite exercises hold, release, stale preparation, reversal and draft/cancelled ineligibility on both majors.
- The native Desk prompt lists scoped formats by code, version and status, including clearly marked disabled drafts for diagnostics. The endpoint verifies maker role, explicit Company grants, native Payroll Entry read permission and the employer/provider/channel/currency/date relationships used during preparation. Payment-date formats require an explicit date, while period-end formats use the Payroll Entry end date. Preparation revalidates the selected format.
- T3 browser verified the prompt on both Phase 3 fresh sites, logged in as synthetic Payroll Makers. A format was selected by label and the prepared batch opened from Payroll Entry. The Desk smoke used seeded payroll rows to keep the browser fixtures reproducible. The separate native submission smoke created and submitted a Payroll Entry and one Salary Slip on each fresh site through ordinary ERPNext and HRMS document methods. It supplies the v16 Holiday List Assignment and Payable account type and suppresses HRMS's internal transaction commits so the test can roll back. An early upstream test bootstrap held locks during rollback on the v16 fresh site. Its committed synthetic rows and the temporary Desk fixtures were removed before the final verification. The bootstrap left the isolated v16 site at two decimal places for float and currency precision and with Banker’s Rounding. The final smoke uses a separate, transactional setup.

```sh
# From each matching bench, with the corresponding sanctioned test site.
bench --site "$site" execute gcc_wps.tests.phase_3.run
bench --site "$site" execute gcc_wps.tests.phase_2.run_routes
bench --site "$fresh_site" execute gcc_wps.tests.phase_3_native.run
bench --site "$fresh_site" execute gcc_wps.tests.phase_3.run
# Desk on the isolated fresh sites. v15 needed a local Frappe bundle build.
bench build --app frappe
bench --site "$fresh_site" serve --port "$port" --noreload
```

The independent testing agent reran the Phase 3 synthetic suite and native HRMS submission smoke on both Phase 3 fresh sites. Both passed on v15 and v16. The Phase 2 integrity and route suites also passed on both approved upgrade sites. Read-only verification after testing found no synthetic masters, payroll records, batches, users or artifacts on either fresh site. Production settings remained off and the production selector returned no format. This evidence supports acceptance of the Phase 3 synthetic scope. Production payable policy and provider verification remain open.

## Phase 2 — Master data and access control

The owner approved implementation of the [Phase 2 design defaults](PHASE_2_DESIGN.md). The app adds exactly seven WPS masters with native role and field permissions, explicit Company grants, effective-date and relationship checks, and a closed production selector. Fresh installations seed only the existing five roles and closed WPS Settings defaults.

| Path | v15 site | v16 site | Outcome |
| --- | --- | --- | --- |
| Phase 1 upgrade | `gcc-wps-v15-test.localhost` | `pdc-v16-test.localhost` | Two consecutive migrations passed. The preservation test migrated twice more with a synthetic disabled draft and Company grant and verified both remained intact. |
| Fresh install | `gcc-wps-phase2-v15-fresh.localhost` | `gcc-wps-phase2-v16-fresh.localhost` | Installation and two consecutive migrations passed on separate test databases. Both sites had seven masters, zero business-master rows, and three zero-valued WPS Settings switches. The final schema adds an index for format successor lookups. |

- Integrity tests passed on both major versions for string identifiers, interval endpoints, cross-company and currency checks, historical employment bounds, company-owned funding accounts, format retirement, and stale production flags.
- Native REST, Desk, Link, Report Builder, Data Export, and bulk tests passed on both major versions. The route suite covered Company isolation and restricted fields, including read-capable accounts without a grant and System Manager accounts. The queued bulk test captured the dispatch and ran Frappe's worker entry point with the initiating user. Live Redis delivery and automatic worker retry remain untested.
- MariaDB concurrency tests used independent connections and barriers. They covered overlapping and adjacent intervals, stale snapshots, scope moves, reactivation, secondary identity and mapping conflicts, parent changes, rollback, and partial lock timeouts. With MariaDB 11.8 snapshot isolation enabled, a waiting locking read can return engine error 1020. WPS returns a retryable conflict. Fresh retries reject overlap and allow an otherwise valid adjacent interval.

Independent verification passed all four suites and the Phase 1 Desk smoke checks on both fresh sites. Commands ran from the corresponding benches with the exact version pins in the Phase 1 table below. The isolated fresh-site command omits credentials.

```sh
bench new-site <fresh-site> --db-socket <isolated-socket> --install-app gcc_wps
bench --site <site> migrate
bench --site <site> migrate
bench --site <site> execute gcc_wps.tests.phase_2.run_integrity
bench --site <site> execute gcc_wps.tests.phase_2.run_routes
bench --site <site> execute gcc_wps.tests.phase_2_concurrency.run
bench --site <site> execute gcc_wps.tests.phase_2.run_migration_preservation
```

## Phase 1 — Foundation complete

- Scaffolded `gcc_wps` 0.1.0 with native Frappe, ERPNext and HRMS dependencies, the GCC Wage Protection System module, workspace, five Desk roles and a role-restricted WPS Guide. The guide also gives WPS users a permitted page in the module on v15. Payroll and accounting shortcuts inherit standard DocType permissions. This phase ships workspace metadata and no payroll or banking records.
- Installed HRMS and GCC WPS on the approved existing v16 test site. Restored the bench's configured Redis cache and queue after the initial HRMS setup failed, then completed installation through the standard dependency install path.
- Provisioned an isolated v15 bench, with its own MariaDB and Redis instances. The local test services are transient user services. The v15 installer warned that MariaDB 11.8 exceeds its tested range. The Phase 1 checks passed on that engine.
- Both sites completed installation and two successive migrations after the final workspace and Guide changes. Server-side Desk smoke checks verified all five individual WPS roles, workspace exclusion for a user without WPS roles, Guide access, and filtering of payroll and accounting shortcuts by existing DocType permissions. Synthetic test users were rolled back. Payroll engine, adapters and settlement remain later-phase milestones.

| Test site | Frappe | ERPNext | HRMS | Runtime |
| --- | --- | --- | --- | --- |
| Existing v16 test site | 16.68.0 `1e59ebb8` | 16.64.0 `d22758970c` | 16.60.0 `1b2d7e0` | Python 3.14.10, MariaDB 11.8.6 |
| Isolated v15 test site | 15.133.1 `ca31a75` | 15.129.5 `208e9fd` | 15.64.15 `cfb4a2a` | Python 3.12.16, MariaDB 11.8.6 |

The Phase 1 source is published on GitHub. Release packaging and publisher and licence review remain open. [Development plan](PLAN.md) · [Design decisions](DECISIONS.md)

## Phase 0 — Research complete

- Inspected bench version, app checkouts, existing site metadata and the requested site lookup using read-only operations. Reviewed installed v16 payroll, employee, company and accounting sources and checked pinned upstream v15 source for key interfaces. [Bench review](BENCH_REVIEW.md)
- Researched all six jurisdictions using regulator, operator and provider guidance and recorded technical baselines, conflicts and missing inputs. [Specification register](../specs/README.md)
- Documented proposed DocTypes, permissions, payroll and settlement boundaries, requirements and phase-by-phase acceptance. [Architecture](ARCHITECTURE.md) · [Requirements](REQUIREMENTS.md) · [Development plan](PLAN.md) · [Decisions](DECISIONS.md)
- Phase 0 verification covers documentation, source observations and environment discovery. The requested `pwd` site was not visible to this bench. Independent v15 and v16 app tests are pending implementation and confirmed test environments. No app scaffold, database writes, site installs, core changes or production format activation occurred.

The owner confirmed the existing v16 test site and authorized restarting its dedicated database. Bench connectivity was verified, and Phase 1 was approved after site discovery.
