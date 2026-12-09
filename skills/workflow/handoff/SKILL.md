---
name: "handoff"
description: |
  Snapshots the current conversation into an AI-targeted handoff document under `.ai/sessions/`,
  numbered per branch with an optional tag, restores the newest snapshot of a branch so a fresh session continues the work,
  or removes snapshots older than 10 days
  Not for change summaries (change-report) or in-session context compaction (/compact)
argument-hint: "snap[:tag] [focus] | restore[:tag] [branch] | clean"
allowed-tools: Bash PowerShell Read Write
model: inherit
disable-model-invocation: true
---

Save the state of the current conversation for a fresh session, load it back, or prune old snapshots. A snapshot carries what exists only in this conversation; everything already captured elsewhere is referenced, never copied

Mode: `$ARGUMENTS`
- `snap[:tag] [focus]` — write a new snapshot; the optional focus is what the next session will work on
- `restore[:tag] [branch]` — load the newest snapshot of the current branch, or of the named branch, with exactly that tag, or untagged when none is given
- `:tag` — optional, 1 to 32 letters or digits joined to the mode word; it separates parallel lines of work on one branch, such as sessions forked inside the coding agent
- `clean` — delete old snapshots of every branch
- anything else, or empty — the script rejects it in Step 1

## Methodology
### Step 1 — Path
Run `scripts/handoff.py` with Python 3 from inside the project, passing the first word of `$ARGUMENTS` as the mode, tag included, then the branch for `restore` when given; pass nothing when `$ARGUMENTS` is empty, and never the focus: `<python> -I <skill-dir>/scripts/handoff.py <mode> [branch]`
- `scripts/handoff.py` is relative to this skill's directory, the one holding this SKILL.md; pass its absolute path, never a path relative to the current working directory
- `<python>` is the first of `python3`, `python`, `py -3` whose `--version` prints `Python 3`; when none does, report `Python 3 not found` per the Output Format and stop

What the script already decided, so you do not redo it:
- root — the Git top-level directory, or the current directory outside Git
- `snap` — creates `<root>/.ai/sessions/` and, inside Git, `<root>/.ai/.gitignore` holding `*` when absent, so Git ignores everything under `.ai/`; prints the absolute path of the next snapshot, `<branch>-<nnnn>[-<tag>].md`
- `restore` — prints the absolute path of the highest-numbered snapshot of the branch with exactly that tag, or the highest untagged one when no tag is given; tagged snapshots never match an untagged restore
- `clean` — deletes snapshots older than 10 days across all branches, oldest first, keeping the newest of each branch and tag pair and never leaving fewer than 5; prints `removed <path>` per deleted file, then `kept <n>`
- `<branch>` — the named or current branch, or `nobranch` on a detached HEAD or outside Git, keeping only `A-Za-z0-9` (`feat/some-branch-23761` → `featsomebranch23761`), so `-` stays an unambiguous separator
- `<nnnn>` — the highest number of that branch over every tag plus one, four digits from `0000`
- `<tag>` — the tag lowercased, so `Auth` and `auth` are one tag on every OS

For `snap` and `restore`, the output line not starting with `warning:` is the path. A `warning: <reason>` line — an existing `.ai/.gitignore` that leaves the snapshots visible to Git — goes in the reply. Exit code 2 prints `error: <reason>` on stderr: a missing or unknown mode, an invalid tag, no snapshot for the branch or tag, or `no free number left` once `9999` is taken — report it per the Output Format and stop. Never build or search the path yourself: a hand count is the failure this script exists to prevent

### Step 2 — Snap
Read the location of the work: `git rev-parse --short HEAD`, the current branch, and `git status --short` for uncommitted files, paths only, never their diff. Outside Git, the root is the whole location

Fill the Document Format below per the Writing Rules and write it to the path from Step 1. When a focus is set, give it most of the space

### Step 3 — Restore
Read the snapshot at the path from Step 1. Compare its `Branch` line with the working tree:
- new commits — `git log --oneline <snapshot-sha>..HEAD`
- branch — the current branch against the snapshot's
- uncommitted files — `git status --short` against the snapshot's list

Report per the Output Format, then wait for the user's instruction: the snapshot is context, not a mandate to start its next steps

### Step 4 — Clean
The script already deleted the files; report its output per the Output Format

## Writing Rules
The snapshot targets an AI agent, not a human audience:
- keep only the core of the conversation, the work toward the goal; drop side questions, tangents, and exchanges that changed nothing in the work, with or without a focus
- describe the current state, not the history of the session — terse declarative statements, no narrative, no "as discussed above"
- no bold, no blank lines — including directly after a heading and after the last line, which holds content — no trailing periods, no `---` separators
- backticks only around literal code, identifiers, file paths, or commands
- cover first what the next agent cannot recover from the repository: failed approaches and why they failed, user preferences and corrections, what was verified and how and what was not, decisions and the reason behind each
- reference specs, plans, ADRs, issues, commits, and diffs by path, URL, or short SHA instead of copying them
- never restate the content of AI instruction files — `CLAUDE.md`, `AGENTS.md`, rules, memory, and the like
- omit a section with nothing to report
- before writing, re-scan the draft against these rules and strip any violation

## Document Format
```
# Handoff — <project> · <branch> · <nnnn>[ · <tag>]
Audience: AI agent, machine consumption; not written for human readers
Repository: <absolute root>
Branch: <branch> @ <short-sha> · <n> uncommitted files
Session: ${CLAUDE_SESSION_ID} — full transcript: `claude --resume ${CLAUDE_SESSION_ID}` from the repository root
Focus: <focus | whole conversation>
## Goal
<what the work must achieve, and when it is done>
## State
- Done: <item>
- In progress: <item, where it stopped>
- Verified: <what, how> · Not verified: <what>
## Decisions
- <decision> — <reason>
## Failed approaches
- <approach> — <why it failed>
## User preferences
- <preference or correction stated in the session>
## Open questions
- <question> — <who can answer it>
## Next steps
1. <first concrete action>
## References
- <path | URL | short-sha> — <what it holds>
## Uncommitted files
- <path>
```
`<branch>` here is the real branch name, not the cleaned one. Outside Git, the `Branch` line is omitted. Omit the `Session` line when its value is not a session ID

## Output Format
After `snap`:
```
Handoff saved — <absolute path>
Next session: /handoff restore[:<tag>]
[Warning — <reason from the script>]
```
After `restore`:
```
Handoff restored — <absolute path>
Snapshot  <branch> @ <short-sha>[ · <tag>] · <focus | whole conversation>
Drift     <none | <n> commits since the snapshot · now on <branch> · uncommitted files differ: <paths>>
Next steps
1. <next step from the snapshot>
```
After `clean`:
```
Handoff cleaned — <n> removed, <n> kept
- <removed path>
```
On a script error:
```
Handoff failed — <reason from the script>
```

## Hard Limits
- Do not modify the repository — no commit, stash, checkout, or reset; `snap` writes one file under `.ai/sessions/`, `restore` writes nothing, `clean` deletes only what the script selects
- Do not write a snapshot anywhere but the path from Step 1, and never edit an existing one — each `snap` takes a new number
- Redact sensitive information — API keys, passwords, tokens, connection strings, and personally identifiable information