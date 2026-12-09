"""Tests for skills/workflow/change-report/scripts/census.py and the rules it loads from rules.tsv

Source: skills/workflow/change-report/SKILL.md (Scope, Step 1, Step 2 record format and decisions),
skills/workflow/change-report/rules.tsv (its header comments) and the contracts stated in census.py
docstrings and comments
Written: 2026-12-07

Gaps and assumptions
- the exception that counts a script outside every project when the tree holds no other source comes only
  from census.py (Census.other_source comment); SKILL.md says scripts count only inside a project
- lower() folds ASCII only: derived from census.py TO_LOWER; rules.tsv says only "lowercased path"
- the git-not-on-PATH error comes only from census.py, which reports it as git not found
- the empty tree hash is the SHA-1 one: the test repositories use Git's default object format
- G records of one kind sort by UTF-8 byte order: derived from census.py byte_order(); SKILL.md says only
  "already in final order"
- the git failure paths need git itself to fail: git grep exits 128 on an invalid ERE, and git diff --numstat exits
  128 on a missing blob while --name-status still succeeds; both are observed Git behavior, not documented contracts
"""
import errno
import os
import re
import shutil

import pytest

from conftest import run_script

EMPTY_TREE_SHA1 = '4b825dc642cb6eb9a060e54bf8d69288fbee4904'


@pytest.fixture(scope='session')
def rules(census, rules_path):
    return census.load_rules(rules_path)


@pytest.fixture(scope='session')
def match(census, rules):
    """The rule predicates as census.py main() builds them"""
    return {key: re.compile(rules.get(key, '')).search for key in census.RULE_KEYS}


def make_census(census, match, tree, sdk=(), marked=()):
    result = census.Census(match, set(marked))
    result.find_projects(sorted(tree, key=census.byte_order), set(sdk))
    return result


def diff_lines(changes):
    """Turns (status, path, added, removed) tuples into git --name-status and --numstat lines"""
    status = ['%s\t%s' % (state, path) for state, path, _, _ in changes]
    numstat = ['%s\t%s\t%s' % (added, removed, path) for _, path, added, removed in changes]
    return status, numstat


def classify(census, match, tree, changes, sdk=(), marked=()):
    return make_census(census, match, tree, sdk, marked).classify(*diff_lines(changes))


def groups_of(rows):
    """Maps each counted path to its (group, kind)"""
    return {row[5]: (row[0], row[1]) for row in rows}


def records(stdout):
    return [line.split('\t') for line in stdout.decode('utf-8').split('\n')[:-1]]


def records_of(stdout, kind):
    return [record[1:] for record in records(stdout) if record[0] == kind]


def metadata(stdout):
    return dict(records_of(stdout, 'M'))


# ---- path helpers ----

def test_byte_order_sorts_uppercase_before_lowercase_and_ascii_before_accents(census):
    # group order must not depend on locale; UTF-8 byte order is the same everywhere
    assert sorted(['b', 'é', 'B', 'a'], key=census.byte_order) == ['B', 'a', 'b', 'é']


@pytest.mark.parametrize('text, lowered', [
    ('Src/App.CS', 'src/app.cs'),
    ('ÉCOLE.cs', 'École.cs'),
    ('', ''),
])
def test_lower_folds_ascii_letters_only(census, text, lowered):
    # ASSUMPTION: per census.py TO_LOWER, rules see ASCII-lowercased paths, independent of locale
    assert census.lower(text) == lowered


@pytest.mark.parametrize('path, name', [('a/b/c.cs', 'c.cs'), ('c.cs', 'c.cs')])
def test_base_returns_last_path_component(census, path, name):
    # manifest rules match the file name only
    assert census.base(path) == name


@pytest.mark.parametrize('path, directory', [('a/b/c.cs', 'a/b'), ('a/c.cs', 'a'), ('c.cs', '.')])
def test_parent_returns_directory_or_dot_at_root(census, path, directory):
    # '.' is the root directory key of a root manifest
    assert census.parent(path) == directory


@pytest.mark.parametrize('prefix, path, expected', [
    ('src/app', 'src/app/x.cs', 'src/app'),
    ('src/app', 'src/app/deep/x.cs', 'src/app'),
    ('src/app', 'src/lib/y.cs', 'src'),
    ('src/a', 'src/ab/x.cs', 'src'),
    ('src', 'lib/z.cs', '.'),
    ('src', 'z.cs', '.'),
    ('.', 'src/x.cs', '.'),
])
def test_common_prefix_shrinks_to_shared_directory(census, prefix, path, expected):
    # directory grouping starts below the common prefix of the touched files, by whole components
    assert census.common_prefix(prefix, path) == expected


@pytest.mark.parametrize('prefix, path, group', [
    ('.', 'x.cs', '(root)'),
    ('.', 'src/app/x.cs', 'src'),
    ('src', 'src/app/x.cs', 'src/app'),
    ('src', 'src/x.cs', 'src'),
])
def test_directory_group_is_first_directory_below_prefix(census, prefix, path, group):
    # SKILL.md: one row per directory below the common prefix of the touched files
    assert census.directory_group(prefix, path) == group


# ---- G and T records ----

def test_group_record_sums_counts_per_change_kind(census):
    # every G number is copied verbatim into the report, so each must be exact
    rows = [['src', 1, 'M', '3', '1', 'src/a.cs'], ['src', 1, 'R', '0', '0', 'src/b.cs'],
            ['src', 1, 'A', '7', '0', 'src/c.cs'], ['src', 1, 'D', '0', '4', 'src/d.cs']]
    assert census.group_records(rows)[0] == 'G\tsrc\tsource\t4\t1\t1\t1\t1\t10\t5'


def test_group_records_put_source_then_test_project_then_tests(census):
    # SKILL.md: test rows sort last
    rows = [['Tests', 3, 'A', '1', '0', 't/a_test.py'], ['App.Tests', 2, 'M', '1', '0', 'x/a.cs'],
            ['zeta', 1, 'M', '1', '0', 'zeta/a.cs']]
    assert [record.split('\t')[1:3] for record in census.group_records(rows)[:-1]] == [
        ['zeta', 'source'], ['App.Tests', 'test-project'], ['Tests', 'tests']]


