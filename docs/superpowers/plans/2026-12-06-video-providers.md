# Video Providers Implementation Plan

> **For agentic workers:** Work through the tasks in order and verify each against the test environment.

**Goal** Add separately installable MiniMax and Kling integrations to FARA.

**Architecture** FARA registers one history app and two provider apps. One private job model links to standard FARA attachments. Provider adapters implement authentication and task submission and polling.

**Tech stack** DotORM, FastAPI, httpx, Fernet, Mantine and PostgreSQL.

- [x] Verify request contracts with HTTP fixtures and keep live provider calls off the rehearsal network.
- [x] Register app dependencies, models, roles, private routers and a cron job. Add the migration and test the schema on a separate database.
- [x] Add provider forms and shared history using FARA list and attachment components.
- [x] Install both apps on the rehearsal, exercise success and rejection paths, and document startup.
