# Krisp skills

Agent Skills that teach coding agents to work with Krisp products.

Each skill is a folder under `skills/` in the open Agent Skills format: a `SKILL.md` with `name`
and `description` frontmatter, plus references and examples. Agents that read this format include
Claude Code, Codex, Cursor, GitHub Copilot, Gemini CLI and Antigravity.

## Skills

| Skill | What it is for | Status |
| --- | --- | --- |
| [krisp-realtime-api](skills/krisp-realtime-api/) | Build and debug integrations with Krisp's realtime WebSocket API: Voice Translation, Voice Isolation and Noise Cancellation | Tested in Claude Code |

## Install a skill

Clone the repository first:

```bash
git clone https://github.com/krispai/krisp-skills.git
```

Copy a skill into the folder where your agent looks for skills:

| Agent | Project folder | User folder |
| --- | --- | --- |
| Claude Code | `.claude/skills/` | `~/.claude/skills/` |
| Codex | `.agents/skills/` | `~/.agents/skills/` |
| Cursor | `.agents/skills/` or `.cursor/skills/` | `~/.agents/skills/` or `~/.cursor/skills/` |
| GitHub Copilot (VS Code) | `.agents/skills/`, `.github/skills/` or `.claude/skills/` | `~/.agents/skills/`, `~/.copilot/skills/` or `~/.claude/skills/` |
| Gemini CLI | `.agents/skills/` or `.gemini/skills/` | `~/.agents/skills/` or `~/.gemini/skills/` |
| Antigravity | `.agents/skills/` | `~/.gemini/config/skills/` (app, IDE), `~/.gemini/antigravity-cli/skills/` (CLI) |

Project install, shared with the team through the repository (macOS, Linux). The example installs
`krisp-realtime-api`; replace the name to install another skill:

```bash
mkdir -p .agents/skills .claude/skills
cp -R /path/to/krisp-skills/skills/krisp-realtime-api .agents/skills/
ln -sfn ../../.agents/skills/krisp-realtime-api .claude/skills/krisp-realtime-api
```

User install, for all your projects:

```bash
mkdir -p ~/.agents/skills ~/.claude/skills
cp -R /path/to/krisp-skills/skills/krisp-realtime-api ~/.agents/skills/
ln -sfn ~/.agents/skills/krisp-realtime-api ~/.claude/skills/krisp-realtime-api
```

Windows (PowerShell), copying instead of linking:

```powershell
New-Item -ItemType Directory -Force .agents\skills, .claude\skills | Out-Null
Copy-Item -Recurse -Force C:\path\to\krisp-skills\skills\krisp-realtime-api .agents\skills\
Copy-Item -Recurse -Force C:\path\to\krisp-skills\skills\krisp-realtime-api .claude\skills\
```

Restart the agent afterwards so it rescans its skills. Cursor and Copilot read both `.agents/` and
`.claude/`; if the skill appears twice in their skill lists, it is the same folder and either entry
works.

For an agent without skill support, add a line to its instructions file (`AGENTS.md` or the
agent's rules file) that points to the installed `SKILL.md`. The example below is for
`krisp-realtime-api`:

```markdown
For Krisp realtime API work (voice translation, voice isolation or noise cancellation
over wss://streaming.krisp.ai), read .agents/skills/krisp-realtime-api/SKILL.md first and follow it.
```

## Add a skill

- Create one folder per skill under `skills/`, named exactly like the skill's `name`.
- Give `SKILL.md` frontmatter with only `name` and `description`, so every agent accepts it.
- Add a `README.md` in the skill folder for people.
- Validate the skill with `agentskills validate skills/<skill-name>`. Install the validator with
  `pip install skills-ref pyyaml`.

## Terms and data

The license in this repository covers the skill files and examples only. Your use of the Krisp API
is governed by the [Krisp Developer Terms of Service](https://krisp.ai/api-terms-of-service/) and
Krisp's [Privacy Policy](https://krisp.ai/privacy-policy/).

The skill and its examples connect to Krisp's production API with your own API key, and usage counts
toward your Krisp account's plan and credits, as set out in the Krisp Developer Terms of Service.
The skill itself stores nothing; the examples save their output files only on your computer.

Every session built with this skill includes `"metadata": {"client": "krisp-skill"}`. This tells
Krisp that the session came from code written with the skill, which is how we measure whether the
skill helps. It does not change how the session works.

## License

MIT. See [LICENSE](LICENSE).