def test_group_records_of_one_kind_sort_by_byte_order(census):
    # ASSUMPTION: per census.py byte_order(), the row order is locale independent
    rows = [[group, 1, 'M', '1', '0', group + '/a.cs'] for group in ('beta', 'éclair', 'Zeta', 'alpha')]
    assert [record.split('\t')[1] for record in census.group_records(rows)[:-1]] == ['Zeta', 'alpha', 'beta', 'éclair']


def test_total_record_sums_every_group(census):
    # the Total line under the table is the sum of all rows
    rows = [['a', 1, 'A', '2', '0', 'a/x.cs'], ['b', 1, 'D', '0', '3', 'b/y.cs'], ['Tests', 3, 'M', '1', '1', 't/z.cs']]
    assert census.group_records(rows)[-1] == 'T\tTotal\t-\t3\t1\t1\t1\t0\t3\t4'


def test_no_rows_give_only_zero_total(census):
    # SKILL.md: no G record means no source files changed
    assert census.group_records([]) == ['T\tTotal\t-\t0\t0\t0\t0\t0\t0\t0']


# ---- rules.tsv loading ----

def write_rules(tmp_path, content):
    path = tmp_path / 'rules.tsv'
    path.write_bytes(content)
    return str(path)


def test_load_rules_joins_lines_of_one_key_with_bar(census, tmp_path):
    # rules.tsv: several lines of one key are OR-ed
    path = write_rules(tmp_path, b'source\t\\.cs$\nsource\t\\.sql$\nscript\t\\.sh$\n')
    assert census.load_rules(path) == {'source': '\\.cs$|\\.sql$', 'script': '\\.sh$'}


def test_load_rules_skips_comments_and_blank_lines(census, tmp_path):
    # the header comments of rules.tsv are documentation, not rules
    path = write_rules(tmp_path, b'# comment\tnot a rule\n\nsource\t\\.cs$\n')
    assert census.load_rules(path) == {'source': '\\.cs$'}


def test_load_rules_ignores_byte_order_mark(census, tmp_path):
    # an editor-added BOM must not corrupt the first key
    path = write_rules(tmp_path, b'\xef\xbb\xbfsource\t\\.cs$\n')
    assert census.load_rules(path) == {'source': '\\.cs$'}


def test_load_rules_ignores_crlf_line_endings(census, tmp_path):
    # a carriage return left in a value would break every '$'-anchored regex
    path = write_rules(tmp_path, b'source\t\\.cs$\r\nscript\t\\.sh$\r\n')
    assert census.load_rules(path) == {'source': '\\.cs$', 'script': '\\.sh$'}


def test_shipped_rules_define_every_key(census, rules):
    # a missing key compiles to an empty regex, which matches every path
    assert sorted(rules) == sorted(census.RULE_KEYS + ('test-sdk',))


def test_require_rules_rejects_a_missing_key(census, rules):
    # a missing key would compile to an empty regex, which matches every path
    incomplete = {key: value for key, value in rules.items() if key != 'test-sdk'}
    census.require_rules(rules)
    with pytest.raises(census.CensusError, match='test-sdk'):
        census.require_rules(incomplete)


# ---- rules.tsv matching ----

@pytest.mark.parametrize('key, path, expected', [
    ('source', 'src/app.cs', True),
    ('source', 'db/schema.sql', True),
    ('source', 'web/site.scss', True),
    ('source', 'views/index.cshtml', True),
    ('source', 'readme.md', False),
    ('source', 'appsettings.json', False),
    ('source', 'package-lock.json', False),
    ('source', 'src/app.cs.bak', False),
    ('script', 'tools/run.sh', True),
    ('script', 'build.ps1', True),
    ('script', 'src/app.cs', False),
    ('script-exclude', 'scripts/run.sh', True),
    ('script-exclude', 'app/build/run.sh', True),
    ('script-exclude', '.github/run.sh', True),
    ('script-exclude', 'app/run.sh', False),
    ('script-exclude', 'app/mybuild/run.sh', False),
    ('exclude', 'node_modules/x/index.js', True),
    ('exclude', 'go/vendor/x/a.go', True),
    ('exclude', 'src/vendors.js', False),
    ('generated', 'ui/form1.designer.cs', True),
    ('generated', 'obj/app.g.cs', True),
    ('generated', 'api/svc_pb2.py', True),
    ('generated', 'web/app.min.js', True),
    ('generated', 'web/client.generated.ts', True),
    ('generated', 'web/client-generated.ts', True),
    ('generated', 'web/generator.ts', False),
    ('manifest', 'app.csproj', True),
    ('manifest', 'package.json', True),
    ('manifest', 'pyproject.toml', True),
    ('manifest', 'go.mod', True),
    ('manifest', 'my-package.json', False),
    ('manifest-root', 'cmakelists.txt', True),
    ('dotnet-manifest', 'app.fsproj', True),
    ('dotnet-manifest', 'package.json', False),
    ('test-project', 'app.tests', True),
    ('test-project', 'app.unittests', True),
    ('test-project', 'web-e2e', True),
    ('test-project', 'tests', True),
    ('test-project', 'contest', False),
    ('test-path', 'tests/a.py', True),
    ('test-path', 'pkg/a_test.go', True),
    ('test-path', 'web/a.spec.ts', True),
    ('test-path', 'pkg/test_util.py', True),
    ('test-path', 'pkg/testing.py', False),
    ('test-name', 'src/FooTest.cs', True),
    ('test-name', 'src/FooTests.java', True),
    ('test-name', 'src/footest.cs', False),
    ('test-name', 'src/Latest.cs', False),
])
def test_rule_matches_paths_as_documented(match, key, path, expected):
    # rules.tsv keys match the lowercased path, except test-name, which matches the path as-is
    assert bool(match[key](path)) is expected


# ---- project detection ----

def test_tree_without_manifest_has_no_project(census, match):
    # without a manifest the repo is one project grouped by directory
    assert make_census(census, match, ['src/a.cs', 'README.md']).label == {}


