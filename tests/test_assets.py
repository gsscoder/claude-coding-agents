"""Lint of the assets: static checks on agents/, skills/, and the README catalog

Sources: AGENTS.md and .editorconfig for the repo rules; for the spec, checked at SPEC_VERSION:
- https://code.claude.com/docs/en/sub-agents
- https://code.claude.com/docs/en/skills
- https://code.claude.com/docs/en/tools-reference
The docs describe only the latest Claude Code version. When the spec changes, update the constants below and
SPEC_VERSION together; https://code.claude.com/docs/en/changelog lists the changes per version

Not covered, because they need judgment: concise descriptions, redundant concepts, minimal tools
"""
import re
import shutil
import subprocess
from collections import Counter, namedtuple
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

SPEC_VERSION = '2.1.358'  # Claude Code version that the spec constants were checked against, on 2026-12-25
AGENT_KEYS = set('''
    name description tools disallowedTools model permissionMode maxTurns autoCompactWindow skills mcpServers hooks
    memory background omitClaudeMd effort isolation color initialPrompt experimental
'''.split())
SKILL_KEYS = set('''
    name description when_to_use argument-hint arguments disable-model-invocation user-invocable allowed-tools
    disallowed-tools model effort context agent background hooks paths shell metadata license compatibility
'''.split())
BOOLEAN_KEYS = {'background', 'omitClaudeMd', 'disable-model-invocation', 'user-invocable'}
LIST_KEYS = {'tools', 'disallowedTools', 'skills', 'arguments', 'allowed-tools', 'disallowed-tools', 'paths'}
TOOLS = set('''
    Agent Artifact AskUserQuestion Bash CodeHost CronCreate CronDelete CronList Edit EndConversation EnterPlanMode
    EnterWorktree ExitPlanMode ExitWorktree Glob Grep ListAgents ListConnectors ListMcpResourcesTool ListPlugins
    ListSkills LSP McpEvents Monitor NotebookEdit PowerShell propose_skills PushNotification Read ReadMcpResourceTool
    ReadNotifications RemoteTrigger REPL ReportFindings ScheduleWakeup SearchMcpRegistry SearchPlugins SearchSkills
    SendMessage SendUserFile ShareOnboardingGuide Skill SubagentHandback SuggestConnectors SuggestPluginInstall
    SuggestSkills TaskCreate TaskGet TaskList TaskStop TaskUpdate TodoWrite ToolSearch WaitForMcpServers WebFetch
    WebSearch Workflow Write
'''.split())
MAX_AGENT_NAME = 256
MAX_SKILL_DESCRIPTION = 1536  # longer text is cut in the skill listing
MAX_WHATS_NEW = 5

COLORS = {
    'analysis': 'orange',
    'documentation': 'blue',
    'implement': 'yellow',
    'planning-arch': 'purple',
    'testing-quality': 'red',
}
README_HEADINGS = {
    'analysis': 'Analysis',
    'documentation': 'Documentation',
    'implement': 'Implementation',
    'planning-arch': 'Planning & Architecture',
    'testing-quality': 'Testing & Quality',
    'workflow': 'Workflow',
}
CATEGORIES = {'agent': set(COLORS), 'skill': set(README_HEADINGS)}

KEBAB_CASE = re.compile(r'[a-z0-9]+(-[a-z0-9]+)*')
KEY_LINE = re.compile(r'([A-Za-z][\w-]*):(?: +(.*))?')
FENCE = re.compile(r'\s*(`{3,}|~{3,})')
INLINE_CODE = re.compile(r'(`+)(?!`).+?(?<!`)\1(?!`)')
BOLD = re.compile(r'\*\*(?=\S).+?(?<=\S)\*\*|(?<!\w)__(?=\S).+?(?<=\S)__(?!\w)')
TRAILING_PERIOD = re.compile(r'(?<!\.)\.\s*$')
CATALOG_ENTRY = re.compile(r'- \*\*([\w-]+)\*\*((?: `\[[\w-]+\]`)*) - \S')

