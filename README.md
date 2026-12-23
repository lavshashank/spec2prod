# Spec2Prod

Give it a provider's PDF API spec. It reads the spec, writes a Python client, runs UAT cases against a mock provider, fixes what fails, fills in the provider's sign-off checklist and opens a pull request. You approve three times: after Read, Prove and Ship.

Each integration also has a Policies section: the laws and regulator's rules that apply, and whether the spec mentions them. The Indian list is in `spec2prod/rulebook.py` and needs no AI. With an AI provider connected, the agent checks each rule against the spec and looks for more, in any country. It is a starting list, not legal advice.

![Spec2Prod](brand/preview.png)

**Live:** https://spec2prod.fly.dev (sign in with GitHub) · **Team:** Caffeine Coders · **Event:** UNTHOUGHT Buildathon by Gigzo, Agentic AI for Business

## See it work in five minutes

1. Open the live site, or run it on your Mac as shown below.
2. Start an integration with **Sample Bureau 2.4**. No AI key is needed for the samples.
3. Read: the agent finds two places where the spec contradicts itself or is unclear, and asks. Approve its suggestions.
4. Test: the first run has failures. The agent finds the rule in the spec, corrects the client and runs every case again until they pass.
5. Prove and Ship: approve the filled sign-off checklist and the drafted go-live request. Nothing is sent without you.
6. Run it again with **Upload new version** to see what a changed spec breaks, or with the bill payment sample to see a second provider.

## How it works

| Stage | What happens | Main code |
| --- | --- | --- |
| Read | PDF to a checked API model, every item with its page. Gaps become questions. | `claude.py`, `offline.py`, `model.py` |
| Build | Python client with UAT and production settings, sign-in, retries and masked logs | `codegen.py`, `templates/` |
| Test | UAT cases against a mock provider, in a sandbox. The agent reads failures and corrects the client. | `mock_provider.py`, `sandbox.py`, `pipeline.py` |
| Integrate | Optional. The agent connects the client inside your own repo. | `product.py` |
| Prove | The provider's checklist, filled with evidence, and the policies that apply | `prove.py`, `policies.py`, `rulebook.py` |
| Ship | Go-live runbook, drafted email to the provider, pull request | `pipeline.py`, `messages.py`, `github.py` |

The Python files are in `spec2prod/`. The dashboard and home page are in `web/` (Next.js). Data is in SQLite.

## Built before and during the Buildathon

- **Before 22 December 2026:** the idea, the Round 1 deck and a written build plan. No code in this repo is from before that.
- **From the night of 22 December (IST):** all the code, the fictional specs, the design and the live site. The work was not under git while it was being built, so the history starts with one commit of the finished state.
- **Built with:** Claude Code wrote the code under Lav's direction. Open source libraries are listed in `pyproject.toml` and `web/package.json`.

## What has and has not been proven

- **Run end to end:** both samples, with the offline engine, which uses fixed rules and no AI. `uv run pytest` runs 23 tests.

| Sample, offline engine | First run | After the agent's fix |
| --- | --- | --- |
| Sample Bureau 2.4 | 4 of 14 cases pass | 14 of 14, one fix |
| Sample Bureau 2.4 again | 14 of 14, the fix was remembered | |
| Sample Bureau 2.5 as a new version | 15 of 15. Lists 7 changes, 4 of which can break the client | |
| Sample BillPay 1.1 | 8 of 10 | 10 of 10, one fix |

- **Tested only with stand-ins so far:** the AI providers, changing an imported repo and opening its pull request, email, Slack, and web search for policies.
- **Not built yet:** the Mac and Windows installers. The build files are in `packaging/`.
- All specs, hosts, IDs and people in this repo are made up. A pass means the client satisfies the mock, not a real provider.

## Run it on a Mac

