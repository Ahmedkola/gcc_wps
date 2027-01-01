# Progress

## Phase 1 — Foundation complete, Phase 2 approval pending

- Scaffolded `gcc_wps` 0.1.0 with native Frappe, ERPNext and HRMS dependencies, the GCC Wage Protection System module, workspace, five Desk roles and a role-restricted WPS Guide. The guide also gives WPS users a permitted page in the module on v15. Payroll and accounting shortcuts inherit standard DocType permissions. This phase ships workspace metadata and no payroll or banking records.
- Installed HRMS and GCC WPS on the approved existing v16 test site. Restored the bench's configured Redis cache and queue after the initial HRMS setup failed, then completed installation through the standard dependency install path.
- Provisioned an isolated v15 bench, with its own MariaDB and Redis instances. The local test services are transient user services. The v15 installer warned that MariaDB 11.8 exceeds its tested range. The Phase 1 checks passed on that engine.
- Both sites completed installation and two successive migrations after the final workspace and Guide changes. Server-side Desk smoke checks verified all five individual WPS roles, workspace exclusion for a user without WPS roles, Guide access, and filtering of payroll and accounting shortcuts by existing DocType permissions. Synthetic test users were rolled back. Payroll engine, adapters and settlement remain later-phase milestones.

| Test site | Frappe | ERPNext | HRMS | Runtime |
| --- | --- | --- | --- | --- |
| Existing v16 test site | 16.68.0 `1e59ebb8` | 16.64.0 `d22758970c` | 16.60.0 `1b2d7e0` | Python 3.14.10, MariaDB 11.8.6 |
| Isolated v15 test site | 15.133.1 `ca31a75` | 15.129.5 `208e9fd` | 15.64.15 `cfb4a2a` | Python 3.12.16, MariaDB 11.8.6 |

Phase 2 is awaiting user approval. The source is published on GitHub. Release packaging and publisher and licence review remain open. [Development plan](PLAN.md) · [Design decisions](DECISIONS.md)

## Phase 0 — Research complete

- Inspected bench version, app checkouts, existing site metadata and the requested site lookup using read-only operations. Reviewed installed v16 payroll, employee, company and accounting sources and checked pinned upstream v15 source for key interfaces. [Bench review](BENCH_REVIEW.md)
- Researched all six jurisdictions using regulator, operator and provider guidance and recorded technical baselines, conflicts and missing inputs. [Specification register](../specs/README.md)
- Documented proposed DocTypes, permissions, payroll and settlement boundaries, requirements and phase-by-phase acceptance. [Architecture](ARCHITECTURE.md) · [Requirements](REQUIREMENTS.md) · [Development plan](PLAN.md) · [Decisions](DECISIONS.md)
- Phase 0 verification covers documentation, source observations and environment discovery. The requested `pwd` site was not visible to this bench. Independent v15 and v16 app tests are pending implementation and confirmed test environments. No app scaffold, database writes, site installs, core changes or production format activation occurred.

The owner confirmed the existing v16 test site and authorized restarting its dedicated database. Bench connectivity was verified, and Phase 1 was approved after site discovery.