Field = namedtuple('Field', 'value line')
Asset = namedtuple('Asset', 'kind path text')  # path: relative to the repo root, with forward slashes
CatalogEntry = namedtuple('CatalogEntry', 'name heading skills line')


# Parser

def parse_scalar(value, line):
    """Returns a str, or a list for an inline list; rejects each form that YAML can read differently"""
    if not value:
        raise ValueError(f'line {line}: empty value')
    if value.startswith('"'):
        if not re.fullmatch(r'"[^"\\]+"', value):
            raise ValueError(f'line {line}: malformed or unsupported double-quoted value')
        return value[1:-1]
    if value.startswith('['):
        if not re.fullmatch(r'\[ *[\w-]+( *, *[\w-]+)* *\]', value):
            raise ValueError(f'line {line}: malformed inline list; quote the value if it is text')
        return [item.strip() for item in value[1:-1].split(',')]
    if value[0] in '-?:,]{}#&*!|>\'%@`' or ': ' in value or ' #' in value or value.endswith(':'):
        raise ValueError(f'line {line}: unsupported YAML form; quote the value if it is text')
    return value


def parse_frontmatter(text):
    """Parses the YAML subset the assets use: plain and double-quoted scalars, `|` blocks, inline lists

    Returns the fields by key and the index of the first body line; raises ValueError on any other form
    """
    lines = text.split('\n')
    if lines[0] != '---':
        raise ValueError('line 1: the file must start with ---')
    if '---' not in lines[1:]:
        raise ValueError('line 1: the frontmatter has no closing ---')
    end = lines.index('---', 1)
    fields = {}
    index = 1
    while index < end:
        number = index + 1
        match = KEY_LINE.fullmatch(lines[index])
        if not match:
            raise ValueError(f'line {number}: expected `key: value`')
        key, value = match.group(1), (match.group(2) or '').strip()
        if key in fields:
            raise ValueError(f'line {number}: duplicate key {key}')
        index += 1
        if value == '|':
            block = []
            while index < end and (not lines[index].strip() or lines[index][0] in ' \t'):
                if lines[index].strip() and not lines[index].startswith('  '):
                    raise ValueError(f'line {index + 1}: indent the block with two spaces')
                block.append(lines[index][2:])
                index += 1
            value = '\n'.join(block).strip()
            if not value:
                raise ValueError(f'line {number}: empty value')
        else:
            value = parse_scalar(value, number)
        fields[key] = Field(value, number)
    return fields, end + 1


def prose_lines(text):
    """Yields (line number, line) for the description and the body, without fenced blocks and inline code"""
    fields, body = parse_frontmatter(text)
    lines = text.split('\n')
    selected = []
    if 'description' in fields:
        first = fields['description'].line - 1
        last = min([field.line - 1 for field in fields.values() if field.line - 1 > first] + [body - 1])
        inline = lines[first].split(':', 1)[1].strip().strip('"')
        selected += [(first + 1, inline)] + [(i + 1, lines[i]) for i in range(first + 1, last)]
    fence = None
    for index in range(body, len(lines)):
        match = FENCE.match(lines[index])
        if fence:
            if match and match.group(1).startswith(fence) and not lines[index].strip(' \t`~'):
                fence = None
        elif match:
            fence = match.group(1)
        else:
            selected.append((index + 1, lines[index]))
    return [(number, INLINE_CODE.sub('`code`', line)) for number, line in selected]


# Checks: each returns a list of violations

def asset_name(asset):
    """The name that the path gives: the file stem of an agent, the directory of a skill"""
    parts = asset.path.split('/')
    return parts[-1][:-len('.md')] if asset.kind == 'agent' else parts[-2]


def asset_category(asset):
    return asset.path.split('/')[2 if asset.kind == 'agent' else 1]