def test_root_manifest_is_labelled_root(census, match):
    # a root project needs a readable row name
    assert make_census(census, match, ['package.json', 'src/a.js']).label == {'.': '(root)'}


def test_nested_manifest_is_labelled_by_directory(census, match):
    # a non-.NET project row is named after its directory
    assert make_census(census, match, ['web/package.json']).label == {'web': 'web'}


def test_dotnet_project_is_labelled_by_project_file_name(census, match):
    # a .NET project row is named after its project file, in its original case
    assert make_census(census, match, ['src/Api/Api.Web.csproj']).label == {'src/Api': 'Api.Web'}


@pytest.mark.parametrize('path, label', [
    ('CMakeLists.txt', {'.': '(root)'}),
    ('lib/CMakeLists.txt', {}),
])
def test_cmakelists_is_manifest_only_at_root(census, match, path, label):
    # nested CMakeLists.txt files are subdirectories of one build, not projects
    assert make_census(census, match, [path]).label == label


def test_manifest_in_excluded_directory_is_ignored(census, match):
    # dependencies under node_modules are not projects of the repo
    assert make_census(census, match, ['node_modules/x/package.json']).label == {}


def test_project_named_like_tests_is_test_project(census, match):
    # SKILL.md: a dedicated test project in any stack is a test-project row
    result = make_census(census, match, ['src/App/App.csproj', 'tests/App.Tests/App.Tests.csproj'])
    assert result.test_projects == {'tests/App.Tests'}


def test_two_dotnet_project_files_in_one_directory_label_by_first_in_byte_order(census, match):
    # one directory is one row, so its label must not depend on which project file the listing yields last
    result = make_census(census, match, ['src/App/App.csproj', 'src/App/Zeta.csproj'])
    assert result.label == {'src/App': 'App'}


def test_project_file_with_test_sdk_is_test_project(census, match):
    # a .NET test project need not carry a test-like name
    result = make_census(census, match, ['src/App/App.csproj', 'src/Checks/Checks.csproj'],
                         sdk=['src/Checks/Checks.csproj'])
    assert result.test_projects == {'src/Checks'}


# ---- file classification ----

def test_single_project_groups_by_first_directory_below_common_prefix(census, match):
    # SKILL.md: otherwise one row per directory below the common prefix of the touched files
    changes = [('M', 'src/app/a.cs', 1, 0), ('M', 'src/lib/deep/b.cs', 1, 0), ('M', 'src/c.cs', 1, 0)]
    rows, _ = classify(census, match, [path for _, path, _, _ in changes], changes)
    assert groups_of(rows) == {'src/app/a.cs': ('src/app', 1), 'src/lib/deep/b.cs': ('src/lib', 1),
                               'src/c.cs': ('src', 1)}


def test_single_project_root_file_groups_as_root(census, match):
    # a file at the root has no directory row of its own
    rows, _ = classify(census, match, ['a.cs'], [('M', 'a.cs', 1, 0)])
    assert groups_of(rows) == {'a.cs': ('(root)', 1)}


def test_multiple_projects_group_by_nearest_project(census, match):
    # SKILL.md: nearest manifest wins, a nested project is a row of its own
    tree = ['package.json', 'src/a.js', 'packages/ui/package.json', 'packages/ui/b.js']
    rows, _ = classify(census, match, tree, [('M', 'src/a.js', 1, 0), ('M', 'packages/ui/b.js', 1, 0)])
    assert groups_of(rows) == {'src/a.js': ('(root)', 1), 'packages/ui/b.js': ('packages/ui', 1)}


def test_file_outside_every_project_groups_as_no_project(census, match):
    # with project grouping a stray file still needs a row
    tree = ['api/package.json', 'web/package.json', 'shared/c.js']
    rows, _ = classify(census, match, tree, [('M', 'shared/c.js', 1, 0)])
    assert groups_of(rows) == {'shared/c.js': ('(no project)', 1)}


def test_file_in_test_project_groups_under_project_as_test_project(census, match):
    # SKILL.md: a dedicated test project is a test-project row
    tree = ['src/App/App.csproj', 'tests/App.Tests/App.Tests.csproj', 'tests/App.Tests/OrderTests.cs']
    rows, _ = classify(census, match, tree, [('M', 'tests/App.Tests/OrderTests.cs', 1, 0)])
    assert groups_of(rows) == {'tests/App.Tests/OrderTests.cs': ('App.Tests', 2)}


@pytest.mark.parametrize('tree', [
    ['src/a.go', 'src/a_test.go'],
    ['api/package.json', 'web/package.json', 'src/a.go', 'src/a_test.go'],
])
def test_test_file_outside_test_project_groups_as_tests(census, match, tree):
    # SKILL.md: every other test file lands in the single Tests row, in both groupings
    rows, _ = classify(census, match, tree, [('M', 'src/a_test.go', 1, 0)])
    assert groups_of(rows) == {'src/a_test.go': ('Tests', 3)}


def test_only_project_named_like_tests_groups_by_directory_as_source(census, match):
    # SKILL.md: test-project rows exist only with project grouping; a lone project groups by directory
    tree = ['App.Tests/App.Tests.csproj', 'App.Tests/OrderService.cs']
    rows, _ = classify(census, match, tree, [('M', 'App.Tests/OrderService.cs', 1, 0)])
    assert groups_of(rows) == {'App.Tests/OrderService.cs': ('App.Tests', 1)}


@pytest.mark.parametrize('path, group', [('src/OrderTests.cs', ('Tests', 3)), ('src/ordertests.cs', ('src', 1))])
def test_test_name_rule_matches_case_sensitively(census, match, path, group):
    # rules.tsv: test-name matches the path as-is, so only a capitalized Tests suffix marks a test file
    rows, _ = classify(census, match, [path], [('M', path, 1, 0)])
    assert groups_of(rows) == {path: group}


def test_test_file_does_not_widen_common_prefix_of_source_files(census, match):
    # a test file lands in Tests, so it must not pull the source rows up to a shallower directory
    tree = ['pyproject.toml', 'src/app/a.py', 'tests/test_a.py']
    changes = [('M', 'src/app/a.py', 1, 0), ('M', 'tests/test_a.py', 1, 0)]
    rows, _ = classify(census, match, tree, changes)
    assert groups_of(rows) == {'src/app/a.py': ('src/app', 1), 'tests/test_a.py': ('Tests', 3)}


