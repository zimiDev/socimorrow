# Security

## Supported versions

| Version | Security fixes |
| --- | --- |
| 1.x | Yes |
| 0.x | No; upgrade to 1.x |

## Reporting a vulnerability

Report privately to the repository maintainer using GitHub private vulnerability reporting
(Security tab, "Report a vulnerability") if it is available. If it is not, open an issue that asks
for a private contact and gives no details. Do not post secrets, private documents or exploit
steps in public issues.

Include the version or commit, how the server was run (`serve.py`, Docker or `run.py`), the steps
to reproduce and the impact. There is no guaranteed response time and no bug bounty.

## Scope

In scope: this repository's backend, frontend, Docker files and default configuration, for example
bypassing the login or Host/Origin checks, leaking provider keys, reading or writing files outside
the data directories, running code, or exceeding configured budgets.

Out of scope: anything that requires the operator login or control of the server environment and
gives no more than they already grant; denial of service by the authenticated operator; the
realism of simulation results; vulnerabilities in third-party services; an instance deliberately
run without a login on a network.

## Security model

SociMorrow is designed for **one trusted operator**. It is **not multi-tenant**: the single shared
login gives access to all data, and workspaces are not a security boundary. Use it on loopback, or
set operator credentials behind an HTTPS reverse proxy. See the
[threat model, audit and hardening guide](docs/security/audit-v1.md).

The public static sandbox needs no credentials, sends no documents and does not call the backend.