def check_path(asset):
    root = 'agents/claude' if asset.kind == 'agent' else 'skills'
    tail = r'[^/]+\.md' if asset.kind == 'agent' else r'[^/]+/SKILL\.md'
    match = re.fullmatch(rf'{root}/([^/]+)/(?:specialists/)?{tail}', asset.path)
    if not match:
        return [f'the path is not {root}/<category>/[specialists/]<asset>']
    if match.group(1) not in CATEGORIES[asset.kind]:
        return [f'unknown {asset.kind} category {match.group(1)}']
    return []


def check_keys(asset):
    fields, _ = parse_frontmatter(asset.text)
    known, required = (
        (AGENT_KEYS, ['name', 'description', 'tools']) if asset.kind == 'agent'
        else (SKILL_KEYS, ['name', 'description'])
    )
    found = [f'missing key {key}' for key in required if key not in fields]
    for key, (value, line) in fields.items():
        if key not in known:
            found.append(f'line {line}: unknown {asset.kind} key {key}')
        elif isinstance(value, list) and key not in LIST_KEYS:
            found.append(f'line {line}: {key} is a list; quote the value')
        elif key in BOOLEAN_KEYS and value not in ('true', 'false'):
            found.append(f'line {line}: {key} must be true or false')
    return found


def check_name(asset):
    fields, _ = parse_frontmatter(asset.text)
    if 'name' not in fields:
        return []
    name, line = fields['name']
    found = []
    if name != asset_name(asset):
        found.append(f'line {line}: name {name} does not match the path name {asset_name(asset)}')
    if not KEBAB_CASE.fullmatch(str(name)):
        found.append(f'line {line}: name is not kebab-case')
    if asset.kind == 'agent' and len(name) > MAX_AGENT_NAME:
        found.append(f'line {line}: name is longer than {MAX_AGENT_NAME} characters')
    return found


def check_tools(asset):
    fields, _ = parse_frontmatter(asset.text)
    keys, separator = (
        (('tools', 'disallowedTools'), r'\s*,\s*') if asset.kind == 'agent'
        else (('allowed-tools', 'disallowed-tools'), r'[\s,]+')
    )
    found = []
    for key in keys:
        if key not in fields:
            continue
        value, line = fields[key]
        tools = value if isinstance(value, list) else re.split(separator, value)
        for tool, count in Counter(tools).items():
            if tool not in TOOLS:
                found.append(f'line {line}: unknown tool {tool!r} in {key}')
            if count > 1:
                found.append(f'line {line}: duplicate tool {tool} in {key}')
    return found


def check_repo_rules(asset):
    fields, _ = parse_frontmatter(asset.text)
    if asset.kind == 'skill':
        return [f'line {fields["color"].line}: color is not a skill key'] if 'color' in fields else []
    values = {key: field.value for key, field in fields.items()}
    found = []
    if values.get('model') != 'inherit':
        found.append('model must be inherit')
    color = COLORS.get(asset_category(asset))
    if values.get('color') != color:
        found.append(f'color must be {color}, the color of the category')
    if 'memory' in values:
        found.append(f'line {fields["memory"].line}: agents have no memory')
    return found


def check_description_length(asset):
    fields, _ = parse_frontmatter(asset.text)
    if asset.kind == 'skill' and 'description' in fields:
        value, line = fields['description']
        if len(value) > MAX_SKILL_DESCRIPTION:
            return [f'line {line}: description is longer than {MAX_SKILL_DESCRIPTION} characters']
    return []


def check_bold(asset):
    return [f'line {number}: bold text' for number, line in prose_lines(asset.text) if BOLD.search(line)]


def check_trailing_period(asset):
    return [f'line {number}: trailing period' for number, line in prose_lines(asset.text)
            if TRAILING_PERIOD.search(line)]


def check_blank_lines(asset):
    blank = {number for number, line in prose_lines(asset.text) if not line.strip()}
    return [f'line {number}: consecutive blank lines' for number in sorted(blank) if number - 1 in blank]