@pytest.mark.parametrize('path', ['README.md', 'config/appsettings.json', 'ui/Form1.Designer.cs', 'vendor/x/a.go'])
def test_non_source_file_is_excluded(census, match, path):
    # SKILL.md: config, docs, generated and vendored files are excluded and only counted
    rows, excluded = classify(census, match, [path], [('M', path, 1, 0)])
    assert (rows, excluded) == ([], 1)


def test_binary_change_is_excluded(census, match):
    # git reports no line counts for binary files, so they cannot be summed
    rows, excluded = classify(census, match, ['src/blob.cs'], [('M', 'src/blob.cs', '-', '-')])
    assert (rows, excluded) == ([], 1)


def test_status_line_without_numstat_line_is_excluded(census, match):
    # ASSUMPTION: per census.py classify(), a file with no line counts is treated as binary rather than crashing
    result = make_census(census, match, ['src/a.cs', 'src/b.cs'])
    rows, excluded = result.classify(['M\tsrc/a.cs', 'M\tsrc/b.cs'], ['1\t0\tsrc/a.cs'])
    assert (rows, excluded) == ([['src', 1, 'M', '1', '0', 'src/a.cs']], 1)


def test_file_marked_by_git_attributes_is_excluded(census, match):
    # linguist-generated and linguist-vendored attributes override the extension
    rows, excluded = classify(census, match, ['src/a.cs'], [('M', 'src/a.cs', 1, 0)], marked=['src/a.cs'])
    assert (rows, excluded) == ([], 1)


@pytest.mark.parametrize('git_status, state', [('A', 'A'), ('D', 'D'), ('M', 'M'), ('R100', 'R'), ('T', 'M')])
def test_git_status_maps_to_change_kind(census, match, git_status, state):
    # the report counts only added, modified, deleted and renamed; any other change counts as modified
    rows, _ = classify(census, match, ['src/a.cs'], [(git_status, 'src/a.cs', 1, 0)])
    assert rows[0][2] == state


def test_renamed_file_is_reported_under_new_path(census, match):
    # the F record names the file as it now exists
    result = make_census(census, match, ['src/old.cs', 'src/new.cs'])
    rows, _ = result.classify(['R095\tsrc/old.cs\tsrc/new.cs'], ['1\t1\tsrc/{old.cs => new.cs}'])
    assert rows == [['src', 1, 'R', '1', '1', 'src/new.cs']]


def test_script_inside_project_counts(census, match):
    # SKILL.md: scripts count inside a project
    rows, _ = classify(census, match, ['web/package.json', 'web/deploy.sh'], [('M', 'web/deploy.sh', 1, 0)])
    assert rows == [['web', 1, 'M', '1', '0', 'web/deploy.sh']]


def test_script_inside_project_counts_when_tree_has_source(census, match):
    # other source in the tree drops only scripts outside every project, not those inside one
    tree = ['web/package.json', 'web/a.js', 'web/deploy.sh']
    rows, _ = classify(census, match, tree, [('M', 'web/deploy.sh', 1, 0)])
    assert rows == [['web', 1, 'M', '1', '0', 'web/deploy.sh']]


@pytest.mark.parametrize('path', ['web/scripts/deploy.sh', 'web/build/deploy.ps1', 'deploy.sh'])
def test_script_in_tooling_directory_or_at_root_does_not_count(census, match, path):
    # SKILL.md: scripts outside build/, scripts/, tools/, ci/, eng/, .github/, and the repo root only
    tree = ['package.json', 'web/package.json', path]
    rows, excluded = classify(census, match, tree, [('M', path, 1, 0)])
    assert (rows, excluded) == ([], 1)


def test_script_outside_project_does_not_count_when_tree_has_source(census, match):
    # SKILL.md: scripts count only inside a project
    rows, excluded = classify(census, match, ['src/a.cs', 'bin/run.sh'], [('M', 'bin/run.sh', 1, 0)])
    assert (rows, excluded) == ([], 1)


def test_script_outside_project_counts_when_tree_has_no_source(census, match):
    # ASSUMPTION: per census.py, a repo of scripts only still reports its scripts
    rows, _ = classify(census, match, ['README.md', 'bin/run.sh'], [('M', 'bin/run.sh', 1, 0)])
    assert rows == [['bin', 1, 'M', '1', '0', 'bin/run.sh']]


# ---- git lookup ----

def test_find_git_ignores_relative_path_entries(census, fake_git, monkeypatch):
    # a relative PATH entry would let a git planted in the working directory run
    monkeypatch.chdir(os.path.dirname(os.path.dirname(fake_git)))
    monkeypatch.setenv('PATH', os.path.basename(os.path.dirname(fake_git)))
    assert census.find_git() is None


def test_find_git_returns_git_from_absolute_path_entry(census, fake_git, monkeypatch):
    # the script must still find a normally installed git
    monkeypatch.setenv('PATH', os.path.dirname(fake_git))
    assert census.find_git() == fake_git


# ---- end to end: scopes ----

def test_worktree_scope_prints_full_record_set(repo, run_census):
    # SKILL.md Step 2: the whole record stream for staged and unstaged changes against HEAD
    repo.write('src/app/main.py', 'a\n')
    repo.write('src/lib/util.py', 'x\n')
    repo.write('README.md', 'r\n')
    head = repo.commit('initial')
    repo.write('src/app/main.py', 'a\nb\nc\n')
    repo.write('README.md', 'r\ns\n')
    repo.write('src/lib/extra.py', '1\n2\n')
    repo.git('add', 'src/lib/extra.py')
    result = run_census([], repo.path)
    expected = '\n'.join([
        'M\tscope\tworktree', 'M\told\t' + head, 'M\tnew\tWORKTREE', 'M\tgrouping\tdirectory',
        'M\tprojects\t0', 'M\texcluded\t1',
        'G\tsrc/app\tsource\t1\t0\t1\t0\t0\t2\t0', 'G\tsrc/lib\tsource\t1\t1\t0\t0\t0\t2\t0',
        'T\tTotal\t-\t2\t1\t1\t0\t0\t4\t0',
        'F\tsrc/app\tM\t2\t0\tsrc/app/main.py', 'F\tsrc/lib\tA\t2\t0\tsrc/lib/extra.py',
    ]) + '\n'
    assert (result.returncode, result.stdout.decode('utf-8'), result.stderr) == (0, expected, b'')