Needs [uv](https://docs.astral.sh/uv/), Node 22 and Apple's command line tools.

```
cd web && npm ci && npm run build && cd ..
uv run spec2prod
```

The dashboard opens at http://localhost:8321/app/. Start with one of the two sample specs. Both are fictional.

## Two engines

| | AI provider | Offline |
| --- | --- | --- |
| Reads | Any provider spec | Specs laid out like the samples |
| Fixes failed tests by | Reading the logs and spec, then patching | Matching error text to fixed patterns |
| Chat | Open questions | Error codes, fields, status |

The offline engine uses no AI, and the dashboard always shows which engine is running. Choose the AI in Connections: Claude, Gemini, OpenAI, OpenRouter, Groq, or any service that follows the OpenAI chat format, including a model on your own computer. Your own link works in the local version only. The model must support tool calling, which is checked before the switch. Claude receives the PDF itself; the others receive its text, so tables may read less well.

Claude can also be set up before starting:

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

An `ant auth login` sign-in is used when `SPEC2PROD_USE_ANT=1` is set. The default model, Claude Opus 5.6, needs 30-day data retention on your Claude account.

## Work inside your own product

Choose **Import from GitHub**, pick a repo, say what you need and add the provider's PDF. After the client passes its UAT cases, the agent copies your repo, finds where the integration belongs, connects it, writes tests in your style and opens a pull request. This needs an AI provider.

- **Hands-off** runs use the agent's suggested answers and go straight to the pull request, which lists them to confirm. Emails to the provider stay as drafts.
- Files that usually hold secrets (`.env`, keys, credential files) are never copied. Workflow and lock files are never changed.
- Python products get the tested client unchanged. For other languages the agent rewrites it, and that version has not been through the UAT cases.
- Spec2Prod does not run your product or its tests. Your own checks run on the pull request.
- The finished run shows whether the pull request is open, merged or closed, and its checks. If a check fails, **Let the agent fix them** sends it the logs and updates the same pull request.
- To change something afterwards, ask in chat or in the **Your product** tab. The same pull request is updated. The copy of your repo is deleted once the pull request opens, but the changed lines stay in the run until you delete it.

## When a provider changes its spec

Open a tested integration and choose **Upload new version**. Spec2Prod reads the new PDF, lists what changed and marks what can break the current client. It keeps earlier answers and field rules only where the spec behind them has not changed, writes the client again, runs every case again and shows the code differences. The earlier version stays as it was. Code the agent changed outside `rules.py` is written again, not carried over.

The comparison covers addresses, sign-in, endpoints, headers, fields, error codes and the checklist. It cannot see a rule that the spec only explains in running text. To try it, run Sample Bureau 2.4 and use the sample's next version.

## Connections

- **Email**: Gmail, Zoho or Outlook with an app password, or Google sign-in when `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` are set.
- **Slack**: an incoming webhook, or "Add to Slack" when `SLACK_CLIENT_ID` and `SLACK_CLIENT_SECRET` are set and the site uses HTTPS.
- **GitHub**: a fine-grained token for one repo, or a GitHub App when `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` are set. Contents and Pull requests need read and write.

Sign-ins are encrypted on disk. Emails to a provider wait as drafts unless you switch on automatic sending, and they only go to the address you typed.

## What UAT results mean

Cases run against a mock provider, not the real one. For the two samples, the mock enforces hidden rules the agent never sees. For any other spec, the mock is built from the agent's own reading, so a pass shows the client matches that reading. The provider's own UAT still has to confirm it.

## How generated code is contained

- **Mac**: `sandbox-exec` allows network access to the mock only, writes to the run's folder only, and no reads of file contents elsewhere in your home folder.
- **Cloud (Linux)**: bubblewrap with no outside network and only the run's folder mounted.
- **Windows**: there is no supported sandbox, so the Test stage does not run. Use the cloud version.

## Host the cloud version

Create a GitHub App with Contents and Pull requests set to read and write, Checks and Actions set to read (to show failing checks and let the agent fix them), and the callback URL `https://YOUR-HOST/auth/github/callback`. Turn on user authorization during installation. Then set:

| Variable | Value |
| --- | --- |
| `SPEC2PROD_PUBLIC_URL` | `https://YOUR-HOST` |
| `SPEC2PROD_SECRET_KEY` | Output of `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | From the GitHub App |
| `SPEC2PROD_ADMINS` | Optional. GitHub logins of dashboard users who cannot be blocked, separated by commas |
| `GITHUB_APP_SLUG` | Optional. The name in `github.com/apps/NAME`, for the link where people choose repos |
| `ANTHROPIC_API_KEY` | Optional. Shared by all users, with a daily limit set by `SPEC2PROD_RUNS_PER_DAY` |

The admin portal is at `https://YOUR-HOST/admin/`. It has its own email and password, a login lasts 8 hours, and the dashboard does not link to it. Set or change the password on the server with `spec2prod admin-login EMAIL`, which asks for it without showing it. On Fly.io: `fly ssh console --pty -C "/app/.venv/bin/python -m spec2prod admin-login EMAIL"`. On your own computer it is at http://localhost:8321/admin/ and needs no login.

`Dockerfile` and `fly.toml` are ready for Fly.io. The host must allow bubblewrap to create namespaces.

## Desktop apps

Run the **Build** workflow by hand on GitHub. It produces a `.dmg` for Mac and an installer for Windows. Neither is signed, so both systems warn before opening them.

## Tests

```
uv run pytest
```