def check_final_newline(asset):
    """.editorconfig sets insert_final_newline = false for the assets"""
    return ['the file ends with a newline'] if asset.text.endswith('\n') else []


def check_fences(asset):
    """An open fence would hide the rest of the file from the format checks"""
    _, body = parse_frontmatter(asset.text)
    fence = None
    for number, line in enumerate(asset.text.split('\n')[body:], body + 1):
        match = FENCE.match(line)
        if not match:
            continue
        if fence is None:
            fence = (match.group(1), number)
        elif match.group(1).startswith(fence[0]) and not line.strip(' \t`~'):
            fence = None
    return [f'line {fence[1]}: the code fence is not closed'] if fence else []


CHECKS = [
    check_path, check_keys, check_name, check_tools, check_repo_rules, check_description_length,
    check_bold, check_trailing_period, check_blank_lines, check_final_newline, check_fences,
]


def check_preloaded_skills(asset, skill_names):
    fields, _ = parse_frontmatter(asset.text)
    if asset.kind != 'agent' or 'skills' not in fields:
        return []
    value, line = fields['skills']
    if not isinstance(value, list):
        return [f'line {line}: skills must be a list']
    return [f'line {line}: skill {name} is not in this repo' for name in value if name not in skill_names]


def check_unique_names(assets):
    counts = Counter((asset.kind, asset_name(asset)) for asset in assets)
    return [f'{count} {kind}s have the name {name}' for (kind, name), count in counts.items() if count > 1]


def readme_section(readme, title):
    """Returns the (line number, line) pairs of a level 2 section"""
    lines = list(enumerate(readme.split('\n'), 1))
    starts = [index for index, (_, line) in enumerate(lines) if line == f'## {title}']
    if len(starts) != 1:
        raise ValueError(f'README.md must have one section {title}')
    section = []
    for number, line in lines[starts[0] + 1:]:
        if line.startswith('## '):
            break
        section.append((number, line))
    return section


def check_catalog(readme, assets, kind):
    """Compares the catalog of one asset kind with the assets: names, headings, and preloaded skills"""
    found, entries, heading = [], [], None
    for number, line in readme_section(readme, f'{kind.capitalize()}s'):
        if line.startswith('### '):
            heading = line[4:].strip()
        elif heading and line.startswith('- '):
            match = CATALOG_ENTRY.match(line)
            if match:
                entries.append(CatalogEntry(match.group(1), heading, re.findall(r'\[([\w-]+)\]', match.group(2)), number))
            else:
                found.append(f'line {number}: malformed catalog entry')
    expected = {asset_name(asset): asset for asset in assets if asset.kind == kind}
    counts = Counter(entry.name for entry in entries)
    found += [f'{kind} {name} is not in the catalog' for name in expected if name not in counts]
    found += [f'{kind} {name} is in the catalog {count} times' for name, count in counts.items() if count > 1]
    for entry in entries:
        asset = expected.get(entry.name)
        if asset is None:
            found.append(f'line {entry.line}: {kind} {entry.name} does not exist')
            continue
        category_heading = README_HEADINGS.get(asset_category(asset))
        if entry.heading != category_heading:
            found.append(f'line {entry.line}: {entry.name} must be under {category_heading}')
        if kind == 'agent':
            fields, _ = parse_frontmatter(asset.text)
            skills = fields['skills'].value if 'skills' in fields else []
            if entry.skills != skills:
                found.append(f'line {entry.line}: the tags of {entry.name} do not match its skills')
    return found


def check_whats_new(readme):
    count = sum(line.startswith('- ') for _, line in readme_section(readme, "What's New"))
    return [] if 1 <= count <= MAX_WHATS_NEW else [f"What's New has {count} entries, expected 1 to {MAX_WHATS_NEW}"]


# Lint of the repo

def read_asset(kind, path):
    return Asset(kind, path.relative_to(REPO_ROOT).as_posix(), path.read_text(encoding='utf-8'))


