# Modular Agents System

A system for building your own personal AI assistants with modular, domain-specific agents — each expert in their own area, sharing a common infrastructure backbone.

Built for people who want a capable AI assistant running on their own machine, connected to their own tools, without depending on a third-party service.

---

## Design principles

This system is built on three ideas:

**Modular over monolithic** — each agent is expert in one domain. Add a new agent by dropping in a file. Remove one without touching anything else.

**Behaviour via text, not code** — agent behaviour is defined in Markdown skill files. Improving how an agent works means editing text, not deploying Python.

**Your data stays yours** — everything runs on your machine (either a local pc or a VPS). Context files are plain Markdown. Conversation history is in a local SQLite database. No third-party service sees your data except the LLM API calls (and you can use Ollama with a local LLM for extra privacy).

---

## What it does

You run a Telegram bot that connects to one or more AI agents. Each agent handles a specific domain. These are the first fully-functional agents:

**Business Agent** — your productivity assistant
- Morning briefings with your priorities for the day
- Email triage and draft responses
- Calendar management and time-blocking
- Weekly reviews

**Wellbeing Agent** — your wellbeing assistant
- Morning nudges with weather-based activity suggestions (run or yoga)
- Evening wind-down reminders to step away from screens
- Bedtime reminders for better sleep
- Weekly check-ins tracking morning routine consistency
- Respects quiet hours with emergency override support

**DevOps Agent** — your infrastructure assistant
- GitHub digest: open PRs, failing CI, stale branches
- Deployment pipeline via Railway CLI
- Incident detection and response guidance
- Automated health checks every hour

**Projects Agent** — your chief of staff
- Log progress in one line: `@projects update: SaaS app — shipped onboarding`
- Tracks per-project momentum and flags projects with no update in 7+ days
- Monday kickoff message with stale-project nudges and the week's top 3 priorities
- Progress log is appended to `memory/context/projects.md`, so history stays human-readable

**Orchestrator Agent** — your mission coordinator
- Give it a high-level goal in plain language (or `@orchestrator ...`) and it decomposes the goal into milestones assigned to worker agents
- Delegates milestones one at a time to the right agent and tracks progress
- Writes the plan to `memory/context/mission-state.md` — a plain Markdown file you can read or edit mid-mission
- Collects structured handoffs from each worker and runs validation contracts before reporting back

Each agent has its own skills (defined in plain Markdown files), its own memory, and its own autonomy level — the Business Agent asks before sending anything, the DevOps Agent acts autonomously on safe operations and asks only for destructive ones.

---

## How it works

```
You (Telegram) → Message Bus → Agent → LLM → Response
                                  ↓
                            Memory (SQLite + Markdown)
                            Skills (SKILL.md files)
                            Tools (gh CLI, railway CLI)
```

- **Agents** are Python classes that each handle a domain
- **Skills** are Markdown files that define how agents approach tasks — edit them without touching code
- **Memory** is enhanced two-layer: SQLite for conversation history, Markdown files for your preferences & context, with learned patterns and resilient auto-compaction. The summarizer is tool-aware — it receives each agent's available tool definitions so tool outputs in long sessions are summarized accurately instead of becoming noise
- **Tools** are thin wrappers around CLI tools you already have installed and authenticated
- **Safety** is built in — supervised agents ask for approval before consequential actions; mid-run clarification lets them ask choice/confirm questions mid-task and fall back to a default on timeout instead of guessing or blocking forever
- **Reliability** includes LLM retry logic, session-compaction retry ladder with fail-loud fallback, tool-aware summarization, validated completion for task-shaped work, and typing indicators during processing
- **Delegation** lets agents hand sub-tasks to each other through the message bus — traceable via correlation IDs, with timeouts
- **Validation contracts** — optional `- [ ]` checklists in skill files that agents must satisfy before declaring work complete

---

## Requirements