def test_untracked_file_is_not_counted(repo, run_census):
    # SKILL.md: untracked files never count
    repo.write('src/a.py', 'a\n')
    repo.commit('initial')
    repo.write('src/new.py', 'n\n')
    result = run_census([], repo.path)
    assert (records_of(result.stdout, 'F'), metadata(result.stdout)['excluded']) == ([], '0')


def test_clean_worktree_prints_zero_total_without_groups(repo, run_census):
    # SKILL.md: no G record means "No source files changed"
    repo.write('src/a.py', 'a\n')
    repo.commit('initial')
    result = run_census([], repo.path)
    assert [record[0] for record in records(result.stdout)].count('G') == 0
    assert records_of(result.stdout, 'T') == [['Total', '-', '0', '0', '0', '0', '0', '0', '0']]


def test_census_from_subdirectory_reports_repository_paths(repo, run_census):
    # paths are relative to the top level wherever the script runs
    repo.write('src/a.py', 'a\n')
    repo.commit('initial')
    repo.write('src/a.py', 'a\nb\n')
    result = run_census([], repo.path / 'src')
    assert records_of(result.stdout, 'F') == [['src', 'M', '1', '0', 'src/a.py']]


def test_commit_scope_compares_with_first_parent(repo, run_census):
    # SKILL.md: one commit against its first parent, so a merge shows only what it brought in
    repo.write('base.py', 'b\n')
    repo.commit('base')
    repo.git('checkout', '-q', '-b', 'feature')
    repo.write('src/f.py', 'f\n')
    repo.commit('feature work')
    repo.git('checkout', '-q', 'main')
    repo.write('lib/m.py', 'm\n')
    first_parent = repo.commit('main work')
    repo.git('merge', '-q', '--no-ff', '-m', 'merge feature', 'feature')
    merge = repo.git('rev-parse', 'HEAD')
    result = run_census(['HEAD'], repo.path)
    assert metadata(result.stdout) == {'scope': 'commit', 'old': first_parent, 'new': merge,
                                       'grouping': 'directory', 'projects': '0', 'excluded': '0'}
    assert records_of(result.stdout, 'F') == [['src', 'A', '1', '0', 'src/f.py']]


def test_root_commit_compares_with_empty_tree(repo, run_census):
    # SKILL.md: a root commit against the empty tree
    repo.write('src/a.py', 'a\nb\n')
    root = repo.commit('root')
    result = run_census([root], repo.path)
    assert (metadata(result.stdout)['old'], records_of(result.stdout, 'F')) == (
        EMPTY_TREE_SHA1, [['src', 'A', '2', '0', 'src/a.py']])


def test_current_scope_compares_with_fork_point_of_base(repo, run_census):
    # SKILL.md: the checked-out branch since its fork point
    repo.write('a.py', 'a\n')
    fork = repo.commit('base')
    repo.git('checkout', '-q', '-b', 'feature')
    repo.write('src/b.py', 'b\n')
    repo.commit('one')
    repo.write('src/c.py', 'c\n')
    head = repo.commit('two')
    result = run_census(['current'], repo.path)
    assert result.returncode == 0
    assert [metadata(result.stdout)[key] for key in ('scope', 'old', 'new', 'branch', 'base')] == [
        'current', fork, head, 'feature', 'main']


def test_current_scope_picks_base_with_fewest_commits(repo, run_census):
    # SKILL.md: the nearest merge base, by fewest commits to HEAD
    repo.write('a.py', 'a\n')
    repo.commit('base')
    repo.git('checkout', '-q', '-b', 'develop')
    repo.write('d.py', 'd\n')
    fork = repo.commit('develop work')
    repo.git('checkout', '-q', '-b', 'feature')
    repo.write('f.py', 'f\n')
    repo.commit('feature work')
    result = run_census(['current'], repo.path)
    assert (metadata(result.stdout)['base'], metadata(result.stdout)['old']) == ('develop', fork)


def test_current_scope_falls_back_to_origin_base(repo, run_census):
    # SKILL.md: remote branches count too, so origin/ serves when no local base exists; origin/HEAD is only an alias
    repo.write('a.py', 'a\n')
    fork = repo.commit('base')
    repo.git('update-ref', 'refs/remotes/origin/main', 'HEAD')
    repo.git('symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/main')
    repo.git('checkout', '-q', '-b', 'feature')
    repo.git('branch', '-q', '-D', 'main')
    repo.write('f.py', 'f\n')
    repo.commit('feature work')
    result = run_census(['current'], repo.path)
    assert (metadata(result.stdout)['base'], metadata(result.stdout)['old']) == ('origin/main', fork)


def test_current_scope_prefers_local_base_over_remote_on_same_fork(repo, run_census):
    # SKILL.md: on a tie in commits to HEAD, local before remote
    repo.write('a.py', 'a\n')
    fork = repo.commit('base')
    repo.git('update-ref', 'refs/remotes/origin/main', 'HEAD')
    repo.git('checkout', '-q', '-b', 'feature')
    repo.write('f.py', 'f\n')
    repo.commit('feature work')
    result = run_census(['current'], repo.path)
    assert (metadata(result.stdout)['base'], metadata(result.stdout)['old']) == ('main', fork)


def test_current_scope_ignores_branch_without_shared_history(repo, run_census):
    # SKILL.md: the base is a merge base, so an orphan branch with no common commit cannot be one
    repo.write('a.py', 'a\n')
    fork = repo.commit('base')
    repo.git('checkout', '-q', '--orphan', 'unrelated')
    repo.write('u.py', 'u\n')
    repo.commit('unrelated root')
    repo.git('checkout', '-q', '-b', 'feature', 'main')
    repo.write('f.py', 'f\n')
    repo.commit('feature work')
    result = run_census(['current'], repo.path)
    assert (metadata(result.stdout)['base'], metadata(result.stdout)['old']) == ('main', fork)


