# Requirements and workflow

## Roles

- Placement administrator: manages batches, departments, student import consolidation and invitations, companies, drives, final candidate lists, attendance, reports, and audit history.
- Department coordinator: accesses only assigned departments/batches; uploads onboarding spreadsheets; verifies academic profile details; selects candidates and reviews company shortlists for assigned work.
- Student: uses the web portal to change initial credentials, complete a profile, view verification and drive status, and submit attendance.

Class advisors are not users. Account invitation state is independent from academic verification state. AI suggestions are advisory; mandatory eligibility is deterministic and final selections require human review.

## End-to-end workflow

1. Coordinator uploads department email workbook; API parses it and reports valid, invalid, and duplicate rows for review.
2. Administrator consolidates department submissions and explicitly approves records before issuing individual invitations. Temporary credentials are hashed and invitation expiry is enforced.
3. Student signs in, changes temporary password, completes/saves a profile, and submits it for department academic verification.
4. Coordinator approves, rejects, or requests corrections with remarks.
5. Administrator creates companies/drives and configures either all-eligible filtering or department quotas.
6. Coordinators manually select candidates or review skill-ranked suggestions; administrator reviews submissions and consolidates the final list.
7. Coordinator uploads a company shortlist. Exact register number/email matching precedes contextual fuzzy name suggestions. Ambiguous/unmatched rows remain in review.
8. Administrator opens a short-lived QR attendance session; logged-in students submit attendance, with a manual fallback for demonstrations.

## Fixed constraints

Use one shared PostgreSQL database and modular monolithic FastAPI API. Student and desktop clients never connect directly to the database. No campus Wi-Fi verification is assumed. No paid API is mandatory. QR attendance is not proof of physical presence.
