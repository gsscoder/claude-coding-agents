# handoff: resolves the snapshot path for the handoff skill, under <root>/.ai/sessions/
# Usage: handoff.py snap[:tag] | handoff.py restore[:tag] [branch] | handoff.py clean; output and naming rules are documented in SKILL.md
import os
import re
import subprocess
import sys
import time

# <branch>-<nnnn>[-<tag>].md; groups: 1 branch, 2 number, 3 tag
SNAPSHOT = re.compile(r'([A-Za-z0-9]+)-([0-9]{4})(?:-([a-z0-9]{1,32}))?\.md')
TAG = re.compile(r'[A-Za-z0-9]{1,32}')
TO_LOWER = str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')
MAX_AGE_NS = 10 * 24 * 3600 * 10**9
KEEP_AT_LEAST = 5
WINDOWS = os.name == 'nt'


class HandoffError(Exception):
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


def run_git(*args):
    proc = subprocess.run([GIT] + list(args), input=b'', stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return proc.returncode, proc.stdout.decode('utf-8', 'surrogateescape')


def write(stream, text):
    stream.write(text.encode('utf-8', 'surrogateescape'))


def child(parent, name):
    # POSIX keeps plain concatenation, as the shell did; Windows joins natively, so a drive root takes no double separator
    return os.path.join(parent, name) if WINDOWS else parent + '/' + name


def alnum_only(text):
    return re.sub(r'[^A-Za-z0-9]', '', text)


def working_directory():
    if WINDOWS:
        return os.getcwd()
    pwd = os.environ.get('PWD', '')
    if os.path.isabs(pwd) and os.path.exists(pwd) and os.path.samefile(pwd, '.'):
        return pwd
    return os.getcwd()


def find_root():
    """Returns the Git top-level directory and True, or the current directory and False outside Git"""
    if GIT is not None:
        code, out = run_git('rev-parse', '--show-toplevel')
        if code == 0:
            top = out.rstrip('\n')
            return (top.replace('/', '\\') if WINDOWS else top), True
    return working_directory(), False


def current_branch():
    return alnum_only(run_git('symbolic-ref', '--short', '-q', 'HEAD')[1]) if GIT is not None else ''


def parse_mode(argv):
    """Returns the mode and the lowercased tag, empty when absent"""
    word = argv[0] if argv else ''
    mode, colon, tag = word.partition(':')
    if colon:
        if not TAG.fullmatch(tag):
            raise HandoffError('a tag is 1 to 32 letters or digits')
        tag = tag.translate(TO_LOWER)
    if mode == 'snap':
        if len(argv) != 1:
            raise HandoffError('snap takes no argument')
    elif mode == 'restore':
        if len(argv) > 2:
            raise HandoffError('restore takes at most one argument, the branch')
    elif mode == 'clean':
        if len(argv) != 1:
            raise HandoffError('clean takes no argument')
        if tag:
            raise HandoffError('clean takes no tag')
    else:
        raise HandoffError('expected snap, restore, or clean')
    return mode, tag


def list_snapshots(sessions):
    """Returns the snapshot files of the directory, sorted by name, as (name, match) pairs"""
    if not os.path.isdir(sessions):
        return []
    with os.scandir(sessions) as entries:
        files = [entry.name for entry in entries if entry.is_file()]
    matches = ((name, SNAPSHOT.fullmatch(name)) for name in sorted(files))
    return [(name, m) for name, m in matches if m]


def clean_snapshots(sessions, snapshots, now_ns):
    """Deletes snapshots older than 10 days, oldest first; keeps the newest of each branch and tag pair and never leaves fewer than 5"""
    newest = {}
    for name, m in snapshots:
        newest[m.group(1), m.group(3)] = name  # names come sorted, so the last one per pair holds the highest number
    keys = {name: (m.group(1), m.group(3)) for name, m in snapshots}
    mtimes = {name: os.lstat(child(sessions, name)).st_mtime_ns for name in keys}
    # oldest first, equal times by name descending, as ls -tr orders them
    order = sorted(sorted(keys, reverse=True), key=mtimes.get)
    removed = 0
    for name in order:
        if removed >= len(snapshots) - KEEP_AT_LEAST:
            break
        if now_ns - mtimes[name] <= MAX_AGE_NS or newest[keys[name]] == name:
            continue
        path = child(sessions, name)
        os.remove(path)
        write(sys.stdout.buffer, 'removed %s\n' % path)
        removed += 1
    write(sys.stdout.buffer, 'kept %d\n' % (len(snapshots) - removed))


def scan_branch(branch, tag, snapshots):
    """Returns the highest number of the branch over every tag, and the highest-numbered snapshot with exactly the tag,
    untagged when none is given; each is None when absent"""
    last = found = None
    for name, m in snapshots:
        if m.group(1) != branch:
            continue
        last = int(m.group(2))
        if m.group(3) == (tag or None):
            found = name
    return last, found


def main(argv, now_ns):
    mode, tag = parse_mode(argv)
    top, in_git = find_root()
    branch = (alnum_only(argv[1]) if len(argv) == 2 else current_branch()) or 'nobranch'
    sessions = child(top, os.path.join('.ai', 'sessions'))
    snapshots = list_snapshots(sessions)
    if mode == 'clean':
        clean_snapshots(sessions, snapshots, now_ns)
        return
    last, found = scan_branch(branch, tag, snapshots)
    if mode == 'restore':
        if found is None:
            raise HandoffError('no handoff for branch %s with %s in %s' % (branch, 'tag ' + tag if tag else 'no tag', sessions))
        write(sys.stdout.buffer, child(sessions, found) + '\n')
        return
    number = 0 if last is None else last + 1
    if number > 9999:
        raise HandoffError('no free number left: branch %s already reached 9999 in %s' % (branch, sessions))
    os.makedirs(sessions, exist_ok=True)
    ignore = child(top, os.path.join('.ai', '.gitignore'))
    if in_git and not os.path.exists(ignore):
        with open(ignore, 'wb') as f:
            f.write(b'*\n')
    write(sys.stdout.buffer, child(sessions, '%s-%04d%s.md' % (branch, number, '-' + tag if tag else '')) + '\n')
    sys.stdout.buffer.flush()
    if in_git and run_git('-C', top, 'check-ignore', '-q', '.ai/sessions/probe.md')[0] != 0:
        write(sys.stderr.buffer, 'warning: the existing %s does not make Git ignore .ai/sessions/\n' % ignore)


if __name__ == '__main__':
    try:
        main(sys.argv[1:], time.time_ns())
    except (HandoffError, OSError) as exc:
        reason = '%s: %s' % (exc.strerror, exc.filename) if isinstance(exc, OSError) and exc.filename else exc
        sys.stdout.buffer.flush()
        write(sys.stderr.buffer, 'error: %s\n' % reason)
        sys.exit(2)
