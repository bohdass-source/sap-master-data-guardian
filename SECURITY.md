# Security policy

This is a portfolio project without a support contract. Version 0.1.x receives fixes on a best-effort basis.

## Reporting a vulnerability

Please use **Security → Report a vulnerability** in the GitHub repository (private vulnerability reporting). Do not open a public issue
and do not include real personal data or real SAP extracts. Describe the affected version, the steps to reproduce and the impact.

## Before you run it with anything but synthetic data

- Read [docs/security.md](docs/security.md) and [docs/privacy.md](docs/privacy.md).
- Set `ENVIRONMENT=production`. The application then refuses demo users, weak secrets and cookies without the `Secure` flag.
- Put it behind HTTPS and restrict network access. The Compose file binds to `127.0.0.1` only.

No external security audit and no penetration test has been carried out.