def test_annotated_tag_resolves_to_its_commit(repo, run_census):
    # SKILL.md: a tag names one commit; the new hash must be the commit's, which git diff and git log accept
    repo.write('src/a.py', 'a\n')
    root = repo.commit('root')
    repo.git('tag', '-a', 'v1', '-m', 'release 1')
    result = run_census(['v1'], repo.path)
    assert (result.returncode, metadata(result.stdout)['new'], metadata(result.stdout)['old']) == (
        0, root, EMPTY_TREE_SHA1)


# ---- end to end: classification through git ----

PLAIN_PROJECT = '<Project Sdk="Microsoft.NET.Sdk"></Project>\n'
TEST_SDK_PROJECT = '<Project><ItemGroup><PackageReference Include="Microsoft.NET.Test.Sdk" /></ItemGroup></Project>\n'


def write_dotnet_project(repo, name, project=PLAIN_PROJECT):
    """Writes src/<name>/<name>.csproj with the given content and one class file beside it"""
    repo.write('src/%s/%s.csproj' % (name, name), project)
    repo.write('src/%s/%s.cs' % (name, name), 'class %s {}\n' % name)


def test_project_file_with_test_sdk_content_is_test_project(repo, run_census):
    # rules.tsv test-sdk is matched by git grep against project file content
    write_dotnet_project(repo, 'App')
    write_dotnet_project(repo, 'Checks', TEST_SDK_PROJECT)
    repo.commit('root')
    result = run_census(['HEAD'], repo.path)
    assert records_of(result.stdout, 'G') == [
        ['App', 'source', '1', '1', '0', '0', '0', '1', '0'],
        ['Checks', 'test-project', '1', '1', '0', '0', '0', '1', '0']]


@pytest.mark.parametrize('property_group, kind', [
    ('<IsTestProject>true</IsTestProject>', 'test-project'),
    ('<IsTestProject>  true</IsTestProject>', 'test-project'),
    ('<IsTestProject>false</IsTestProject>', 'source'),
])
def test_is_test_project_property_marks_test_project(repo, run_census, property_group, kind):
    # rules.tsv test-sdk: a project can declare itself a test project without referencing the test SDK
    write_dotnet_project(repo, 'App')
    write_dotnet_project(repo, 'Checks', '<Project><PropertyGroup>%s</PropertyGroup></Project>\n' % property_group)
    repo.commit('root')
    result = run_census(['HEAD'], repo.path)
    assert [record[:2] for record in records_of(result.stdout, 'G')] == [['App', 'source'], ['Checks', kind]]


def test_commit_scope_reads_test_sdk_from_commit_not_worktree(repo, run_census):
    # census.py sdk_projects() greps the revision: uncommitted edits must not change the census of a commit
    write_dotnet_project(repo, 'App')
    write_dotnet_project(repo, 'Checks', TEST_SDK_PROJECT)
    repo.commit('root')
    repo.write('src/Checks/Checks.csproj', PLAIN_PROJECT)
    result = run_census(['HEAD'], repo.path)
    assert [record[:2] for record in records_of(result.stdout, 'G')] == [['App', 'source'], ['Checks', 'test-project']]


def test_worktree_scope_reads_test_sdk_from_staged_project_file(repo, run_census):
    # census.py sdk_projects() greps the working tree when there is no new revision, so a new test project counts
    write_dotnet_project(repo, 'App')
    repo.commit('root')
    write_dotnet_project(repo, 'Checks', TEST_SDK_PROJECT)
    repo.git('add', 'src/Checks')
    result = run_census([], repo.path)
    assert (metadata(result.stdout)['excluded'], records_of(result.stdout, 'G')) == (
        '1', [['Checks', 'test-project', '1', '1', '0', '0', '0', '1', '0']])


def test_single_project_groups_by_directory_end_to_end(repo, run_census):
    # SKILL.md: project grouping needs two or more projects; one project groups by directory below the common prefix
    repo.write('package.json', '{}\n')
    repo.write('src/a/x.js', 'x\n')
    repo.write('src/b/y.js', 'y\n')
    repo.commit('root')
    repo.write('src/a/x.js', 'x\n1\n')
    repo.write('src/b/y.js', 'y\n1\n2\n')
    result = run_census([], repo.path)
    assert [metadata(result.stdout)[key] for key in ('grouping', 'projects')] == ['directory', '1']
    assert records_of(result.stdout, 'F') == [['src/a', 'M', '1', '0', 'src/a/x.js'], ['src/b', 'M', '2', '0', 'src/b/y.js']]


def test_two_projects_group_by_project_end_to_end(repo, run_census):
    # SKILL.md: two or more projects in the repo give one row per project
    repo.write('api/package.json', '{}\n')
    repo.write('api/src/a.js', 'a\n')
    repo.write('web/package.json', '{}\n')
    repo.write('web/src/b.js', 'b\n')
    repo.commit('root')
    repo.write('api/src/a.js', 'a\n1\n')
    repo.write('web/src/b.js', 'b\n1\n2\n')
    result = run_census([], repo.path)
    assert [metadata(result.stdout)[key] for key in ('grouping', 'projects')] == ['project', '2']
    assert records_of(result.stdout, 'F') == [['api', 'M', '1', '0', 'api/src/a.js'], ['web', 'M', '2', '0', 'web/src/b.js']]


@pytest.mark.parametrize('attribute, excluded, files', [
    ('linguist-generated=true', '2', []),
    ('linguist-vendored', '2', []),
    ('linguist-generated=false', '1', [['src', 'A', '1', '0', 'src/a.py']]),
])
def test_git_attribute_value_decides_exclusion(repo, run_census, attribute, excluded, files):
    # census.py generated_paths(): a set or true attribute excludes the file, an explicit false keeps it counted
    repo.write('.gitattributes', 'src/a.py %s\n' % attribute)
    repo.write('src/a.py', 'a\n')
    repo.commit('root')
    result = run_census(['HEAD'], repo.path)
    assert (metadata(result.stdout)['excluded'], records_of(result.stdout, 'F')) == (excluded, files)


