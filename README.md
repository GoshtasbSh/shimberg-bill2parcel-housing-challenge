<!-- Explains what Bill2Parcel is, how to start it, and how it uses AI and outside services. -->
<!-- Session 00 made this file. It holds no product logic. -->

# Bill2Parcel

Bill2Parcel is an open-source tool that turns a state housing bill into development rules, each tied to a verbatim quote and clause of the bill, and tests those rules on Florida parcels. A statewide view shows what a bill could change across the state, and a parcel view gives the audit trail for any single lot. A person approves every rule before it is used.

## Quick start

```sh
make setup   # installs Python and Node dependencies and the Chromium browser for tests
make test    # runs the engine, api, app and end-to-end tests
```

## Make targets

| Target | What it does |
| --- | --- |
| `make setup` | Checks Node 22, installs dependencies and Playwright Chromium. If the shell's node is older than 22.22.2, make uses the newest Node 22 installed with nvm by itself (no `nvm use 22` needed, the nvm default is left alone) |
| `make test` | Runs all smoke tests |
| `make guard` | Fails if a forbidden path (private plans, secrets, data files) is tracked |
| `make public-gates` | Turns on GitHub secret scanning and push protection after the repository is made public |

## Disclosure of AI and external services

- Model endpoint: every language model call goes to UF NaviGator (`https://api.ai.it.ufl.edu/v1`, OpenAI-compatible chat), by project decision (2026-10-13); the compiler refuses any other base URL, and no Anthropic or other model endpoint is used. The model is `llama-3.3-70b-instruct`, which the UF NaviGator models page (https://docs.ai.it.ufl.edu/docs/navigator_models/) lists as a LOCAL model deployed on HiPerGator, UF's supercomputer. Three environment variables set the call, `B2P_LLM_BASE_URL`, `B2P_LLM_API_KEY` and `B2P_LLM_MODEL`; real values live in `.env`, which is never committed; `.env.example` lists the names only.
- Role of the model: it only proposes rules together with verbatim quotes from the bill, and a human approves each rule. The model never computes a number or a result.
- Tests: tests use a fake provider replaying recorded UF NaviGator answers (plus 4 hand-planted test answers), so they need no key and make no network calls to a model.
- External services: GitHub Actions, Dependabot, CodeQL once the repository is public, the UF NaviGator endpoint (the only model endpoint), and public data sources that scripts will fetch in later sessions.
- Fonts: Albert Sans and JetBrains Mono are bundled with the app through the @fontsource packages, so no Google Fonts call or other font request is made at runtime.
- AI coding assistants: Claude Code was used to write code in this repository, under human review.

## Security

- The repository is private for now.
- A pre-commit hook in `.githooks/` refuses staged private paths and data files and runs gitleaks on staged changes. Enable it with `git config core.hooksPath .githooks`.
- When the repository becomes public, CodeQL runs in CI, and `make public-gates` turns on GitHub secret scanning and push protection.

## License

Apache-2.0, see `LICENSE`.