ASSETS = [
    read_asset(kind, path)
    for kind, pattern in (('agent', '*.md'), ('skill', 'SKILL.md'))
    for path in sorted((REPO_ROOT / f'{kind}s').rglob(pattern))
]
SKILL_NAMES = {asset_name(asset) for asset in ASSETS if asset.kind == 'skill'}
each_asset = pytest.mark.parametrize('asset', ASSETS, ids=lambda asset: asset.path)


def assert_clean(violations):
    assert not violations, '\n' + '\n'.join(violations)


@pytest.fixture(scope='module')
def readme():
    return (REPO_ROOT / 'README.md').read_text(encoding='utf-8')


def test_discovery_finds_both_kinds():
    assert {asset.kind for asset in ASSETS} == {'agent', 'skill'}


@each_asset
def test_asset_frontmatter_parses(asset):
    parse_frontmatter(asset.text)


@each_asset
@pytest.mark.parametrize('check', CHECKS, ids=lambda check: check.__name__)
def test_asset(check, asset):
    assert_clean(check(asset))


@each_asset
def test_asset_preloaded_skills(asset):
    assert_clean(check_preloaded_skills(asset, SKILL_NAMES))


def test_asset_names_are_unique():
    assert_clean(check_unique_names(ASSETS))


@pytest.mark.parametrize('kind', ['agent', 'skill'])
def test_readme_catalog(readme, kind):
    assert_clean(check_catalog(readme, ASSETS, kind))


def test_readme_whats_new(readme):
    assert_clean(check_whats_new(readme))


@pytest.mark.parametrize('kind', ['agent', 'skill'])
def test_official_validator(kind, tmp_path):
    """Applies the rules of the installed Claude Code version; it does not report unknown keys or tools

    The validator finds a skill only at skills/<name>/SKILL.md and silently ignores the category directories, so it
    runs on a copy in the layout that Claude Code loads
    """
    claude = shutil.which('claude')
    if claude is None:
        pytest.skip('claude is not on PATH')
    target = tmp_path / f'{kind}s'
    target.mkdir()
    for asset in ASSETS:
        if asset.kind == kind:
            name = f'{asset_name(asset)}.md' if kind == 'agent' else f'{asset_name(asset)}/SKILL.md'
            (target / name).parent.mkdir(exist_ok=True)
            (target / name).write_text(asset.text, encoding='utf-8')
    result = subprocess.run(
        [claude, 'plugin', 'validate', '--strict', str(target)],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60,
    )
    output = result.stdout.decode('utf-8', 'replace')
    assert result.returncode == 0, f'spec constants checked at {SPEC_VERSION}\n{output}'


# Tests of the lint: a check that reports nothing can be a broken check

def make_agent(extra='', body='Text', path='agents/claude/analysis/sample.md', **overrides):
    fields = {'name': 'sample', 'description': 'Text', 'tools': 'Bash, Read', 'model': 'inherit', 'color': 'orange'}
    fields.update(overrides)
    lines = [f'{key}: {value}' for key, value in fields.items() if value is not None]
    return Asset('agent', path, '\n'.join(['---'] + lines + ([extra] if extra else []) + ['---', body]))


def make_skill(extra='', body='Text', path='skills/workflow/sample/SKILL.md', **overrides):
    fields = {'name': 'sample', 'description': 'Text'}
    fields.update(overrides)
    lines = [f'{key}: {value}' for key, value in fields.items() if value is not None]
    return Asset('skill', path, '\n'.join(['---'] + lines + ([extra] if extra else []) + ['---', body]))


@pytest.mark.parametrize('value, expected', [
    ('plain text', 'plain text'),
    ('"[a] | b: c"', '[a] | b: c'),
    ('|\n  one\n\n  two', 'one\n\ntwo'),
    ('[a-b, c]', ['a-b', 'c']),
])
def test_parser_accepts(value, expected):
    fields, body = parse_frontmatter(f'---\nkey: {value}\nlast: x\n---\nbody')
    assert fields['key'] == Field(expected, 2)
    assert fields['last'].value == 'x'
    assert body == 4 + value.count('\n')