def test_renamed_and_edited_file_keeps_its_own_line_counts_among_other_changes(repo, run_census):
    # name-status and numstat lines pair by position, so a rename must not shift counts onto another file
    repo.write('src/a.py', 'a\n')
    repo.write('src/b.py', ''.join('line %d\n' % n for n in range(10)))
    repo.write('src/c.py', 'c\n')
    repo.commit('root')
    repo.git('mv', 'src/b.py', 'src/z.py')
    repo.write('src/z.py', ''.join('line %d\n' % n for n in range(11)))
    repo.write('src/a.py', 'a\n1\n2\n')
    repo.write('src/c.py', 'c\n1\n2\n3\n')
    repo.commit('rename b to z')
    result = run_census(['HEAD'], repo.path)
    assert records_of(result.stdout, 'F') == [
        ['src', 'M', '2', '0', 'src/a.py'], ['src', 'M', '3', '0', 'src/c.py'], ['src', 'R', '1', '0', 'src/z.py']]


def test_git_attributes_generated_file_is_excluded(repo, run_census):
    # SKILL.md: generated files are excluded, including those Git marks linguist-generated
    repo.write('.gitattributes', 'src/gen.py linguist-generated\n')
    repo.write('src/gen.py', 'g\n')
    repo.write('src/real.py', 'r\n')
    repo.commit('root')
    result = run_census(['HEAD'], repo.path)
    assert (metadata(result.stdout)['excluded'], records_of(result.stdout, 'F')) == (
        '2', [['src', 'A', '1', '0', 'src/real.py']])


def test_binary_file_is_excluded(repo, run_census):
    # SKILL.md: binary files are excluded even with a source extension
    repo.write('src/blob.cs', b'\x00\x01\x02')
    repo.write('src/real.cs', 'r\n')
    repo.commit('root')
    result = run_census(['HEAD'], repo.path)
    assert (metadata(result.stdout)['excluded'], records_of(result.stdout, 'F')) == (
        '1', [['src', 'A', '1', '0', 'src/real.cs']])


def test_non_ascii_path_is_printed_as_utf8(repo, run_census):
    # core.quotePath=false keeps paths readable instead of octal-escaped
    repo.write('src/café.py', 'c\n')
    repo.commit('root')
    result = run_census(['HEAD'], repo.path)
    assert result.stdout.endswith(b'F\tsrc\tA\t1\t0\tsrc/caf\xc3\xa9.py\n')


# ---- end to end: errors ----

def assert_error(result, reason):
    assert (result.returncode, result.stdout, result.stderr) == (2, b'', ('error: %s\n' % reason).encode('utf-8'))


def test_unknown_commit_is_rejected(repo, run_census):
    # SKILL.md: a bad scope stops the report with the reason
    repo.write('a.py', 'a\n')
    repo.commit('root')
    assert_error(run_census(['nonexistent'], repo.path), 'not a commit: nonexistent')


def test_more_than_one_argument_is_rejected(repo, run_census):
    # the scope is a single argument
    assert_error(run_census(['HEAD', 'HEAD~1'], repo.path), 'expected at most one argument')


def test_outside_git_is_rejected(outside_git, run_census):
    # a census needs a repository
    assert_error(run_census([], outside_git), 'not inside a git work tree')


def test_missing_git_is_rejected(repo, run_census, empty_bin):
    # census.py looks for git on PATH only: without it the census stops with a reason, not a traceback
    assert_error(run_census([], repo.path, {'PATH': empty_bin}), 'git not found')


def test_repository_without_commits_is_rejected(repo, run_census):
    # there is no HEAD to compare against
    assert_error(run_census([], repo.path), 'the repository has no commits')


def test_current_scope_on_detached_head_is_rejected(repo, run_census):
    # current scope needs a branch
    repo.write('a.py', 'a\n')
    repo.commit('root')
    repo.git('checkout', '-q', '--detach')
    assert_error(run_census(['current'], repo.path), 'HEAD is detached: there is no current branch')


@pytest.mark.parametrize('trunk', ['main', 'master', 'develop'])
def test_current_scope_on_base_branch_is_rejected(repo, run_census, trunk):
    # SKILL.md: on main, master, or develop the script stops; a trunk has no fork point of its own
    repo.write('a.py', 'a\n')
    repo.commit('root')
    repo.git('checkout', '-q', '-B', trunk)
    assert_error(run_census(['current'], repo.path),
                 'the current branch %s is a trunk: name a commit instead' % trunk)


def test_tree_hash_is_rejected_as_commit(repo, run_census):
    # SKILL.md: anything else is one commit, so an object that is no commit must stop the report
    repo.write('a.py', 'a\n')
    repo.commit('root')
    tree = repo.git('rev-parse', 'HEAD^{tree}')
    assert_error(run_census([tree], repo.path), 'not a commit: %s' % tree)


@pytest.fixture
def skill_copy(tmp_path, census):
    """A skill directory holding a copy of census.py in scripts/ and no rules.tsv: each test writes the rules it needs"""
    skill = tmp_path / 'skill'
    (skill / 'scripts').mkdir(parents=True)
    shutil.copyfile(census.__file__, str(skill / 'scripts' / 'census.py'))
    return skill


def run_skill_copy(git_env, skill, cwd):
    return run_script(git_env, str(skill / 'scripts' / 'census.py'), [], cwd, None)


def rules_with(rules_path, key, value):
    """The shipped rules.tsv bytes with every line of key replaced by one line holding the value bytes"""
    with open(rules_path, 'rb') as f:
        kept = [line for line in f.read().split(b'\n') if not line.startswith(key.encode('ascii') + b'\t')]
    return b'\n'.join(kept) + key.encode('ascii') + b'\t' + value + b'\n'


def test_missing_rules_file_is_rejected(repo, git_env, skill_copy):
    # the rules decide every count: without them the census stops and names the file it tried to read
    repo.write('a.py', 'a\n')
    repo.commit('root')
    rules = os.path.join(str(skill_copy / 'scripts'), '..', 'rules.tsv')
    assert_error(run_skill_copy(git_env, skill_copy, repo.path), '%s: %s' % (os.strerror(errno.ENOENT), rules))


