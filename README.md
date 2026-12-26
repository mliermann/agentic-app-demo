# Basic Fantasy Folio — Agentic Coding Demo

## Description

Basic Fantasy Folio is a scalable, Kubernetes-ready web application and JSON REST API implementing complex tabletop roleplaying game (TTRPG) business rules and logic—specifically character generation, multi-class supplements, B/X race-as-class rules, level-scaled magic items, human and humanoid encounters, slot encumbrance, retainers, and stronghold followers for **Basic Fantasy RPG** and **B/X Dungeons & Dragons**.

The application is built entirely with Python 3.11+ standard library modules (`dependencies = []`), runs a server-rendered zero-JavaScript web UI via HTTP GET and `POST-Redirect-GET` `303` forms with `?sid=` query sessions, features a pure-Python vector PDF 1.4 canvas engine, and supports multi-replica Kubernetes deployments.

---

## Documentation

All project documentation is located in the [`docs/`](docs/) subdirectory:

- **[Agent Handover Guide (`AGENT-HANDOVER.md`)](AGENT-HANDOVER.md)** — Complete technical handover for continuing development: current state snapshot, architectural invariants, core subsystems, data models, HTTP/REST surface, plugin inventory, known caveats, and refactoring opportunities.
- **[Application Guide (`docs/APP-README.md`)](docs/APP-README.md)** — Comprehensive documentation of features, web interface views, JSON REST API endpoints, multi-backend storage (`json` vs. `sqlite`), Prometheus metrics, and test suite execution.
- **[Prompts & Design Decisions (`docs/PROMPTS.md`)](docs/PROMPTS.md)** — Chronological record of prompts used to build this project (#1–#21), core architectural decisions, a decisions retrospective on rules/extensibility challenges, and the optimal agentic prompt blueprint.
- **[Product Roadmap (`docs/ROADMAP.md`)](docs/ROADMAP.md)** — Research findings across Basic Fantasy downloads and OSR variants, architectural audit, and implementation roadmap (Milestones v1.3 through v2.0).
- **[Developer Diary (`docs/DEV_DIARY.md`)](docs/DEV_DIARY.md)** — Architectural trade-offs, mathematical invariants, zero-JS HTML/form patterns, and design decisions behind Milestones 1.3 and 1.4 (`ADR-0001`–`ADR-0002`).
- **[Plugin Architecture (`docs/PLUGIN_ARCHITECTURE.md`)](docs/PLUGIN_ARCHITECTURE.md)** — Authoring guide, schema definitions, and runtime loading mechanics for declarative JSON plugin bundles and Python hooks.
- **[Postmortem & Case Study (`docs/POSTMORTEM.md`)](docs/POSTMORTEM.md)** — Retrospective analysis of the agentic development process implementing text-documented rules and logic, detailing what went well and what did not, establishing best practices for agentic application engineering.
- **[ADR 0001: Milestone 1.4 Plan (`docs/ADR-0001-milestone-1.4-supplements-and-funnel-play.md`)](docs/ADR-0001-milestone-1.4-supplements-and-funnel-play.md)** — Architectural decision record planning Milestone 1.4 (Level-0 funnel play, quasi-classes, cantrips, point-buy, gold shop, and monster-as-PC schema).
- **[ADR 0002: Quasi-Classes (`docs/ADR-0002-pr-2.2-quasi-classes.md`)](docs/ADR-0002-pr-2.2-quasi-classes.md)** — Approved/implemented design for declarative quasi-class overlays (`quasi_classes/*.json`), flat `xp_surcharge_pct`, and read-only `/extensions` discovery.
- **[ADR 0003: Secondary Skills & Cantrips (`docs/ADR-0003-pr-2.3-mechanical-backgrounds-and-cantrips.md`)](docs/ADR-0003-pr-2.3-mechanical-backgrounds-and-cantrips.md)** — Approved/implemented design for opt-in secondary skills badges and 0-level cantrips/orisons (`char["cantrips_known"]`).
- **[Summary: Illusionist & Expanded Spells (`docs/SUMMARY-illusionist-and-expanded-spells.md`)](docs/SUMMARY-illusionist-and-expanded-spells.md)** — Summary of the Illusionist supplement bundle and initial Druid/Necromancer spell expansions (plus post-alignment notes).

---

## Quick Start & Local Development

Run the server locally on port `3000`:

```sh
python3 server.py --host 0.0.0.0 --port 3000
```

Run the complete zero-dependency test suite:

```sh
python3 -m unittest discover -s tests -v
```

---

## CI and Published Artifacts

The GitHub Actions workflow (`.github/workflows/build-and-publish.yml`) runs the test suite and validates the Helm chart on pull requests to `main`. Pushes to `main` publish the Docker image to `ghcr.io/mliermann/bfrpg-folio` and the chart to `oci://ghcr.io/mliermann/charts/bfrpg-folio`.

Pushing a version tag such as `v1.3.0` publishes versioned image and chart packages and creates a GitHub release with the packaged chart attached. Install a released chart with:

```sh
helm install bfrpg oci://ghcr.io/mliermann/charts/bfrpg-folio --version 1.3.0
```
