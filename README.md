# Agentic coding demo

## Description

Uses agentic coding to create a scalable, Kubernetes-ready web application that implements domain logic - in this case, character-creation rules for TTRPG rulesets such as Basic Fantasy RPG and B/X Dungeons & Dragons.

Documents the prompts used and decisions taken to produce this app, and documents the optimised prompt to recreate this app - see `PROMPTS.md`.

See `APP-README.md` for documentation of app functionality.

This app was generated using Google Gemini Helium and Hydrogen models; however, the prompt uses no specialised skills or features, and as such should be usable with any coding agent.

## CI and published artifacts

The GitHub Actions workflow runs the test suite and validates the Helm chart on
pull requests to `main`. Pushes to `main` publish the Docker image to
`ghcr.io/mliermann/agentic-app-demo` and the chart to
`oci://ghcr.io/mliermann/charts/bfrpg-folio`.

Pushing a version tag such as `v1.2.0` publishes versioned image and chart
packages and creates a GitHub release with the packaged chart attached. Install
a released chart with:

```sh
helm install bfrpg oci://ghcr.io/mliermann/charts/bfrpg-folio --version 1.2.0
```
