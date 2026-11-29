# InsightIQ: working rules

1. Work one stage at a time. Stop after the stage. Never start the next one.
2. Before each stage: backup (.backups + code zip). Skip only for an empty folder.
3. Before coding: state assumptions. If something is ambiguous or unclear, stop and ask.
4. Minimum code. No features, abstractions or config that the stage did not ask for.
5. Surgical changes. Every changed line must trace to the stage goal. Mention unrelated problems, don't fix them.
6. Every step has a verifiable check. Expected values are computed independently (pandas/SQL outside the app), never by the app's own code.
7. Ask before any rule exception or irreversible action.
8. No commit or push unless asked. The owner pushes to a private repo.
9. Never claim something works, or is better, without a stored measurement. Report real counts.

## Token economy
- Report max 40 lines, short tables.
- Targeted tests mid-stage.
- ONE complete full run (backend, unit, browser) at the end of each stage. Never "73 of 74, then reran the failing one".

## Architecture
Fixed per the brief (section 3). Do not change it without asking.
React 19 + TypeScript + Vite + Tailwind + Recharts | FastAPI (Python 3.12) + Pydantic + SQLAlchemy | SQLite catalog | Docker Compose (container 2 GB / 1 CPU) | pytest, Vitest, Playwright, axe. LLM is optional and its key is server-side only. Product: plain-English data Q&A for small business owners.
