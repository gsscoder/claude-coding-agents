# Coding Agents & Skills
A collection of specialized subagents and skills for [Claude Code](https://claude.com/claude-code), designed to enhance AI-assisted development workflow with focused, expert capabilities.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/pipeline-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/pipeline-light.png">
  <img alt="Agent lifecycle map in six stages — understand, plan, build, review, fix, verify — with the agents available at each stage, which ones edit code, report only, or do both, the delegations between them, and the main path: feature-planner fans out to task-builder, test-builder and change-executor, then complexity-pruner, code-fixer, a session reset, intent-reviewer and fact-checker" src="docs/pipeline-light.png" width="100%">
</picture>

## What's New
Main changes since v1.4.0

- New `handoff` skill: saves the session state and restores it later, with an optional tag
- `strategy-planner` and `complexity-pruner` are now skills, not agents
- Skills are now in category folders, as agents are. Update your install patterns
- `change-report` uses a Python script instead of the PowerShell and shell scripts
- Improved `test-auditor` agent

## Repo Purpose
This repo was created to use at work the agents I built for my side projects. Initially, there weren’t many changes from the Claude Code scaffold, but over time I gradually learned more details — so yes, in part (though to a lesser extent) it’s also a learning project.
Every agent has now gone through a review pass, sometimes created by merging overly specialized definitions into a single one.

### What I’ve Learned
This is why agent definitions need refinement:
- Claude Code generates overly verbose descriptions in both content and YAML format, which is inefficient for context usage and useless when the **agent name** is explicitly specified in the prompt (ame and description metadata are loaded into the context at startup or with `/reload-plugins` command).
- The definition is **polluted with bold** and other text embellishments that only carry meaningful emphasis for **human readers**, without providing effective signals to the model.
- There are too many **blank lines** and **trailing periods** that could be removed to reduce token processing overhead.
- Some concepts are repeated with **excessive redundancy**.

### In Step with Frontier Models
These definitions are updated continuously, not written once. When a new frontier model is released, I review each agent and skill again. I remove each directive that the model now follows without instruction, and each one that teaches the model what it already does well. Such directives add tokens and noise, and they can make a model too careful or too strict. What stays is what the model still needs: boundaries, tool grants, the scope of each role, and the specific procedures where general ability is not sufficient. As a result, the definitions become shorter and more precise over time. Each update also gets the full benefit of the newest model, without old instructions that work against it.

## Which Agent to Install
Subagents run in isolated contexts, but their **metadata is loaded** into the parent context **at startup**, like other tools, adding some upfront token overhead at scale. For this reason, only include the subagents you actually need to avoid unnecessary context bloat.
It is preferable to **install them at the project level** to maintain tighter control over the context.

## Available Subagents
**Common features**:
- Memory is disabled
- Model is set to `inherit`
- Agents tagged `` `[code-engineer]` `` preload that skill; it governs their code work automatically and picks its mode from their write access — Coder where `Edit`/`Write` are granted, Reviewer where not

### Code Navigation & Analysis
- **code-analyst** - Deeply understand how systems work by examining documentation, code, and related materials; trace implementation flows and clarify ambiguous specifications.
- **forensics-analyst** - Reverse-engineer explicitly provided files to trace data flow, decipher legacy logic, analyze schema evolution, and explain unfamiliar inherited code; no broad codebase scanning or modification.
- **convention-auditor** - Infers the naming convention a codebase actually follows and reports where a target scope deviates from it — casing drift, non-English identifiers, mixed-language compounds, false-friend translations, homoglyph tricks, however entrenched; tags REST-contract-surfaced findings; read-only, ignores string content.
- **rest-auditor** `[code-engineer]` - Scans a REST endpoint set (all, or a natural-language scope like changed files or the last commit) framework-agnostically; reports anomalies against the set's own convention and per-endpoint test coverage (underlying code, HTTP-level integration); read-only.
- **bug-hunter** `[code-engineer]` - Searches the whole codebase, or a restricted blast radius and/or bug kind, for defects across functional, UI/UX, performance, security, compatibility, integration, data, regression, usability, and concurrency classes; read-only, never delegates.
- **test-auditor** `[code-engineer]` - Audits existing test code for isolation, determinism, assertion strength, static mutation survival, boundary coverage, over-mocking, hallucinated APIs, data hygiene, secrets, disabled tests, low-value tests, and readability against the corpus's own convention; only when explicitly asked, a gaps mode reports meaningful production behavior no test exercises, ranked by risk; read-only, never flags defects in the production code under test.
- **legacy-guard** - Detects legacy drift at three levels — idioms the declared language version supersedes, language/runtime/package versions behind current releases, EOL or unmaintained stacks — with every version claim checked against a live source; report-only by default, on explicit approval delegates the chosen work orders in upgrade order.

### Planning & Architecture
- **solution-architect** - Evaluate different implementation approaches and recommend optimal solutions for technical problems.
- **design-reviewer** - Identify unnecessary complexity and over-engineered patterns in specific code components or architectural decisions.
- **feature-planner** - Plan implementation changes for a submitted feature description; identify affected files, required changes, sequencing, and risks; can also review feature scope and codebase impact without planning implementation steps.
- **task-completer** `[code-engineer]` - Systematically recover from failed tasks by learning from past attempts and identifying root causes.

### Development & Implementation
- **task-builder** `[code-engineer]` - Implement development tasks from a single well-scoped step to a full feature translated from a design discussion, API spec, or documented requirement; also handles rewrites and rebuild-style refactors where the replacement is decided; declines requests with open design decisions remaining.
- **change-executor** `[code-engineer]` - Execute a single, clearly scoped code modification (rename, value swap, signature adjustment, small addition/removal); declines requests that are too broad or require design decisions.
- **code-fixer** `[code-engineer]` - Apply targeted, minimal corrections to resolve compile errors, type mismatches, logic bugs, and precise modifications without touching unrelated code.
- **code-refactorer** `[code-engineer]` - Refactor code with surgical precision while maintaining exact functionality and minimizing disruption.
- **feature-builder** - Orchestrates a feature or endpoint end to end by delegating to task-builder and test-builder, deciding coverage from repo convention; enforces unit and HTTP-client integration tests on REST endpoints.
- **frontend-builder** `[code-engineer]` - Modify or build frontend components, pages, layouts, styles, and interface copy across any stack with surgical precision; operates in an explicit match or design mode, and when building from scratch grounds a distinctive aesthetic direction in the subject, critiques it against known defaults, and holds a responsive/keyboard/reduced-motion quality floor.
- **ui-finisher** `[code-engineer]` - Refines the visual finish and usability of an existing frontend within its own visual language — spacing, typography, color, contrast, depth, interaction states, motion, content resilience — without changing behavior; copy, structure, and interaction-logic changes are proposed, never applied; on request, runs as a read-only review.
- **bicep-expert** - Creates, edits, and reviews Azure Bicep templates, modules, and `.bicepparam` files for defects `bicep lint` does not report — secret exposure, insecure defaults, unstable identifiers, scope and dependency errors, parameterization drift; Author mode validates with the Bicep CLI, Reviewer mode reports only; never deploys or touches a live subscription.

### Testing & Quality
- **test-builder** `[code-engineer]` - Design and implement spec-driven test suites with traceable assertions and systematic edge case coverage; can also produce spec-only coverage plans without writing code.
- **test-fixer** `[code-engineer]` - Identify and repair broken tests after code changes; on request can diagnose-only or fix the implementation code rather than tests.
- **intent-reviewer** - Checks a commit, a commit range, or working-tree changes against a stated intent — spec file, task text, or inline prose — reporting only unmet, deviating, out-of-scope, or invariant-breaking changes, each quoting the truth source and the code; freezes the spec at its pre-change version; read-only and report-only, refuses without an intent.
- **fact-checker** - Compare exactly two inputs — assertions, documentation, code, or test output — for semantic, structural, or behavioral consistency; declines anything other than a single pair.
- **dotnet-cs-expert** `[code-engineer]` - Statically verify a C#/.NET solution for defects that compile clean and evade standard analyzers — DI wiring gaps, async hygiene, resource leaks, config drift, cross-project dead code, unused NuGet/Paket dependencies, nullable erosion, AI-generation smells, EF Core migration alignment, and version-gated syntax advisories; read-only and report-only, recommends live-database checks rather than performing them.

### Documentation
- **comment-sweeper** - Removes zero-signal comments, rewrites fact-dense-but-bloated ones, and flags ones that contradict or drifted from the code they annotate; Editor mode applies, Reviewer mode proposes only.

## Available Skills
Skills are grouped by category in the repo only; Claude Code loads a skill only from `.claude/skills/<skill-name>/SKILL.md`, so copy the skill directory itself, not its category directory

### Analysis
- **dotnet-warning-audit** - Compiles a .NET solution or project and reports every build warning grouped by severity (critical/high/medium/low), with a suppression inventory and per-project totals; forces a full rebuild so incremental builds cannot hide warnings; report only, never fixes.

### Implement
- **code-engineer** - Language-agnostic engineering discipline for writing and changing code: naming, responsibilities, complexity, control flow, state, errors, coupling, abstraction, testability, concurrency, performance, change hygiene, and language-version idioms; Coder mode edits, Reviewer mode reports only, chosen by the caller's write access. Not user-invocable: preloaded by every agent tagged `[code-engineer]` above, and loadable by Claude itself when it writes or judges code.
- **complexity-pruner** - Triggers on any request to do the same with less code — prune complexity, reduce over-engineering, simplify, strip dead code or unused dependencies; collapses unjustified abstractions while preserving identical behavior, with explicit reachability/usage guardrails against false-positive removal; identifies behavior- and contract-preserving refactorings; delegates large changes to `code-fixer`, `change-executor`, `code-refactorer`, or a subagent you name; on request, runs as a read-only review that reports findings without applying them.

### Planning & Architecture
- **strategy-planner** - Triggers on any intent to plan before execution; analyzes project state and produces strategic plans and roadmaps, high-level by default, multi-step on request; single-feature requests go to `feature-planner`. Waits for explicit user approval before anything is executed or saved.

### Testing & Quality
- **dotnet-preflight** - Verifies a .NET backend feature branch is safe to open a PR: solution builds cleanly, EF Core migrations are healthy against the local dev database, and the application starts without error; verification only, never fixes what it finds.
- **react-preflight** - Verifies a React frontend feature branch is safe to open a PR: dependencies install from an undrifted lockfile, the app typechecks/lints/builds, the test suite is green and actually ran, and the dev server and production preview both start without error; verification only, never fixes what it finds.

### Documentation
- **docs-maintainer** - Governs creating and updating documentation files (`.md`, `.mdx`, `.rst`, `.adoc`, `.txt`), keeping them true to the code; resolves the audience from an explicit request, then the existing doc's style, else human readers, and applies compact AI-targeted rules when the audience is AI; reports only issues found but not fixed. Not user-invocable: Claude loads it before writing or editing a doc file; not for code comments, docstrings, API specs, or agent and skill definitions.

### Workflow
- **change-report** - Reports at high level what a change set did — tracked working-tree changes, the current branch since its fork point, or one commit — as a table with one row per project (or per directory in a single-project repo) and test rows last; exact counts come from a bundled census script (Python 3, driven by a rules file), source files only; report only, never changes the repo.
- **handoff** - `snap[:tag] [focus]` writes the current conversation into an AI-targeted snapshot under `.ai/sessions/<branch>-<nnnn>[-<tag>].md` at the repo or workspace root (Git-ignored through `.ai/.gitignore`): current state, decisions with reasons, failed approaches, user preferences, next steps, and where the work lives; references existing artifacts instead of duplicating them, redacts sensitive information. `restore[:tag] [branch]` loads the newest snapshot of the current or named branch with exactly the given tag, or the newest untagged one when none is given, and reports drift since it was taken. `clean` deletes snapshots older than 10 days, keeping the newest of each branch and tag pair and at least 5 in total. Paths and numbering come from a bundled script (Python 3). User-invocable only.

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
cadep repo add cc-agents gsscoder/claude-coding-agents
cadep repo show cc-agents
```

3. Deploy into a project; the project must already have a `.claude` folder. Patterns match the whole asset name, and they deploy both agents and skills. Always quote them:
```bash
# Everything
cadep deploy cc-agents /path/to/your/project

# Specific agents
cadep deploy cc-agents /path/to/your/project 'bug-hunter' 'test-*'

# Specific skills
cadep deploy cc-agents /path/to/your/project 'code-engineer' 'dotnet-preflight'

# Mixed (one pattern copies the agent and the skill with that name)
cadep deploy cc-agents /path/to/your/project 'task-builder' 'code-engineer' 'handoff'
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
cadep undeploy cc-agents .
```

Reload or restart Claude Code after each change (`/reload-plugins`). `cadep` does not support user-level targets: your home directory is refused, so deploy per project

## Usage
Even if subagents may be automatically invoked by Claude Code based on your request and the task context, it is better to explicitly specify the subagent in the prompt:
```
"Use the forensics-analyst subagent to reverse-engineer this module"
"I need the task-builder subagent to implement this spec"
```

## Running the Tests
The tests are for the bundled scripts (`handoff.py` and `census.py`). They are in `tests/` and use `pytest`. This is the only dependency. The scripts need only Python 3.8 or later and `git`
```bash
pip install pytest
python -m pytest tests
```
Run the command from the repo root. pytest 9 needs Python 3.10 or later. On Python 3.8 or 3.9, install `pytest<8.4`: `pip install "pytest<8.4"`

## Porting to Other Tools
Agent definitions in `agents/` are self-contained Markdown files. To recreate them in another AI-assisted development tool, either feed the `description` field from the frontmatter as a prompt to generate a new definition, or manually port the full agent body adapting structure and syntax to the target tool's specification.

## License
MIT License - feel free to use and modify these agents for your projects.

## Resources
- [Claude Code Documentation](https://code.claude.com/docs/en/overview)
