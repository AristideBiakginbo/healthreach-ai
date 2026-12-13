# Security policy

## Scope and sensitive information

HealthReach AI is an early-stage decision-support foundation. It has no
authentication, authorization, clinical workflow, or production data controls.
Do not submit patient records, protected health information, credentials, or
other confidential data to this application or repository.

Local configuration belongs in an ignored `.env` file. Use `.env.example` for
non-secret setting names and safe local defaults only. Never commit secrets,
private keys, or credentials.

## Reporting a vulnerability

Do not open a public issue containing exploit details or sensitive information.
Contact the repository maintainers privately through the security reporting
mechanism configured for the GitHub repository. Include a concise description,
impact, and safe reproduction details. No private reporting channel is
configured in this Phase 1 scaffold yet.

## Current limitations

The `/api/health` endpoint is a process liveness check only. It is not a
security control or a readiness check for external systems. The application is
not intended for deployment with sensitive or clinical data.