@pytest.mark.parametrize('text, message', [
    ('\n---\nkey: x\n---', 'line 1: the file must start'),
    ('---\nkey: x', 'line 1: the frontmatter has no closing'),
    ('---\nkey: x\nkey: y\n---', 'line 3: duplicate key'),
    ('---\nkey: |\n\ttext\n---', 'line 3: indent the block'),
    ('---\nkey: |\nlast: x\n---', 'line 2: empty value'),
    ('---\nkey:\n---', 'line 2: empty value'),
    ('---\nkey:x\n---', 'line 2: expected'),
    ('---\nkey: x\n  - nested\n---', 'line 3: expected'),
    ('---\nkey: >\n  text\n---', 'line 2: unsupported'),
    ("---\nkey: 'x'\n---", 'line 2: unsupported'),
    ('---\nkey: a: b\n---', 'line 2: unsupported'),
    ('---\nkey: a #b\n---', 'line 2: unsupported'),
    ('---\nkey: "a" b\n---', 'line 2: malformed or unsupported double-quoted'),
    ('---\nkey: [a] [b]\n---', 'line 2: malformed inline list'),
])
def test_parser_rejects(text, message):
    with pytest.raises(ValueError, match=re.escape(message)):
        parse_frontmatter(text)


@pytest.mark.parametrize('check, asset, message', [
    (check_path, make_agent(path='agents/analysis/sample.md'), 'the path is not'),
    (check_path, make_agent(path='agents/claude/analysis/other/sample.md'), 'the path is not'),
    (check_path, make_agent(path='agents/claude/workflow/sample.md'), 'unknown agent category'),
    (check_path, make_skill(path='skills/workflow/sample/skill.md'), 'the path is not'),
    (check_path, make_skill(path='skills/other/sample/SKILL.md'), 'unknown skill category'),
    (check_keys, make_agent(tools=None), 'missing key tools'),
    (check_keys, make_agent('allowed-tools: Bash'), 'line 7: unknown agent key'),
    (check_keys, make_skill(description=None), 'missing key description'),
    (check_keys, make_skill('tools: Bash'), 'line 4: unknown skill key'),
    (check_keys, make_skill('argument-hint: [scope]'), 'line 4: argument-hint is a list'),
    (check_keys, make_skill('user-invocable: no'), 'line 4: user-invocable must be'),
    (check_name, make_agent(name='other'), 'line 2: name other does not match'),
    (check_name, make_skill(name='other'), 'line 2: name other does not match'),
    (check_name, make_agent(name='Sample_1'), 'line 2: name is not kebab-case'),
    (check_name, make_agent(name='a' * 257), 'line 2: name is longer'),
    (check_tools, make_agent(tools='Bash, Raed'), "line 4: unknown tool 'Raed'"),
    (check_tools, make_agent(tools='Bash Read'), "line 4: unknown tool 'Bash Read'"),
    (check_tools, make_agent(tools='Bash, Read, Bash'), 'line 4: duplicate tool Bash'),
    (check_tools, make_skill('allowed-tools: Bash Raed'), "line 4: unknown tool 'Raed'"),
    (check_repo_rules, make_agent(model='opus'), 'model must be inherit'),
    (check_repo_rules, make_agent(model=None), 'model must be inherit'),
    (check_repo_rules, make_agent(color='red'), 'color must be orange'),
    (check_repo_rules, make_agent('memory: user'), 'line 7: agents have no memory'),
    (check_repo_rules, make_skill('color: red'), 'line 4: color is not a skill key'),
    (check_description_length, make_skill(description='a' * 1537), 'line 3: description is longer'),
    (check_bold, make_agent(body='Some **bold** text'), 'line 8: bold'),
    (check_bold, make_agent(body='Some __bold__ text'), 'line 8: bold'),
    (check_bold, make_skill(description='|\n  Some **bold** text'), 'line 4: bold'),
    (check_trailing_period, make_agent(body='- Text.'), 'line 8: trailing period'),
    (check_trailing_period, make_agent(body='Run `x`.'), 'line 8: trailing period'),
    (check_trailing_period, make_agent(body='```\nx\n```\nText.'), 'line 11: trailing period'),
    (check_trailing_period, make_skill(description='"Text."'), 'line 3: trailing period'),
    (check_trailing_period, make_skill(description='|\n  One.\n  Two'), 'line 4: trailing period'),
    (check_blank_lines, make_agent(body='One\n\n\nTwo'), 'line 10: consecutive blank lines'),
    (check_final_newline, make_agent(body='Text\n'), 'the file ends with a newline'),
    (check_fences, make_agent(body='```\nx'), 'line 8: the code fence is not closed'),
])
def test_check_reports(check, asset, message):
    violations = check(asset)
    assert len(violations) >= 1
    assert any(message in violation for violation in violations), violations