def test_invalid_rule_regex_is_rejected(repo, git_env, skill_copy, rules_path):
    # a typo in rules.tsv must stop the census with the regex error, not a traceback
    repo.write('a.py', 'a\n')
    repo.commit('root')
    (skill_copy / 'rules.tsv').write_bytes(rules_with(rules_path, 'source', b'('))
    reason = str(pytest.raises(re.error, re.compile, '(').value)
    assert_error(run_skill_copy(git_env, skill_copy, repo.path), reason)


def test_rules_file_not_in_utf8_is_rejected(repo, git_env, skill_copy, rules_path):
    # rules.tsv is read as UTF-8: a file saved in another encoding must stop the census with the decode error
    repo.write('a.py', 'a\n')
    repo.commit('root')
    content = rules_with(rules_path, 'source', b'\\.cs\xff$')
    (skill_copy / 'rules.tsv').write_bytes(content)
    reason = str(pytest.raises(UnicodeDecodeError, content.decode, 'utf-8-sig').value)
    assert_error(run_skill_copy(git_env, skill_copy, repo.path), reason)


def test_invalid_test_sdk_pattern_is_rejected(repo, git_env, skill_copy, rules_path):
    # test-sdk is an ERE for git grep: an exit above 1 is a grep failure, not "no test project"
    repo.write('a.py', 'a\n')
    repo.commit('root')
    (skill_copy / 'rules.tsv').write_bytes(rules_with(rules_path, 'test-sdk', b'('))
    assert_error(run_skill_copy(git_env, skill_copy, repo.path), 'git grep failed with exit code 128')


def test_failing_git_command_is_rejected_with_its_arguments(repo, run_census):
    # census.py git_output(): a git failure stops the census and names the command, never a partial count
    repo.write('src/a.py', 'a\n')
    root = repo.commit('root')
    blob = repo.git('rev-parse', 'HEAD:src/a.py')
    loose = repo.path / '.git' / 'objects' / blob[:2] / blob[2:]
    loose.chmod(0o644)  # git writes objects read-only, and Windows refuses to delete a read-only file
    loose.unlink()
    assert_error(run_census(['HEAD'], repo.path),
                 'git diff --no-color --no-ext-diff -M --numstat %s %s failed with exit code 128' % (EMPTY_TREE_SHA1, root))


def test_current_scope_without_base_branch_reports_whole_branch(repo, run_census):
    # with no other branch there is no fork point: the whole branch counts, root commit included
    repo.write('a.py', 'a\n')
    repo.commit('root')
    repo.git('checkout', '-q', '-b', 'feature')
    repo.git('branch', '-q', '-D', 'main')
    repo.write('src/b.py', 'b\n')
    head = repo.commit('one')
    result = run_census(['current'], repo.path)
    assert result.returncode == 0
    assert [metadata(result.stdout)[key] for key in ('scope', 'old', 'new', 'branch', 'base')] == [
        'current', EMPTY_TREE_SHA1, head, 'feature', 'the start']
    assert sorted(row[-1] for row in records_of(result.stdout, 'F')) == ['a.py', 'src/b.py']


def test_current_scope_without_trunk_uses_nearest_branch(repo, run_census):
    # SKILL.md: any other branch can be the base; main, master and develop are not needed
    repo.write('a.py', 'a\n')
    repo.commit('one')
    repo.git('branch', '-q', '-m', 'main', 'generation/01')
    repo.git('checkout', '-q', '-b', 'generation/02')
    repo.write('b.py', 'b\n')
    fork = repo.commit('two')
    repo.git('checkout', '-q', '-b', 'generation/03')
    repo.write('src/c.py', 'c\n')
    head = repo.commit('three')
    result = run_census(['current'], repo.path)
    assert [metadata(result.stdout)[key] for key in ('old', 'new', 'branch', 'base')] == [
        fork, head, 'generation/03', 'generation/02']
    assert [row[-1] for row in records_of(result.stdout, 'F')] == ['src/c.py']


def test_current_scope_ignores_own_remote_copy(repo, run_census):
    # SKILL.md: the branch's own remote copies do not count, though their merge base is nearer than the trunk's
    repo.write('a.py', 'a\n')
    fork = repo.commit('base')
    repo.git('checkout', '-q', '-b', 'feature')
    repo.write('b.py', 'b\n')
    pushed = repo.commit('pushed')
    repo.git('update-ref', 'refs/remotes/origin/feature', pushed)
    repo.write('c.py', 'c\n')
    repo.commit('local')
    result = run_census(['current'], repo.path)
    assert (metadata(result.stdout)['base'], metadata(result.stdout)['old']) == ('main', fork)


def test_current_scope_ignores_configured_upstream_with_other_name(repo, run_census):
    # census.py: the configured upstream is the branch's own copy even when its name differs from the branch
    repo.write('a.py', 'a\n')
    fork = repo.commit('base')
    repo.git('checkout', '-q', '-b', 'feature')
    repo.write('b.py', 'b\n')
    pushed = repo.commit('pushed')
    repo.git('remote', 'add', 'upstream', 'https://example.invalid/repo.git')
    repo.git('update-ref', 'refs/remotes/upstream/elsewhere', pushed)
    repo.git('config', 'branch.feature.remote', 'upstream')
    repo.git('config', 'branch.feature.merge', 'refs/heads/elsewhere')
    repo.write('c.py', 'c\n')
    repo.commit('local')
    result = run_census(['current'], repo.path)
    assert (metadata(result.stdout)['base'], metadata(result.stdout)['old']) == ('main', fork)


def test_current_scope_ignores_branch_holding_head(repo, run_census):
    # SKILL.md: a branch that already holds HEAD is no base; its merge base is HEAD itself, with no commits ahead
    repo.write('a.py', 'a\n')
    fork = repo.commit('base')
    repo.git('checkout', '-q', '-b', 'feature')
    repo.write('b.py', 'b\n')
    repo.commit('one')
    repo.git('branch', '-q', 'child')
    result = run_census(['current'], repo.path)
    assert (metadata(result.stdout)['base'], metadata(result.stdout)['old']) == ('main', fork)
