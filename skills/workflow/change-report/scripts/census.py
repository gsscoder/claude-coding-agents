# change-report census: groups the source files of one change set and counts them
# Usage: census.py [current | <commit>]; output records are documented in SKILL.md
import collections
import os
import re
import subprocess
import sys

TRUNKS = ('main', 'master', 'develop')
PROJECT_FILES = ('*.csproj', '*.fsproj', '*.vbproj')
RULE_KEYS = ('source', 'script', 'script-exclude', 'exclude', 'generated', 'manifest', 'manifest-root',
             'dotnet-manifest', 'test-project', 'test-path', 'test-name')
KINDS = {1: 'source', 2: 'test-project', 3: 'tests'}
TO_LOWER = str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')
WINDOWS = os.name == 'nt'

ChangeSet = collections.namedtuple('ChangeSet', 'scope old new branch base')


class CensusError(Exception):
    """Reported as `error: <reason>` on stderr with exit code 2"""


def find_git():
    # scans absolute PATH entries only: CreateProcess would search the current directory first
    name = 'git.exe' if WINDOWS else 'git'
    for entry in os.environ.get('PATH', '').split(os.pathsep):
        path = os.path.join(entry, name)
        if os.path.isabs(entry) and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


GIT = find_git()


def run_git(*args, stdin=''):
    proc = subprocess.run([GIT, '-c', 'core.quotePath=false'] + list(args), input=stdin.encode('utf-8', 'surrogateescape'),
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return proc.returncode, proc.stdout.decode('utf-8', 'surrogateescape')


def git_output(*args, stdin=''):
    code, out = run_git(*args, stdin=stdin)
    if code != 0:
        raise CensusError('git %s failed with exit code %d' % (' '.join(args), code))
    return out


def lines(text):
    parts = text.split('\n')
    if parts[-1] == '':
        parts.pop()
    return parts


def byte_order(text):
    return text.encode('utf-8', 'surrogateescape')


def lower(text):
    return text.translate(TO_LOWER)


def base(path):
    return path[path.rfind('/') + 1:]


def parent(path):
    i = path.rfind('/')
    return path[:i] if i >= 0 else '.'


def current_branch_change_set(empty_tree):
    code, out = run_git('symbolic-ref', '--short', '-q', 'HEAD')
    if code != 0:
        raise CensusError('HEAD is detached: there is no current branch')
    branch = out.rstrip('\n')
    if branch in TRUNKS:
        raise CensusError('the current branch %s is a trunk: name a commit instead' % branch)
    head = git_output('rev-parse', 'HEAD').rstrip('\n')
    own = {'refs/heads/' + branch, git_output('for-each-ref', '--format=%(upstream)', 'refs/heads/' + branch).rstrip('\n')}
    best = None
    old = base_branch = ''
    # ponytail: nearest merge base wins, so a branch forked from this one or merged into it can pose as its base;
    # name a commit then
    refs = git_output('for-each-ref', '--format=%(refname)\t%(refname:short)\t%(symref)', 'refs/heads', 'refs/remotes')
    for ref, short, symref in (line.split('\t') for line in lines(refs)):
        if ref in own or symref or (ref.startswith('refs/remotes/') and ref.endswith('/' + branch)):
            continue  # the branch itself, a copy of it on a remote, or a remote HEAD alias
        code, fork = run_git('merge-base', ref, 'HEAD')
        fork = fork.rstrip('\n')
        if code != 0 or fork == head:
            continue  # no shared history, or the ref already holds HEAD: not a base
        ahead = int(git_output('rev-list', '--count', fork + '..HEAD'))
        if best is None or ahead < best:
            best, old, base_branch = ahead, fork, short
    if not base_branch:
        # no other branch shares history: the whole history of the branch counts
        return ChangeSet('current', empty_tree, head, branch, 'the start')
    return ChangeSet('current', old, head, branch, base_branch)


def resolve_change_set(arg):
    if run_git('rev-parse', '--verify', '--quiet', 'HEAD')[0] != 0:
        raise CensusError('the repository has no commits')
    empty_tree = git_output('hash-object', '-t', 'tree', '--stdin').rstrip('\n')
    if arg == '':
        return ChangeSet('worktree', git_output('rev-parse', 'HEAD').rstrip('\n'), '', '', '')
    if arg == 'current':
        return current_branch_change_set(empty_tree)
    code, new = run_git('rev-parse', '--verify', '--quiet', arg + '^{commit}')
    if code != 0:
        raise CensusError('not a commit: %s' % arg)
    new = new.rstrip('\n')
    code, old = run_git('rev-parse', '--verify', '--quiet', new + '^1')
    return ChangeSet('commit', old.rstrip('\n') if code == 0 else empty_tree, new, '', '')


def load_rules(path):
    """Returns each key of rules.tsv with its lines joined by '|'"""
    rules = {}
    with open(path, encoding='utf-8-sig') as f:
        for line in f.read().split('\n'):
            if line == '' or line.startswith('#'):
                continue
            key, _, value = line.partition('\t')
            rules[key] = rules[key] + '|' + value if key in rules else value
    return rules


def require_rules(rules):
    missing = [key for key in RULE_KEYS + ('test-sdk',) if key not in rules]
    if missing:
        raise CensusError('rules.tsv has no rule for: %s' % ', '.join(missing))


def sdk_projects(pattern, rev):
    """Returns the project files whose content matches the test SDK pattern, in rev or, when empty, the working tree"""
    revs = [rev] if rev else []
    code, out = run_git('grep', '-l', '-E', '-e', pattern, *revs, '--', *PROJECT_FILES)
    if code > 1:
        raise CensusError('git grep failed with exit code %d' % code)
    prefix = rev + ':'
    return [p[len(prefix):] if rev and p.startswith(prefix) else p for p in lines(out)]


def generated_paths(status):
    """Returns the changed paths Git marks linguist-generated or linguist-vendored"""
    paths = ''.join(line.split('\t')[-1] + '\n' for line in status)
    out = git_output('check-attr', '--stdin', 'linguist-generated', 'linguist-vendored', stdin=paths)
    marked = set()
    for line in lines(out):
        fields = line.split(': ')
        if len(fields) >= 3 and fields[2] in ('set', 'true'):
            marked.add(fields[0])
    return marked


class Census:
    """Assigns the changed files to project or directory groups, from the tree listing and the rules"""

    def __init__(self, match, marked):
        self.match = match
        self.marked = marked
        self.label = {}  # project directory -> row label
        self.test_projects = set()
        self.other_source = False  # the tree holds a source file; a script outside any project then does not count

    def skipped(self, path, lowered):
        return path in self.marked or self.match['exclude'](lowered) or self.match['generated'](lowered)

    def find_projects(self, tree, sdk):
        dotnet = set()
        for path in tree:
            lowered = lower(path)
            if self.skipped(path, lowered):
                continue
            name, directory = base(lowered), parent(path)
            if not (self.match['manifest'](name) or (directory == '.' and self.match['manifest-root'](name))):
                self.other_source = self.other_source or bool(self.match['source'](lowered))
                continue
            self.label.setdefault(directory, '(root)' if directory == '.' else directory)
            if self.match['dotnet-manifest'](name) and directory not in dotnet:
                dotnet.add(directory)
                self.label[directory] = base(path).rsplit('.', 1)[0]
            if path in sdk:
                self.test_projects.add(directory)
        self.test_projects.update(d for d, label in self.label.items() if self.match['test-project'](lower(base(label))))

    def nearest_project(self, path):
        directory = path
        while directory.rfind('/') >= 0:
            directory = directory[:directory.rfind('/')]
            if directory in self.label:
                return directory
        return '.' if '.' in self.label else ''

    def counted(self, path, lowered, project):
        """Tells whether a source or script file counts; a script counts only inside a project, below the root"""
        if not self.match['script'](lowered):
            return bool(self.match['source'](lowered))
        if '/' not in path or self.match['script-exclude'](lowered):
            return False
        return project != '' or not self.other_source

    def classify(self, status, numstat):
        """Returns the counted files as [group, kind, status, added, removed, path] rows and the excluded count"""
        rows = []
        excluded = 0
        prefix = None  # common directory of the files grouped by directory
        multi = len(self.label) >= 2
        for i, line in enumerate(status):
            fields = line.split('\t')
            counts = (numstat[i] if i < len(numstat) else '-\t-').split('\t')
            state = fields[0][:1] if fields[0][:1] in ('A', 'D', 'R') else 'M'
            path = fields[-1]
            lowered = lower(path)
            if counts[0] == '-' or self.skipped(path, lowered):
                excluded += 1
                continue
            project = self.nearest_project(path)
            if not self.counted(path, lowered, project):
                excluded += 1
                continue
            if multi and project != '' and project in self.test_projects:
                group, kind = self.label[project], 2
            elif self.match['test-path'](lowered) or self.match['test-name'](path):
                group, kind = 'Tests', 3
            elif multi:
                group, kind = (self.label[project] if project != '' else '(no project)'), 1
            else:
                group, kind = None, 1
                prefix = parent(path) if prefix is None else common_prefix(prefix, path)
            rows.append([group, kind, state, counts[0], counts[1], path])
        # a single project groups by the first directory below the common prefix of the touched files
        for row in rows:
            if row[0] is None:
                row[0] = directory_group(prefix, row[5])
        return rows, excluded


def common_prefix(prefix, path):
    directory = parent(path) + '/'
    while prefix != '.' and not directory.startswith(prefix + '/'):
        prefix = parent(prefix)
    return prefix


def directory_group(prefix, path):
    rest = path if prefix == '.' else path[len(prefix) + 1:]
    j = rest.find('/')
    if j >= 0:
        return ('' if prefix == '.' else prefix + '/') + rest[:j]
    return '(root)' if prefix == '.' else prefix


def group_records(rows):
    """Returns the G records, test rows last, then the T record"""
    groups = {}
    for group, kind, state, added, removed, _ in rows:
        totals = groups.setdefault(group, {'kind': kind, 'files': 0, 'A': 0, 'M': 0, 'D': 0, 'R': 0, 'added': 0, 'removed': 0})
        totals['files'] += 1
        totals[state] += 1
        totals['added'] += int(added)
        totals['removed'] += int(removed)
    columns = ('files', 'A', 'M', 'D', 'R', 'added', 'removed')
    records = []
    for group in sorted(groups, key=lambda g: (groups[g]['kind'], byte_order(g))):
        totals = groups[group]
        records.append('\t'.join(['G', group, KINDS[totals['kind']]] + [str(totals[c]) for c in columns]))
    sums = [str(sum(t[c] for t in groups.values())) for c in columns]
    records.append('\t'.join(['T', 'Total', '-'] + sums))
    return records


def main(argv):
    if len(argv) > 1:
        raise CensusError('expected at most one argument')
    arg = argv[0] if argv else ''
    rules_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'rules.tsv')
    if GIT is None:
        raise CensusError('git not found')
    code, top = run_git('rev-parse', '--show-toplevel')
    if code != 0:
        raise CensusError('not inside a git work tree')
    os.chdir(top.rstrip('\n'))
    change = resolve_change_set(arg)
    revs = [change.old] + ([change.new] if change.new else [])
    status = lines(git_output('diff', '--no-color', '--no-ext-diff', '-M', '--name-status', *revs))
    numstat = lines(git_output('diff', '--no-color', '--no-ext-diff', '-M', '--numstat', *revs))
    listing = ['ls-tree', '-r', '--name-only', change.new] if change.new else ['ls-files']
    tree = sorted(set(lines(git_output('ls-tree', '-r', '--name-only', change.old)) + lines(git_output(*listing))), key=byte_order)
    rules = load_rules(rules_path)
    require_rules(rules)
    sdk = set(sdk_projects(rules['test-sdk'], change.old) + sdk_projects(rules['test-sdk'], change.new))
    census = Census({key: re.compile(rules[key]).search for key in RULE_KEYS}, generated_paths(status))
    census.find_projects(tree, sdk)
    rows, excluded = census.classify(status, numstat)

    records = ['M\tscope\t' + change.scope, 'M\told\t' + change.old, 'M\tnew\t' + (change.new or 'WORKTREE')]
    if change.branch:
        records += ['M\tbranch\t' + change.branch, 'M\tbase\t' + change.base]
    records += ['M\tgrouping\t' + ('project' if len(census.label) >= 2 else 'directory'),
                'M\tprojects\t%d' % len(census.label), 'M\texcluded\t%d' % excluded]
    records += group_records(rows)
    records += ['\t'.join(['F', group, state, added, removed, path]) for group, _, state, added, removed, path in rows]
    sys.stdout.buffer.write(('\n'.join(records) + '\n').encode('utf-8', 'surrogateescape'))


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (CensusError, OSError, UnicodeError, re.error) as exc:
        reason = '%s: %s' % (exc.strerror, exc.filename) if isinstance(exc, OSError) and exc.filename else exc
        sys.stderr.buffer.write(('error: %s\n' % reason).encode('utf-8', 'surrogateescape'))
        sys.exit(2)
