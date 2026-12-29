# AI guidance

## Repo purpose
Slopless Kit: a collection of agent and skill definitions for coding agents, built for Claude Code first. Typical session: create or update agent or skill definitions

Ignore `.claude/agents/` and `.claude/skills/` for every purpose; questions and changes target only `agents/` and `skills/`

## Agent definitions
Strictly follow the Claude Code agent specification. If uncertain or spec may have changed, fetch current docs before writing any definition

Definitions live in `agents/claude/<category>/`. The folder below `agents/` names the target tool; `skills/` has no tool folder

Narrow, domain-specific agents (single language/framework, e.g. `dotnet-cs-expert`) live in `agents/claude/<category>/specialists/` instead of flat under the category. Broad, general-purpose agents stay flat

## Agent definition style rules
- spec compliance is critical: any broken frontmatter field, unknown key, or wrong format will silently prevent CC from loading or invoking the agent correctly; take extreme care
- `model` is always `inherit`
- `description` must be concise
- minimize blank lines, trailing periods
- `tools` list only what the agent actually needs
- colors by category
- no redundant concepts
- no memory; agents run stateless
- no bold formatting; backticks allowed where appropriate

## Skill definitions
Skills live in `skills/<category>/<skill-name>/SKILL.md`, one directory per skill, using the same categories as agents plus `workflow` (non-code logistics, e.g. handoff, change reports); narrow language/framework skills go in `skills/<category>/specialists/`. Follow the Claude Code skill specification
No `color` field — that belongs to the agent spec, not the skill spec; do not carry it over when basing a new skill on an agent or another skill

## Asset lint
After each change to an agent, a skill, or `README.md`, run `python -m pytest tests/test_assets.py` and fix what it reports
Correct the definition, not the lint. Change the constants at the top of the file only when the Claude Code spec or a rule in this file changes

## README upkeep
### Catalog
`README.md` lists all agents with descriptions
Keep it in sync when you add or remove an agent

### What's New
Max 5 user-visible changes since a tagged release, most important first
To add one, drop the least important or oldest
Update the "since" tag when no entry from the older release remains