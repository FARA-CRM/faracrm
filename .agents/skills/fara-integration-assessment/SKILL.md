---
name: fara-integration-assessment
description: Assess how an existing system can integrate with or migrate to FARA CRM. Use for capability mapping, integration planning, and migration assessment.
---

# FARA integration assessment

1. Read the supplied system inventory. If it is missing, build one from available source, documentation and schemas. Record evidence, assumptions and unknowns. Keep examples and reports containing client details outside the FARA repository.
2. Check the target FARA version and enabled modules. Find the relevant registered models, relationships, stages, settings, server permissions and APIs before proposing a new model or module. For example, check whether a CRM order can use the existing Sale and its stages.
3. Map each workflow to an existing feature, configuration, integration adapter, custom extension or external service. Record the system of record, identifiers, data flow and acceptance checks. Distinguish features read in source from behavior verified on a running instance.
4. For migration, propose an order for mapping, trial import, reconciliation, pilot, cutover and rollback. Cover repeat imports, duplicates and permissions where relevant. Report unresolved business rules separately.
5. For implementation, use authorized local environments and synthetic data for the first end-to-end check. Follow the repository's deployment documentation. Report what actually worked and the work still required before switching live systems.
