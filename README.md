# Slopless Kit

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/hero-dark.webp">
  <source media="(prefers-color-scheme: light)" srcset="docs/hero-light.webp">
  <img alt="Chaotic ink stains on the left break into squares and become a clean gray grid on the right" src="docs/hero-light.webp" width="100%">
</picture>

> [!NOTE]
> This repo was renamed from `claude-coding-agents` to `slopless-kit`. If you deployed its assets with [`cadep`](https://github.com/gsscoder/coding-agent-deployer), change the source URL (your alias stays the same):
>
> ```bash
> cadep repo list    # find your alias
> cadep repo set-url <alias> gsscoder/slopless-kit
> ```

> [!IMPORTANT]
> The [Wiki](https://github.com/gsscoder/slopless-kit/wiki) is now complete and up to date. Read it for a deeper understanding of the agents and skills

Role-scoped subagents and skills for code analysis, planning, implementation, review, and testing. Each one has a narrow scope, the minimum tool grants, and explicit "Not for" boundaries. They are mainly tested on [Claude Code](https://claude.com/claude-code).

**Every definition is linted.** A mistake in the frontmatter can make Claude Code skip an agent or ignore a setting, with no visible error. [Automated tests](#running-the-tests) check each agent and skill against the Claude Code spec and the rules of this repo, and run the official `claude plugin validate`

<picture>

  <source media="(prefers-color-scheme: dark)" srcset="docs/pipeline-dark.png">

  <source media="(prefers-color-scheme: light)" srcset="docs/pipeline-light.png">

  <img alt="Agent lifecycle map in six stages — understand, plan, build, review, fix, verify — with the agents available at each stage, which ones edit code, report only, or do both, the delegations between them, and the main path: feature-planner fans out to task-builder and test-builder, then complexity-pruner, code-fixer, a session reset, intent-reviewer and fact-checker" src="docs/pipeline-light.png" width="100%">

</picture>

## Measured, Not Claimed

We put the `implement` assets to the test. The same specification for a command-line tool went to two empty repos: one with clean Claude Code, one with the assets and their normal revision pass. Both used Sonnet 5.6 at medium effort, and Opus 5.6 judged the code.

| Metric | Clean | With assets | Result |
|---|---|---|---|
| Structural erosion (share of complexity in complex functions, lower is better) | 0.562 | 0.122 | **78% lower** |
| Functions with cyclomatic complexity over 10 | 4 | 1 | **75% fewer** |
| Average function length, in lines | 12.9 | 7.8 | **39% shorter** |
| Code blocks to change for five new features | 23 | 16 | **30% lower** |
| Tests | 0 | 38 | **only with assets** |

Smaller functions, simpler logic, tests included: code that you can review and change with less effort.

To be fair: the two programs are equal in correctness (62 of 62 requirements, seven minor defects each), the version with assets has 10% more code, and this is one run per repo. It is a strong sign, not a proof. The [full report](evals/m01-implement/index.html) has every prompt and number, so you can repeat the test (download it and open it in a browser).

## What's New

Main changes since v1.5.0

- The repo is now `slopless-kit`, formerly `claude-coding-agents`. If you use `cadep`, register the new address
- `implement` agents and skills reviewed for Opus 5.6 and Sonnet 5.6: fewer redundant rules, fewer needless stops, and complete reports
- Both `implement` skills are slimmer, and gain a reachability search method, a verification-failure rule, and a budget on what one run reports or applies
- `test-builder` now picks a test level, enforces determinism, and proves every test can fail; `test-fixer` records a pass/fail baseline and may never weaken an assertion or adapt a test to a defect
- `strategy-planner` and `complexity-pruner` are now skills, not agents

## Versioning

From v1.7.0, a tag `vX.Y.Z` follows this rule: `X` and `Y` change only when an asset (agent or skill) changes. All other changes update only `Z`. Thus, all `1.7.x` tags contain the same assets

## Repo Purpose

I created these agents for my side projects, then tested them at work, and decided to share them. Every definition went through at least one review pass. Some agents come from merging overly specialized definitions into one.

## Goals

- Reduce, and where possible eradicate, AI slop: speculative abstractions, unrequested features, verbose output
- Generate correct and clean code on the first pass
- Audit existing code for defects, drift, and over-engineering
- Make unfamiliar and legacy code easy to understand
- Support test design, repair, and audit
- Automate engineer logistics (handoff, change reports)
- Cover narrow stacks with dedicated specialists

### In Step with Frontier Models

These definitions are updated continuously, not written once. When a new frontier model is released, I review each agent and skill again. I remove each directive that the model now follows without instruction, and each one that teaches the model what it already does well. Such directives add tokens and noise, and they can make a model too careful or too strict. What stays is what the model still needs: boundaries, tool grants, the scope of each role, and the specific procedures where general ability is not sufficient. I also keep a few low-cost directives that other models still need. As a result, the definitions become shorter and more precise over time. Each update also gets the full benefit of the newest model, without old instructions that work against it.

Last full review: Claude Opus 5.5, December 2026

## Which Agent to Install

Subagents run in isolated contexts, but their **metadata is loaded** into the parent context **at startup**, like other tools, adding some upfront token overhead at scale. For this reason, only include the subagents you actually need to avoid unnecessary context bloat.
It is preferable to **install them at the project level** to maintain tighter control over the context.

## Agents

**Common features**:

- Memory is disabled
- Model is set to `inherit`
- Agents tagged ``[code-engineer]`` preload that skill; it governs their code work automatically and picks its mode from their write access — Coder where `Edit`/`Write` are granted, Reviewer where not, or wherever the caller asks for a review
- Do not use `code-engineer` together with [Ponytail](https://github.com/DietrichGebert/ponytail): the two overlap on scope and reuse rules and conflict on types (`code-engineer` wraps primitives in domain types, Ponytail keeps platform types). Turn off the Ponytail plugin in projects where these agents run

### Analysis

- **code-analyst** - Investigates how a system works from code, documentation, and related materials; traces implementation flows and clarifies ambiguous specifications
- **forensics-analyst** - Reverse-engineers explicitly provided files to trace data flow, decipher legacy logic, analyze schema evolution, and explain unfamiliar inherited code; no broad codebase scanning or modification
- **convention-auditor** - Infers the naming convention a codebase actually follows and reports where a target scope deviates from it — casing drift, non-English identifiers, mixed-language compounds, false-friend translations, homoglyph tricks, however entrenched; tags REST-contract-surfaced findings; read-only, ignores string content
- **rest-auditor** `[code-engineer]` - Scans a REST endpoint set (all, or a natural-language scope like changed files or the last commit) framework-agnostically; reports anomalies against the set's own convention and per-endpoint test coverage (underlying code, HTTP-level integration); read-only
- **bug-hunter** `[code-engineer]` - Searches the whole codebase, or a restricted blast radius and/or bug kind, for defects across functional, UI/UX, performance, security, compatibility, integration, data, regression, usability, and concurrency classes; read-only, never delegates
- **test-auditor** `[code-engineer]` - Audits existing test code for isolation, determinism, assertion strength, static mutation survival, boundary coverage, over-mocking, hallucinated APIs, data hygiene, secrets, disabled tests, low-value tests, and readability against the corpus's own convention; only when explicitly asked, a gaps mode reports meaningful production behavior no test exercises, ranked by risk; read-only, never flags defects in the production code under test
- **legacy-guard** - Detects legacy drift at three levels — idioms the declared language version supersedes, language/runtime/package versions behind current releases, EOL or unmaintained stacks — with every version claim checked against a live source; report-only by default, on explicit approval delegates the chosen work orders in upgrade order

### Planning & Architecture

- **solution-architect** - Evaluates competing implementation approaches for a technical decision and ranks them by trade-off
- **design-reviewer** - Identifies unnecessary complexity and over-engineered patterns in specific code components or architectural decisions
- **feature-planner** - Plans implementation changes for a submitted feature description; identifies affected files, required changes, sequencing, and risks; can also review feature scope and codebase impact without planning implementation steps
- **task-completer** `[code-engineer]` - Systematically recovers from failed tasks by learning from past attempts and identifying root causes

### Implementation

- **task-builder** `[code-engineer]` - Implements development tasks from a single well-scoped step to a full feature translated from a design discussion, API spec, or documented requirement; also handles rewrites and rebuild-style refactors where the replacement is decided; declines requests with open design decisions remaining
- **code-fixer** `[code-engineer]` - Applies targeted, minimal corrections to resolve compile errors, type mismatches, logic bugs, and precise modifications without touching unrelated code
- **code-refactorer** `[code-engineer]` - Restructures code without behavior change: extracts methods and classes, renames symbols with all references, removes duplication
- **feature-builder** - Orchestrates a feature or endpoint end to end by delegating to task-builder and test-builder, deciding coverage from repo convention; enforces unit and HTTP-client integration tests on REST endpoints
- **frontend-builder** `[code-engineer]` - Modifies or builds frontend components, pages, layouts, styles, and interface copy across any stack with surgical precision; operates in an explicit match or design mode, and when building from scratch grounds a distinctive aesthetic direction in the subject, critiques it against known defaults, and holds a responsive/keyboard/reduced-motion quality floor
- **ui-finisher** `[code-engineer]` - Refines the visual finish and usability of an existing frontend within its own visual language — spacing, typography, color, contrast, depth, interaction states, motion, content resilience — without changing behavior; copy, structure, and interaction-logic changes are proposed, never applied; on request, runs as a read-only review
- **bicep-expert** - Creates, edits, and reviews Azure Bicep templates, modules, and `.bicepparam` files for defects `bicep lint` does not report — secret exposure, insecure defaults, unstable identifiers, scope and dependency errors, parameterization drift; Author mode validates with the Bicep CLI, Reviewer mode reports only; never deploys or touches a live subscription

### Testing & Quality

- **test-builder** `[code-engineer]` - Designs and implements spec-driven test suites with traceable assertions and systematic edge case coverage; can also produce spec-only coverage plans without writing code
- **test-fixer** `[code-engineer]` - Identifies and repairs broken tests after code changes; on request can diagnose only; reports implementation defects, never fixes them
- **intent-reviewer** - Checks a commit, a commit range, or working-tree changes against a stated intent — spec file, task text, or inline prose — reporting only unmet, deviating, out-of-scope, or invariant-breaking changes, each quoting the truth source and the code; freezes the spec at its pre-change version; read-only and report-only, refuses without an intent
- **fact-checker** - Compares exactly two inputs — assertions, documentation, code, or test output — for semantic, structural, or behavioral consistency; declines anything other than a single pair
- **dotnet-cs-expert** `[code-engineer]` - Statically verifies a C#/.NET solution for defects that compile clean and evade standard analyzers — DI wiring gaps, async hygiene, resource leaks, config drift, cross-project dead code, unused NuGet/Paket dependencies, nullable erosion, AI-generation smells, EF Core migration alignment, and version-gated syntax advisories; read-only and report-only, recommends live-database checks rather than performing them

### Documentation

- **comment-sweeper** - Removes zero-signal comments, rewrites fact-dense-but-bloated ones, and flags ones that contradict or drifted from the code they annotate; Editor mode applies, Reviewer mode proposes only

## Skills

Skills are grouped by category in the repo only; Claude Code loads a skill only from `.claude/skills/<skill-name>/SKILL.md`, so copy the skill directory itself, not its category directory

### Analysis

- **dotnet-warning-audit** - Compiles a .NET solution or project and reports every build warning grouped by severity (critical/high/medium/low), with a suppression inventory and per-project totals; forces a full rebuild so incremental builds cannot hide warnings; report only, never fixes

### Implementation

- **code-engineer** - Language-agnostic engineering discipline for writing and changing code: naming, responsibilities, complexity, control flow, state, errors, coupling, abstraction, testability, concurrency, performance, change hygiene, and language-version idioms; Coder mode edits, Reviewer mode reports only, chosen by an explicit review instruction and otherwise by the caller's write access. Not user-invocable: preloaded by every agent tagged `[code-engineer]` above, and loadable by Claude itself when it writes or judges code
- **complexity-pruner** - Triggers on any request to do the same with less code — prune complexity, reduce over-engineering, simplify, strip dead code or unused dependencies; collapses unjustified abstractions while preserving identical behavior, with explicit reachability/usage guardrails against false-positive removal; never removes trust-boundary validation, data-loss error handling, security checks, or accessibility markup; identifies behavior- and contract-preserving refactorings; delegates large changes to `code-fixer`, `code-refactorer`, or a subagent you name; on request, runs as a read-only review that reports findings without applying them

### Planning & Architecture

- **strategy-planner** - Triggers on any intent to plan before execution; analyzes project state and produces strategic plans and roadmaps, high-level by default, multi-step on request; single-feature requests go to `feature-planner`. Waits for explicit user approval before anything is executed or saved. An alternative to the `/plan` mode of coding agents, or a replacement where an agent has no such mode: in Claude Code, it does not jump into implementation, so you can change model or effort, and name the subagents to use, in a dedicated next prompt

### Testing & Quality

- **dotnet-preflight** - Verifies a .NET backend feature branch is safe to open a PR: solution builds cleanly, EF Core migrations are healthy against the local dev database, and the application starts without error; verification only, never fixes what it finds
- **react-preflight** - Verifies a React frontend feature branch is safe to open a PR: dependencies install from an undrifted lockfile, the app typechecks/lints/builds, the test suite is green and actually ran, and the dev server and production preview both start without error; verification only, never fixes what it finds

### Documentation

- **docs-maintainer** - Governs creating and updating documentation files (`.md`, `.mdx`, `.rst`, `.adoc`, `.txt`), keeping them true to the code; resolves the audience from an explicit request, then the existing doc's style, else human readers, and applies compact AI-targeted rules when the audience is AI; reports only issues found but not fixed. Not user-invocable: Claude loads it before writing or editing a doc file; not for code comments, docstrings, API specs, or agent and skill definitions

### Workflow

- **change-report** - Reports at high level what a change set did — tracked working-tree changes, the current branch since its fork point, or one commit — as a table with one row per project (or per directory in a single-project repo) and test rows last; exact counts come from a bundled census script (Python 3, driven by a rules file), source files only; report only, never changes the repo
- **handoff** - `snap[:tag] [focus]` writes the current conversation into an AI-targeted snapshot under `.ai/sessions/<branch>-<nnnn>[-<tag>].md` at the repo or workspace root (Git-ignored through `.ai/.gitignore`): current state, decisions with reasons, failed approaches, user preferences, next steps, and where the work lives; references existing artifacts instead of duplicating them, redacts sensitive information. `restore[:tag] [branch]` loads the newest snapshot of the current or named branch with exactly the given tag, or the newest untagged one when none is given, and reports drift since it was taken. `clean` deletes snapshots older than 10 days, keeping the newest of each branch and tag pair and at least 5 in total. Paths and numbering come from a bundled script (Python 3). User-invocable only

## Installation

Assets are deployed with [Coding Agent Deployer](https://github.com/gsscoder/coding-agent-deployer) (`cadep`). It scans this repo for agents and skills, so you do not need to know their paths; skills are copied as whole directories into `.claude/skills/`

1. Install `cadep`. It needs `git` on your `PATH`. Prebuilt releases for Windows and Linux are on the [releases page](https://github.com/gsscoder/coding-agent-deployer/releases): download the one for your system and put it on your `PATH`. Or build it from source (needs a Rust toolchain; see its README):

```bash
git clone https://github.com/gsscoder/coding-agent-deployer
cd coding-agent-deployer
cargo install --path .
```

2. Register this repo as a source:

```bash
cadep repo add slopless-kit gsscoder/slopless-kit
cadep repo show slopless-kit
```

3. Deploy into a project; the project must already have a `.claude` folder. Patterns match the whole asset name, with an optional folder part, and they deploy both agents and skills. Always quote them:

```bash
# Everything
cadep deploy slopless-kit /path/to/your/project

# Specific agents
cadep deploy slopless-kit /path/to/your/project 'bug-hunter' 'test-*'

# Specific skills
cadep deploy slopless-kit /path/to/your/project 'code-engineer' 'dotnet-preflight'

# Mixed (one pattern copies the agent and the skill with that name)
cadep deploy slopless-kit /path/to/your/project 'task-builder' 'code-engineer' 'handoff'

# One category: agents and skills directly in an `implement` folder, without `specialists`
cadep deploy slopless-kit /path/to/your/project 'implement/*'

# One category, `specialists` included
cadep deploy slopless-kit /path/to/your/project 'implement/**'
```

4. Turn assets on or off per project, without deleting them:

```bash
cd /path/to/your/project
cadep list .
cadep set-asset agent . off '*'
cadep set-asset agent . on 'bug-hunter' 'test-*'
cadep set-asset skill . off 'dotnet-*' 'react-preflight'
cadep set-asset skill .          # interactive list
```

5. Move the project to a newer version of this repo, or remove its assets:

```bash
cadep update .
cadep undeploy slopless-kit .
```

Reload or restart Claude Code after each change (`/reload-plugins`). `cadep` does not support user-level targets: your home directory is refused, so deploy per project

## Usage

Even if subagents may be automatically invoked by Claude Code based on your request and the task context, it is better to explicitly specify the subagent in the prompt:

```
"Use the forensics-analyst subagent to reverse-engineer this module"
"I need the task-builder subagent to implement this spec"
```

To invoke a subagent explicitly, @-mention it:

```
@agent-forensics-analyst reverse-engineer src/legacy/Billing.cs
```

## Running the Tests

The tests cover the bundled scripts (`handoff.py` and `census.py`) and lint the assets: frontmatter, references, format, and the catalog in this README. They are in `tests/` and use `pytest`. This is the only dependency. The scripts need only Python 3.8 or later and `git`

```bash
pip install pytest
python -m pytest tests
```

Run the command from the repo root. pytest 9 needs Python 3.10 or later. On Python 3.8 or 3.9, install `pytest<8.4`: `pip install "pytest<8.4"`

## Compatibility

**Skills** use the [Agent Skills](https://agentskills.io) open standard. Claude Code adds its own frontmatter fields to the standard ones. Most other coding agents ignore the fields that they do not support. The skill still loads, but the feature that the field controls is not available. A strict validator can report these fields as errors.

**Subagents** have no open standard. The format in this repo is the Claude Code format, but some tools read it too: [Grok Build](https://docs.x.ai/build/features/skills-plugins-marketplaces), Cursor and Copilot CLI. Fields that a tool does not support can be ignored or mapped in a different way, so a tool can give an agent more or less access than its definition specifies. Test an agent in each tool before you use it.

If a tool uses a different subagent format, give the full agent definition to the tool as the source and ask it to convert the definition to its own format.

## License

MIT. See [LICENSE](LICENSE). It applies to all agents, skills, and scripts.

## Resources

- [Claude Code Documentation](https://code.claude.com/docs/en/overview)