- Python 3.11+
- A [Telegram bot token](https://core.telegram.org/bots#botfather) (free, takes 2 minutes)
- At least one LLM provider configured (see below)
- For DevOps agent: [`gh` CLI](https://cli.github.com/) and [`railway` CLI](https://docs.railway.app/develop/cli) installed and authenticated

#### What you'll need by feature

| Feature | Required tools/services | Setup |
|---------|----------------------|-------|
| Core bot | Telegram bot token | [Create bot with @BotFather](https://core.telegram.org/bots#botfather) |
| LLM inference | Any provider API key | See LLM Provider Options table below |
| DevOps agent | `gh` CLI, `railway` CLI | `gh auth login` and `railway login` |
| Web search | `TAVILY_API_KEY` (optional) | Get key from [tavily.com](https://tavily.com) |
| Voice messages | `ffmpeg` installed on host | `apt install ffmpeg` (Debian/Ubuntu) — needed to convert Telegram voice notes before transcription |
| External apps (Gmail, Outlook, Notion, etc.) | `COMPOSIO_API_KEY` + OAuth | Managed OAuth sign-in link — see [Connecting external apps](#connecting-external-apps) |

### LLM Provider Options

| Provider | Environment Variable | Description |
|----------|---------------------|-------------|
| **Anthropic** | `ANTHROPIC_API_KEY` | Claude models (most common) |
| **OpenRouter** | `OPENROUTER_API_KEY` | Access to many models via one API |
| **Kilo** | `KILO_API_KEY` | Primary provider (default) |
| **OpenAI** | `OPENAI_API_KEY` | OpenAI API access (your own API key) |
| **Ollama** | `OLLAMA_BASE_URL` | Local/self-hosted models (Qwen, Kimi, Deepseek,  etc.) |

Configure at least one provider. Provider priority: OpenRouter → Kilo → Anthropic → OpenAI → Ollama. Set `LLM_PROVIDER=openai` (or any provider name) in `.env` to force a specific provider regardless of priority.

---

## Getting started

### 1. Clone and set up

> **Important**: Fill out your `.env` file before running `setup.sh` so the script can validate your configuration.

```bash
git clone https://github.com/juanfrank77/modular-agents.git
cd modular-agents
cp .env.example .env
chmod 600 .env
nano .env   # add your tokens and provider configuration, then save before continuing
chmod +x setup.sh
./setup.sh
```

`setup.sh` handles everything: creates a virtual environment, installs dependencies, validates your `.env`, sets up directories, and installs the systemd service file (now bundled in the repo).

On WSL2 without systemd:
```bash
SKIP_SYSTEMD=1 ./setup.sh
```

### 2. Configure your environment

Required keys:
```
TELEGRAM_BOT_TOKEN=your_token_here
```

LLM Provider (configure at least one):
```
KILO_API_KEY=your_key_here              # Kilo (default primary)
# OR
OPENROUTER_API_KEY=your_key_here        # OpenRouter
# OR
OPENAI_API_KEY=your_key_here            # OpenAI (direct)
# OR
OLLAMA_BASE_URL=http://localhost:11434  # Ollama for local models
# OR
ANTHROPIC_API_KEY=your_key_here         # Anthropic (fallback)
```

Telegram access control:
```
TELEGRAM_ALLOWED_CHAT_IDS=your_chat_id   # get this from @userinfobot on Telegram
```

#### Using Ollama (self-hosted models)

If you want to use local/self-hosted models:

1. **Install Ollama** from https://ollama.com or run:
   ```bash
   curl -fsSL https://ollama.com/install.sh | sh
   ```

2. **Pull your model**:
    ```bash
    ollama pull deepseek 
    ollama pull mistral 
    ```

3. **Configure in `.env`** (default URL works for local installation):
   ```
   OLLAMA_BASE_URL=http://localhost:11434
   DEFAULT_MODEL=deepseek    # or your preferred model name
   ```

4. **Start the Ollama service** (if not auto-started):
   ```bash
   ollama serve
   ```

The system will connect to Ollama automatically. No API key required.

### 3. Fill in your context

The agents read these files on every call — the more accurate they are, the better the responses:

```
memory/context/preferences.md   ← your timezone, communication style, notification rules
memory/context/personal.md      ← background context about you and your work
memory/context/projects.md      ← active projects, repos, priorities
```

See [Context files guide](#context-files) below for what to put in each one.

### 4. Run

```bash
# With systemd (auto-starts on boot, restarts on crash)
sudo systemctl start modular-agents

# Without systemd
source .venv/bin/activate
python main.py
```

#### First time setup — pairing your chat

**Using systemd?** The pairing code is in the logs, not the terminal:
```bash
journalctl -u modular-agents | grep "PAIRING TOKEN"
```

When the bot starts, it prints a cryptographically random pairing token to the console (32 characters):

```
================================================================================
  PAIRING TOKEN:  a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6
  Send this token to the bot on Telegram to pair.
  Or POST it to /pair on the HTTP API.
================================================================================
```

**To pair:**
1. Open Telegram and find the bot you created with @BotFather
2. Send it a message — any message — and it will reply asking for the pairing token
3. Type the 32-character token exactly as shown in the console and send it
4. The bot will reply: `✅ Paired. You can now use the bot.`
5. After 5 failed attempts, the bot locks — restart the service to reset the pairing flow

You only need to do this process once. The pairing persists across restarts.

**Can't find your bot on Telegram?** Search by the username you set in @BotFather (e.g. `@myagentbot`). If you haven't created a bot yet, open Telegram, search for `@BotFather`, send `/newbot`, and follow the prompts — it takes about 2 minutes.

### 5. Verify

Send any message to your bot. It should respond. Check logs if it doesn't:

```bash
journalctl -u modular-agents -f        # with systemd
# or just watch stdout if running manually
```

---

## Context files

These are plain Markdown files in `memory/context/`. Edit them any time — no restart needed.

**Per-installation data, not committed.** The files in this directory are
specific to *your* installation and are gitignored once created. The repo
ships `*.md.template` files with example structure and HTML comments
explaining what to fill in. `setup.sh` copies each template to its real
`.md` name on first run. See `memory/context/README.md` for the full pattern.

### `preferences.md`
Your operational preferences: timezone, communication style, notification rules, work hours. Example:
```markdown
# Preferences
- Timezone: America/New_York (UTC-5)
- Communication style: concise, bullets over paragraphs
- Morning briefing: weekdays only
- Alerts outside working hours: P1 incidents only
```

### `personal.md`
Background context that gets injected into every system prompt. Keep it to a few short paragraphs — it's read on every call so length has a cost. Cover: what you do, how you work, what the agents should always know about your situation.

### `projects.md`
Your active projects and the repos/services associated with them. The DevOps agent uses this to know which GitHub repos to monitor and which Railway services to manage:
```markdown
## My project
- Status: In progress
- Priority: High
- repo: your-org/your-repo
- railway-service: api
- railway-environment: production
```

### `reader_profile.md`
Drives the `email-digest` skill. Defines your current focus, active projects to match against, a "Watching for" keyword list (used as a subject-line pre-filter), and an "Ignore" list. Update at least weekly — a stale profile produces a stale digest. See `agents/business/skills/email-digest.md` and `memory/context/reader_profile.md.template`.

One file in `memory/context/` is runtime-generated rather than templated: `mission-state.md` is written and updated by the Orchestrator Agent while it runs a mission. You don't create it from a template, but you can open and edit it mid-mission like any other context file.

---

## Customizing agent behaviour

### Editing skills
Skills are Markdown files in `agents/<name>/skills/`. They define how agents approach specific tasks — triggers, steps, output format, edge cases. Edit them directly to change agent behaviour without touching Python.

```
agents/business/skills/
  morning-briefing.md    ← what to include in the daily briefing
  email-triage.md        ← how to categorize and respond to email
  calendar-blocking.md   ← time-blocking rules and logic

agents/devops/skills/
  deploy-checklist.md    ← pre/post deploy steps
  incident-response.md   ← severity levels and response steps
  pr-review.md           ← code review criteria
```

To add a new skill: create a new `.md` file in the relevant skills folder following the existing format. The skill loader picks it up automatically.

### Adding a new agent

**Option 1: Interactive Wizard (Extending a running system)**

Use the `/newagent` command in Telegram to create a new agent interactively. This is the fastest way to extend your running system — the wizard guides you through defining the agent's purpose, autonomy level, skills, and generates the necessary code and files automatically. Available after the initial setup.

**Option 2: Manual Creation (First-time setup)**

For initial setup or full control, create the agent manually:

See [ARCHITECTURE.md](./ARCHITECTURE.md) for the full design. The short version:

1. Create `agents/youragent/agent.py` and subclass `BaseAgent`
2. Implement `handle()` and `health_check()`
3. Optionally define `SCHEDULES = [("task_name", "cron_expr"), ...]` class attribute
4. Add skill files in `agents/youragent/skills/`
5. Register the agent in `main.py`

The echo agent in `agents/echo/` is a minimal working example.

### Adjusting autonomy levels
Set in `.env`:
```
BUSINESS_AGENT_AUTONOMY=supervised   # asks before sending/writing
DEVOPS_AGENT_AUTONOMY=autonomous     # acts freely, asks for destructive ops
```

Options: `read_only` | `supervised` | `autonomous`

### Quiet hours configuration

The Wellbeing Agent respects quiet hours to avoid sending nudges at inconvenient times. Configure in `.env`:

```
USER_TIMEZONE=UTC                           # IANA timezone for schedules and quiet hours
QUIET_HOURS_ENABLED=true                    # toggle quiet hours on/off
QUIET_HOURS_WINDOWS=morning_routine,evening # active window names (comma-separated)
QUIET_HOURS_MORNING_ROUTINE_START=07:00     # morning routine window start
QUIET_HOURS_MORNING_ROUTINE_END=09:30       # morning routine window end
QUIET_HOURS_MORNING_ROUTINE_ALLOWED=wellbeing-nudge  # allowed during morning quiet hours
QUIET_HOURS_EVENING_START=19:30             # evening wind-down start
QUIET_HOURS_EVENING_END=07:00               # overnight window (spans midnight)
QUIET_HOURS_EVENING_ALLOWED=wellbeing-nudge,emergency  # allowed during evening
EMERGENCY_KEYWORDS=server_down,security,data_loss,payment_failure  # bypass all quiet hours
```

The Wellbeing Agent is autonomous but will skip nudges if they fall within quiet hours. Emergency keywords (e.g., `server_down`) always bypass quiet hours. Set `USER_TIMEZONE` to an IANA name such as `America/Denver` so scheduled cron jobs and quiet-hours gating use the same wall-clock time; otherwise UTC is used.

Windows are arbitrary and named — add your own by listing it in `QUIET_HOURS_WINDOWS` and setting `QUIET_HOURS_<NAME>_{START,END,ALLOWED}`, e.g. `QUIET_HOURS_WINDOWS=morning_routine,evening,focus_block` with `QUIET_HOURS_FOCUS_BLOCK_START=13:00`.

### Giving agents access to local files

Set `LOCAL_FILE_PATHS` in `.env` to a comma-separated list of directories agents are allowed to read and write:

```
LOCAL_FILE_PATHS=/home/user/projects/drafts,/home/user/notes
```

Then pass a `FileTool` instance to your agent:

```python
from core.file_tool import FileTool
from pathlib import Path

file_tool = FileTool(allowed_paths=[Path("/home/user/projects/drafts")])
# pass file_tool to your agent's __init__
```

`FileTool` exposes `list_files(folder, pattern)`, `read_file(path)`, and `write_file(path, content)`. All paths are validated against `allowed_paths` — attempts to access files outside the allowed roots raise `PermissionError`.### Giving agents web access

`WebTool` provides web search (via Tavily) and page scraping.

Set `TAVILY_API_KEY` in `.env` for search (scraping works without a key):

```
TAVILY_API_KEY=tvly-...
```

Use it in an agent:

```python
from core.web_tool import WebTool

web_tool = WebTool(search_api_key=settings.tavily_api_key)
results = await web_tool.search("latest Python releases", max_results=5)
page_text = await web_tool.scrape("https://example.com")
```

`search()` returns a list of `{title, url, content}` dicts. `scrape()` returns plain text capped at 20 KB with scripts and styles stripped.

### Configuring approval timeouts

When a supervised agent requests approval for a consequential action, it waits for you to tap Approve or Deny in Telegram. The timeout before auto-denying is configurable per action type:

```
APPROVAL_TIMEOUTS=WRITE_HIGH=300,EXECUTE=300,DESTRUCTIVE=600
```

| Action type | Default timeout | When it applies |
|-------------|----------------|-----------------|
| `WRITE_HIGH` | 300s | Send email, post message, calendar write |
| `EXECUTE` | 300s | Run scripts, CLI commands |
| `DESTRUCTIVE` | 600s | Delete, DB migrate, force deploy |

If you don't set `APPROVAL_TIMEOUTS`, the defaults above apply. Any action type not listed falls back to 300s.

---

## Multi-agent coordination

Agents don't just work side by side — they can hand sub-tasks to each other, persist structured summaries of their work, and prove they're done before reporting back. The Orchestrator Agent builds on these primitives to coordinate multi-agent missions.

### Delegation

Any agent can delegate a sub-task to another agent over the message bus via `BaseAgent.delegate()`. Each delegated event carries correlation IDs that trace parent → child, so you can follow a task through the chain of agents.

- Delegated tasks never hijack your chat routing — the bus keeps your messages going where you sent them
- A delegation times out after 120 seconds by default
- A timeout means "result unknown": the worker may have already performed some side effects, and those are not rolled back

### Structured handoffs

When a worker finishes a delegated task, it persists a structured handoff as YAML under `memory/solutions/<agent>/handoffs/`, alongside a human-readable `INDEX.md` that summarizes past handoffs. `Memory.get_recent_handoffs()` lets the next agent in the chain (or the Orchestrator) read its predecessor's summary before starting its own work.

### Validation contracts

A skill file can carry an optional `## Validation Contract` section with `- [ ]` assertion lines:

```markdown
## Validation Contract
Assertions this task must satisfy before it is considered complete:
- [ ] All new endpoints return 200 on smoke test
- [ ] `pytest` passes with zero failures
- [ ] `ruff check` reports no errors
- [ ] No secrets or API keys appear in committed code
```

Before declaring work complete, the agent runs `_run_validation_contract()`: the LLM evaluates each assertion, and the contract only passes when every assertion is verified. Example skills shipped with the Business and DevOps agents (`agents/business/skills/validation-contract.md`, `agents/devops/skills/validation-contract.md`).

---

## Connecting external apps 

[Composio](https://composio.dev) gives agents access to 1000+ integrations — Gmail, Outlook, Slack, Notion, and more — through a single Python SDK.

### Setup

Set `COMPOSIO_API_KEY` and optionally `COMPOSIO_USER_ID` in `.env`:
```
COMPOSIO_API_KEY=your_composio_api_key_here
# Optional: scopes connected accounts to a user entity. MUST match the id
# the wrappers execute with — an unset user_id runs as "default" and will
# not see accounts connected for another user id.
COMPOSIO_USER_ID=your_composio_user_id_here
```

The legacy `composio login` / `composio link <service>` CLI commands predate the
current platform API (the v1 REST endpoints they used return `410 Gone`). Use one
of the two verified flows below instead.

### Connecting an account (verified flows)

An installed SDK wrapper is **not** a connection: `build_tools()` returning a
`GmailTool` and `gmail_available: true` only mean the wrapper was constructed.
Until a connected account exists for your `COMPOSIO_USER_ID`, every execute
fails with `404 No connected account found for user ID … for toolkit gmail`.

**Option A — Composio dashboard (easiest):** log in at composio.dev →
*Auth Configs* → *Create* → pick the toolkit (e.g. Gmail or Outlook) → choose
the managed OAuth option → *Connect Account* → open the sign-in link and
approve the permissions. Composio hosts the OAuth app *and* the redirect —
no app registration, no callback server on your machine.

**Option B — SDK (what the agents themselves can do):**

```python
from composio import Composio

c = Composio(api_key=settings.composio_api_key)
uid = settings.composio_user_id

# 1. Managed auth config (Composio hosts the OAuth app; no Entra/Google
#    console work). Narrow scopes so the consent screen stays minimal.
cfg = c.auth_configs.create("outlook", {
    "type": "use_composio_managed_auth",
    "name": "business-outlook",
    "credentials": {"oauth_scopes": "Mail.Read,Mail.ReadWrite,Mail.Send,offline_access,User.Read"},
})

# 2. Mint a sign-in link. This is the whole Telegram UX: post the URL,
#    the user taps it and signs in with their account in any browser —
#    phone included. Nothing touches the agent's server.
req = c.connected_accounts.link(uid, cfg.id)
print(req.redirect_url)   # https://connect.composio.dev/link/lk_…

# 3. After the user signs in, verify:
acct = c.connected_accounts.wait_for_connection(req.id)
print(acct.status)        # ACTIVE
```

Gotchas learned the hard way:
- `connected_accounts.initiate(...)` returns `400` for managed OAuth — use
  `link(...)`.
- Every call to `link()` creates a real connection request, including
  exploratory/inspection calls — abandoned ones linger as `EXPIRED` rows.
- The v1 REST endpoints (`/api/v1/auth_configs`, `/api/v1/toolkits/*`) are gone
  (`410`); use the SDK surface.
- List responses are pydantic objects — read `.items`; iterating the response
  object yields `(field, value)` tuples, not accounts.

### Verifying the connection

```bash
cd <repo root> && .venv/bin/python scripts/composio_verify.py             # list slugs
.venv/bin/python scripts/composio_verify.py --check GMAIL_SEND_EMAIL      # resolve one slug
.venv/bin/python scripts/composio_verify.py --fetch                       # fetch 1 real email
```

A clean `--fetch` (HTTP 200, real messages) is the only proof that matters.
Programmatically, `Composio(...).connected_accounts.list().items` should show
the toolkit with status `ACTIVE`.

### Toolkit notes

- **Gmail** — first-class wrapper (`agents/business/tools/gmail.py`):
  fetch, send, draft. Slugs: `GMAIL_FETCH_EMAILS`, `GMAIL_SEND_EMAIL`,
  `GMAIL_CREATE_EMAIL_DRAFT`.
- **Outlook** — full toolkit on Microsoft Graph. Mail slugs:
  `OUTLOOK_SEND_EMAIL`, `OUTLOOK_CREATE_DRAFT` → `OUTLOOK_SEND_DRAFT`
  (Graph's direct-send endpoint returns `202` with no message details, so use
  draft-then-send when you need a tracked send), `OUTLOOK_REPLY_EMAIL`,
  `OUTLOOK_QUERY_EMAILS`, `OUTLOOK_GET_MESSAGE`, `OUTLOOK_LIST_MESSAGES`.
  Note: `OUTLOOK_CREATE_EMAIL_DRAFT` does **not** exist. Calendar slugs differ
  from mail (`OUTLOOK_CREATE_CALENDAR_EVENT` exists; `OUTLOOK_CREATE_EVENT`
  does not), and calendar scopes are a separate consent decision.
- The curated `tools.get(toolkits=[...])` listing is truncated and incomplete —
  a missing slug there is not evidence a slug is gone. Resolve directly with
  `tools.get(user_id, slug=...)`; an empty result means the slug does not exist.

### Using ComposioTool in an agent

```python
from core.composio_tool import ComposioTool

composio = ComposioTool(api_key=settings.composio_api_key, user_id=settings.composio_user_id)
result = await composio.execute("GMAIL_FETCH_EMAILS", max_results=10)
```

The Business Agent includes ready-made `GmailTool` and `CalendarTool` wrappers in `agents/business/tools/` that map to common Composio slugs. Instantiate them with a `ComposioTool` instance. Wrappers degrade per-integration: a missing credential or SDK turns that one integration to `None` with a warning — the local calendar never depends on Composio. An `OutlookTool` wrapper (`agents/business/tools/outlook.py`) exists alongside `GmailTool` for the Outlook toolkit.

---

## Permissions and safety

The system enforces four independent layers of access control:

**1. Chat-level** — `TELEGRAM_ALLOWED_CHAT_IDS`

Only the listed chat IDs can interact with the bot. Any other chat receives no response. **In production (ENV=production), this must be set — startup will fail if empty to prevent accidental open access.**

Comma-separate multiple chat IDs to share the bot with a partner or team:
```
TELEGRAM_ALLOWED_CHAT_IDS=111111111,222222222
```

All listed chats share the same autonomy and approval flow. Context files
(`memory/context/*.md`) are per-installation, not per-chat — they're a
property of the *server*, not the *user*. If you want each person to have
their own context, run a separate installation on their own machine and
have each one talk to its own bot (or set up a second chat with its own
TELEGRAM_BOT_TOKEN pointing at their install).

**2. Agent-level** — autonomy mode

Each agent runs in one of three autonomy modes (set per-agent in `.env`):

| Mode | Behaviour |
|------|-----------|
| `read_only` | May only perform read actions — no writes, no execution |
| `supervised` | Read and low-risk writes are automatic; high-risk actions require inline Approve/Deny |
| `autonomous` | Acts freely; only checks the hardcoded command blocklist |

**3. Command-level** — blocklist (defense-in-depth)

Commands are executed via `asyncio.create_subprocess_exec()` with explicit argument lists,
not through a shell. This prevents shell injection attacks regardless of special characters.
The hardcoded blocklist provides an additional layer by catching obviously destructive patterns
in action descriptions, but it is NOT a security boundary — commands can always be bypassed
via obfuscation. All CLI execution through `cli_runner.py` is inherently safe.

Extend it without code changes using `EXTRA_BLOCKED_PATTERNS` in `.env`:
```
EXTRA_BLOCKED_PATTERNS=my-org/secret-repo,DROP TABLE
```
Values are compiled as case-insensitive regex patterns and merged with the hardcoded list at startup.

**4. Action-level** — `ActionType`

Actions are classified by risk. In `supervised` mode, anything above `WRITE_LOW` requires explicit approval:

| ActionType | Risk | Example |
|------------|------|---------|
| `READ` | None | Fetch emails, list files, search |
| `WRITE_LOW` | Low | Save a draft, update a local note |
| `WRITE_HIGH` | Medium | Send email, write calendar event |
| `EXECUTE` | High | Run a script, deploy a service |
| `DESTRUCTIVE` | Critical | Delete data, force-push, drop table |

---

## Data and trust model

When you connect external apps like Gmail and Google Calendar, the bot uses [Composio](https://composio.dev) as an integration provider. This creates a trust dependency you should understand:

**What Composio holds:**
- Long-lived OAuth tokens for your connected accounts (Gmail, Google Calendar, Slack, etc.)
- Token refresh capability (can obtain new tokens when yours expire)
- Basic profile information for authentication

**Breach impact:**
- If Composio's systems were compromised, attackers could access tokens for connected services
- They could read your emails, view your calendar, and send messages on your behalf
- They could NOT access your files, environment variables, or shell commands

**Revoking access:**
- Google accounts: Visit [Google Security Settings → Third-party apps with account access](https://myaccount.google.com/permissions) and remove Composio
- Other services: Revoke via each service's app permissions page
- Or use: `composio unlink <service>` to remove the connection

**Alternatives:**
- For maximum isolation, skip Composio and use local tools only (gh CLI, railway CLI, Neon CLI)
- Each agent can use other integration methods without Composio

Treat Composio as you would any third-party integration — it's a trust boundary similar to your LLM provider.

> **Security note:** `sessions.db` is a plaintext SQLite file. Anyone with filesystem access can read it with `sqlite3`. For sensitive deployments, treat this file as containing confidential data and back it up securely. Set `DB_ENCRYPTION_KEY` in `.env` to enable SQLCipher encryption so that conversation data is encrypted at rest.

> **Message retention:** message history is pruned after `MESSAGE_RETENTION_DAYS` (default 90) — set it to `0` to disable pruning — and this deletion is irreversible, with no archive kept.

---

## Project structure

```
modular-agents/
├── agents/
│   ├── base.py                  ← BaseAgent — inherit this for new agents
│   ├── echo/                    ← minimal example agent
│   ├── business/                ← productivity agent
│   │   ├── agent.py
│   │   ├── tools/               ← GmailTool, CalendarTool (via Composio)
│   │   └── skills/              ← Markdown skill files
│   ├── wellbeing/               ← wellbeing agent
│   │   └── agent.py             ← scheduled nudges (morning, evening, bedtime)
│   ├── orchestrator/            ← coordinates multi-agent missions
│   │   ├── agent.py
│   │   └── skills/
│   └── devops/                  ← infrastructure agent
│       ├── agent.py
│       ├── skills/
│       └── tools/               ← gh and railway CLI wrappers
├── core/                        ← shared infrastructure (don't modify unless extending)
│   ├── agent_creator.py         ← interactive agent creation wizard
│   ├── bus.py                   ← message routing
│   ├── composio_tool.py         ← Composio SDK wrapper (external app integrations)
│   ├── config.py                ← environment and settings
│   ├── file_tool.py             ← local filesystem access with path allowlist
│   ├── llm.py                   ← LLM providers (Kilo/OpenRouter/OpenAI/Ollama/Anthropic)
│   ├── memory.py                ← enhanced two-layer memory system
│   ├── quiet_hours.py           ← quiet hours gating logic
│   ├── safety.py                ← approval gates and blocklist
│   ├── scheduler.py             ← cron jobs and heartbeat
│   ├── skill_loader.py          ← discovers and injects skill files
│   └── web_tool.py              ← web search (Tavily) and page scraping
├── memory/
│   ├── context/                 ← your preferences, personal context, projects
│   │   └── mission-state.md     ← Orchestrator's mission plan (runtime-generated)
│   └── solutions/               ← agent-learned patterns (auto-generated)
│       └── <agent>/handoffs/    ← structured delegation handoffs (YAML + INDEX.md)
├── main.py                      ← entry point
├── setup.sh                     ← one-shot setup script
├── ARCHITECTURE.md              ← full design document
└── RUNBOOK.md                   ← operational reference
```

---

## Operations

See [RUNBOOK.md](./RUNBOOK.md) for the full operational reference. Quick commands:

```bash
sudo systemctl status modular-agents    # is it running?
journalctl -u modular-agents -f         # live logs
sudo systemctl restart modular-agents   # restart after config change
```

### Telegram Commands

| Command | Description |
|---------|-------------|
| `/model [model-id\|reset]` | Show or set a model override for this chat (persists across restarts); `/model reset` clears it, falling back to the agent's own default, then the global default |
| `/newagent` | Start interactive wizard to create a new agent |
| `/planmode [agent]` | Toggle plan mode: agent shows a numbered action plan and waits for Approve/Deny before executing. Optionally target a specific agent by name. |
| `/help` | Show available commands |

---

## Acknowledgements

Framework design informed by analysis of: OpenClaw, NanoBot, ZeroClaw, IronClaw, NanoClaw, TinyClaw, and PicoClaw.
