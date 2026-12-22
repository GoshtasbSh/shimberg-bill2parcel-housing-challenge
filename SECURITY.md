<!-- How to report a security issue in Bill2Parcel and how secrets are handled. -->
<!-- Session V34 wrote it from the challenge template's SECURITY.md (TL-5, 2026-11-22). -->

# Security Policy

## Reporting a vulnerability

If you find a security issue in Bill2Parcel, report it privately; do not open a public issue. Use GitHub's **Private vulnerability reporting**: the "Report a vulnerability" button under the repository's Security tab. `make public-gates` turns it on (with secret scanning and push protection); the repository is public and the button is on.

Include enough detail to reproduce the issue: the command or page, the input, and what happened. We will acknowledge the report and respond as the challenge timeline allows.

## Scope

- The API binds to 127.0.0.1 by default (another address is refused unless login, TLS and an https origin are configured, docs/DEPLOY.md), answers only the hosts `127.0.0.1` and `localhost`, and accepts writes only from an allowed `Origin` or with the header `X-B2P-Client: app` (README, API).
- A language-model key you enter is held in memory for one job and is never stored, printed or logged (README, Disclosure of AI and external services). A report that shows a key reaching a file, a log or a response is in scope.
- The static judged site (`make publish`) serves only published runs; a path that makes it read or ship another file is in scope.

## Handling of secrets

The pre-commit hook in `.githooks/` refuses staged private paths, data files and secrets (gitleaks); CI runs gitleaks and CodeQL, and secret scanning and push protection are on (`make public-gates`). If a credential is ever committed, it must be rotated (invalidated) at once: removing it from history alone is not enough once it has been pushed.