@pytest.mark.parametrize('asset', [
    make_agent(),
    make_agent(path='agents/claude/analysis/specialists/sample.md'),
    make_agent(tools='[Bash, Read]'),
    make_skill('allowed-tools: Bash, Read\nuser-invocable: false'),
    make_skill(description='a' * 1536),
    make_agent(body='Use `**/x/**` and `a.`\nWait ...\n2 ** 3 ** 4\nUse snake__case__name'),
    make_agent(body='One\n\nTwo\n\n```\n**x**\n\n\nEnd.\n```\n\nThree'),
    make_agent(body='````\n```\nEnd.\n````'),
], ids=['agent', 'specialist', 'tool-list', 'skill', 'longest-description', 'inline', 'fenced', 'nested-fence'])
def test_checks_accept(asset):
    assert [violation for check in CHECKS for violation in check(asset)] == []


def test_preloaded_skills_reports():
    assert check_preloaded_skills(make_agent('skills: [known]'), {'known'}) == []
    assert 'skill lost is not' in check_preloaded_skills(make_agent('skills: [known, lost]'), {'known'})[0]
    assert 'must be a list' in check_preloaded_skills(make_agent('skills: known'), {'known'})[0]


def test_unique_names_reports():
    specialist = make_agent(path='agents/claude/analysis/specialists/sample.md')
    assert check_unique_names([make_agent(), make_skill()]) == []
    assert check_unique_names([make_agent(), specialist]) == ['2 agents have the name sample']


@pytest.mark.parametrize('catalog, message', [
    ('### Analysis\n- **sample** `[known]` - Text', None),
    ('### Analysis', 'agent sample is not in the catalog'),
    ('### Analysis\n- **sample** `[known]` - Text\n- **sample** `[known]` - Text', 'in the catalog 2 times'),
    ('### Analysis\n- **sample** `[known]` - Text\n- **lost** - Text', 'line 4: agent lost does not exist'),
    ('### Workflow\n- **sample** `[known]` - Text', 'line 3: sample must be under Analysis'),
    ('### Analysis\n- **sample** - Text', 'line 3: the tags of sample'),
    ('### Analysis\n- sample: Text', 'line 3: malformed catalog entry'),
])
def test_catalog_reports(catalog, message):
    violations = check_catalog(f'## Agents\n{catalog}\n## End', [make_agent('skills: [known]')], 'agent')
    if message is None:
        assert violations == []
    else:
        assert any(message in violation for violation in violations), violations


@pytest.mark.parametrize('count, valid', [(0, False), (1, True), (5, True), (6, False)])
def test_whats_new_reports(count, valid):
    readme = "## What's New\n" + '- Text\n' * count + '## End\n- Other'
    assert (check_whats_new(readme) == []) is valid
