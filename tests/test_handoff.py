"""Tests for skills/workflow/handoff/scripts/handoff.py

Source: skills/workflow/handoff/SKILL.md, Step 1 (modes, naming, numbering, .ai/.gitignore, clean rules,
output and error format) and the contracts stated in handoff.py docstrings and comments
Written: 2026-12-07; extended: 2026-12-09

Gaps and assumptions
- clean ordering of equal modification times (name descending) comes only from the handoff.py comment
  "as ls -tr orders them"; SKILL.md says only "oldest first"
- the POSIX logical working directory (PWD) outside Git comes only from handoff.py working_directory();
  SKILL.md says "the current directory"
- the git-not-on-PATH fallback (cwd root, nobranch) comes only from handoff.py; SKILL.md covers "outside Git"
- the OSError report format `error: <strerror>: <path>` comes only from handoff.py; strerror text differs per
  OS, so only its frame is asserted
- the report of an OSError without a file name, `error: <str(exc)>`, comes only from handoff.py; no real failure
  raises one reliably, so the test runs the script in-process with os.makedirs replaced
- the drive-root join and the POSIX PWD fallbacks run on one OS each; a single machine skips one side
- the "older than 10 days" boundary is asserted one 100 ns tick past 10 days: NTFS stores times in 100 ns units
"""
import errno
import os
import runpy
import sys
import time

import pytest

DAY_NS = 24 * 3600 * 10**9
MAX_AGE_NS = 10 * DAY_NS  # SKILL.md: clean removes snapshots older than 10 days
TICK_NS = 100  # finest modification time NTFS stores
NOW_NS = 1800000000 * 10**9  # fixed clock for clean_snapshots
OLD_NS = 30 * DAY_NS
YOUNG_NS = DAY_NS
NO_MODE = b'error: expected snap, restore, or clean\n'
BAD_TAG = b'error: a tag is 1 to 32 letters or digits\n'


def make_sessions(directory, ages_ns):
    """Creates empty snapshot files aged relative to NOW_NS; returns the directory as str"""
    directory.mkdir(parents=True, exist_ok=True)
    for name, age_ns in ages_ns.items():
        path = directory / name
        path.write_bytes(b'')
        os.utime(str(path), ns=(NOW_NS - age_ns, NOW_NS - age_ns))
    return str(directory)


def sessions_of(root):
    return os.path.join(root, '.ai', 'sessions')


def snapshot_names(snapshots):
    return [name for name, _ in snapshots]


def clean(handoff, sessions, capsysbinary):
    handoff.clean_snapshots(sessions, handoff.list_snapshots(sessions), NOW_NS)
    return capsysbinary.readouterr()


def removed_lines(sessions, names):
    return b''.join(('removed %s\n' % os.path.join(sessions, name)).encode('utf-8') for name in names)


# ---- branch name cleaning ----

@pytest.mark.parametrize('raw, cleaned', [
    ('feat/some-branch-23761', 'featsomebranch23761'),  # SKILL.md example
    ('main', 'main'),
    ('Release_1.2', 'Release12'),
    ('café', 'caf'),
    ('---', ''),
    ('', ''),
])
def test_alnum_only_keeps_only_ascii_letters_and_digits(handoff, raw, cleaned):
    # '-' must stay an unambiguous separator in <branch>-<nnnn>[-<tag>].md
    assert handoff.alnum_only(raw) == cleaned


# ---- mode parsing ----

@pytest.mark.parametrize('argv, expected', [
    (['snap'], ('snap', '')),
    (['snap:Auth'], ('snap', 'auth')),
    (['snap:' + 'A' * 32], ('snap', 'a' * 32)),
    (['snap:7'], ('snap', '7')),
    (['restore'], ('restore', '')),
    (['restore', 'feat/x'], ('restore', '')),
    (['restore:X1', 'feat/x'], ('restore', 'x1')),
    (['clean'], ('clean', '')),
])
def test_parse_mode_accepts_valid_mode_and_lowercases_tag(handoff, argv, expected):
    # the tag is lowercased so Auth and auth are one tag on every OS
    assert handoff.parse_mode(argv) == expected


@pytest.mark.parametrize('argv, reason', [
    ([], 'expected snap, restore, or clean'),
    (['bogus'], 'expected snap, restore, or clean'),
    (['Snap'], 'expected snap, restore, or clean'),
    ([':auth'], 'expected snap, restore, or clean'),
    (['snap:'], 'a tag is 1 to 32 letters or digits'),
    (['snap:' + 'a' * 33], 'a tag is 1 to 32 letters or digits'),
    (['snap:a-b'], 'a tag is 1 to 32 letters or digits'),
    (['restore:a_b'], 'a tag is 1 to 32 letters or digits'),
    (['snap:café'], 'a tag is 1 to 32 letters or digits'),
    (['snap', 'focus'], 'snap takes no argument'),
    (['restore', 'a', 'b'], 'restore takes at most one argument, the branch'),
    (['clean', 'x'], 'clean takes no argument'),
    (['clean:x'], 'clean takes no tag'),
    (['bogus:a-b'], 'a tag is 1 to 32 letters or digits'),  # the tag is checked before the mode
    (['clean:x', 'y'], 'clean takes no argument'),  # the argument count is checked before the tag
])
def test_parse_mode_rejects_invalid_arguments(handoff, argv, reason):
    # SKILL.md Step 1: a missing or unknown mode or an invalid tag is an error, never a guess
    with pytest.raises(handoff.HandoffError) as caught:
        handoff.parse_mode(argv)
    assert str(caught.value) == reason


# ---- git lookup ----

def test_find_git_ignores_relative_path_entries(handoff, fake_git, monkeypatch):
    # a relative PATH entry would let a git planted in the working directory run
    monkeypatch.chdir(os.path.dirname(os.path.dirname(fake_git)))
    monkeypatch.setenv('PATH', os.path.basename(os.path.dirname(fake_git)))
    assert handoff.find_git() is None


def test_find_git_returns_git_from_absolute_path_entry(handoff, fake_git, monkeypatch):
    # the script must still find a normally installed git
    monkeypatch.setenv('PATH', os.path.dirname(fake_git))
    assert handoff.find_git() == fake_git


# ---- path joining ----

@pytest.mark.skipif(os.name != 'nt', reason='drive roots exist only on Windows')
def test_child_of_drive_root_takes_no_double_separator(handoff):
    # a repository at a drive root must print C:\.ai\sessions, not C:\\.ai\sessions
    assert handoff.child('C:\\', os.path.join('.ai', 'sessions')) == 'C:\\.ai\\sessions'


# ---- snapshot listing ----

def test_list_snapshots_of_missing_directory_is_empty(handoff, tmp_path):
    # clean and restore must work before the first snap created .ai/sessions/
    assert handoff.list_snapshots(str(tmp_path / 'absent')) == []


def test_list_snapshots_keeps_only_snapshot_names(handoff, tmp_path):
    # only <branch>-<nnnn>[-<tag>].md files are snapshots; anything else is never counted or deleted
    names = ['main-0001.md', 'main-0002-auth.md', 'notes.md', 'main-001.md', 'main-00001.md',
             'main-0003-Auth.md', 'feat_x-0001.md', 'main-0004.txt', 'main-0005-' + 'a' * 33 + '.md']
    sessions = make_sessions(tmp_path / 'sessions', dict.fromkeys(names, YOUNG_NS))
    assert snapshot_names(handoff.list_snapshots(sessions)) == ['main-0001.md', 'main-0002-auth.md']


def test_list_snapshots_ignores_directories(handoff, tmp_path):
    # a directory named like a snapshot is not a snapshot file
    (tmp_path / 'sessions' / 'main-0000.md').mkdir(parents=True)
    assert handoff.list_snapshots(str(tmp_path / 'sessions')) == []


def test_list_snapshots_sorts_by_name(handoff, tmp_path):
    # scan_branch and clean_snapshots rely on name order to find the highest number
    sessions = make_sessions(tmp_path / 'sessions', dict.fromkeys(['b-0001.md', 'a-0002.md', 'b-0000.md'], YOUNG_NS))
    assert snapshot_names(handoff.list_snapshots(sessions)) == ['a-0002.md', 'b-0000.md', 'b-0001.md']


# ---- branch scan ----

@pytest.mark.parametrize('names, tag, expected', [
    ([], '', (None, None)),
    (['other-0003.md'], '', (None, None)),
    (['mainx-0005.md', 'main-0001.md'], '', (1, 'main-0001.md')),
    (['main-0000.md', 'main-0001-auth.md'], '', (1, 'main-0000.md')),
    (['main-0000-auth.md', 'main-0001-ui.md'], '', (1, None)),
    (['main-0000-auth.md', 'main-0001.md'], 'auth', (1, 'main-0000-auth.md')),
    (['main-0000-auth.md', 'main-0001-auth.md', 'main-0002-ui.md'], 'auth', (2, 'main-0001-auth.md')),
    (['main-0000.md', 'main-0001-ui.md'], 'auth', (1, None)),
])
def test_scan_branch_finds_highest_number_and_newest_match(handoff, tmp_path, names, tag, expected):
    # numbering runs over every tag of the branch; restore picks the highest-numbered snapshot with exactly the tag, or untagged
    sessions = make_sessions(tmp_path / 'sessions', dict.fromkeys(names, YOUNG_NS))
    assert handoff.scan_branch('main', tag, handoff.list_snapshots(sessions)) == expected


# ---- clean rules ----

def test_clean_without_snapshots_keeps_zero(handoff, tmp_path, capsysbinary):
    # clean before any snap reports an empty store instead of failing
    assert clean(handoff, str(tmp_path / 'absent'), capsysbinary).out == b'kept 0\n'


def test_clean_never_removes_when_five_or_fewer_remain(handoff, tmp_path, capsysbinary):
    # never leave fewer than 5 snapshots, however old
    names = ['main-%04d.md' % n for n in range(5)]
    sessions = make_sessions(tmp_path / 'sessions', dict.fromkeys(names, OLD_NS))
    assert clean(handoff, sessions, capsysbinary).out == b'kept 5\n'
    assert sorted(os.listdir(sessions)) == names


def test_clean_removes_old_snapshot_and_reports_its_path(handoff, tmp_path, capsysbinary):
    # the output format is `removed <path>` per deleted file, then `kept <n>`
    ages = {'main-0000.md': OLD_NS}
    ages.update(('main-%04d.md' % n, YOUNG_NS) for n in range(1, 6))
    sessions = make_sessions(tmp_path / 'sessions', ages)
    assert clean(handoff, sessions, capsysbinary).out == removed_lines(sessions, ['main-0000.md']) + b'kept 5\n'
    assert not os.path.exists(os.path.join(sessions, 'main-0000.md'))


@pytest.mark.parametrize('age_ns, expected_tail', [
    (MAX_AGE_NS, b'kept 6\n'),
    (MAX_AGE_NS + TICK_NS, b'kept 5\n'),
])
def test_clean_removes_only_snapshots_older_than_ten_days(handoff, tmp_path, capsysbinary, age_ns, expected_tail):
    # exactly 10 days old is not yet older than 10 days
    ages = {'main-0000.md': age_ns}
    ages.update(('main-%04d.md' % n, YOUNG_NS) for n in range(1, 6))
    sessions = make_sessions(tmp_path / 'sessions', ages)
    assert clean(handoff, sessions, capsysbinary).out.endswith(expected_tail)


def test_clean_keeps_newest_snapshot_of_each_branch(handoff, tmp_path, capsysbinary):
    # a branch never loses its last snapshot to age
    ages = {'other-0000.md': OLD_NS}
    ages.update(('main-%04d.md' % n, YOUNG_NS) for n in range(6))
    sessions = make_sessions(tmp_path / 'sessions', ages)
    assert clean(handoff, sessions, capsysbinary).out == b'kept 7\n'


def test_clean_keeps_newest_snapshot_of_branch_sorting_first(handoff, tmp_path, capsysbinary):
    # the pair key holds the branch: keyed by tag alone, main-0005.md would stand in as aaa's newest
    ages = {'aaa-0000.md': OLD_NS}
    ages.update(('main-%04d.md' % n, YOUNG_NS) for n in range(6))
    sessions = make_sessions(tmp_path / 'sessions', ages)
    assert clean(handoff, sessions, capsysbinary).out == b'kept 7\n'
    assert os.path.exists(os.path.join(sessions, 'aaa-0000.md'))


def test_clean_keeps_newest_snapshot_of_each_tag(handoff, tmp_path, capsysbinary):
    # each branch and tag pair is a separate line of work and keeps its newest snapshot
    ages = {'main-0000-auth.md': OLD_NS}
    ages.update(('main-%04d.md' % n, YOUNG_NS) for n in range(1, 6))
    sessions = make_sessions(tmp_path / 'sessions', ages)
    assert clean(handoff, sessions, capsysbinary).out == b'kept 6\n'


def test_clean_stops_removing_at_five_remaining(handoff, tmp_path, capsysbinary):
    # 8 snapshots, 7 removable: only 3 go, so 5 remain
    ages = {'main-%04d.md' % n: OLD_NS + (7 - n) * DAY_NS for n in range(7)}
    ages['main-0007.md'] = YOUNG_NS
    sessions = make_sessions(tmp_path / 'sessions', ages)
    expected = removed_lines(sessions, ['main-0000.md', 'main-0001.md', 'main-0002.md']) + b'kept 5\n'
    assert clean(handoff, sessions, capsysbinary).out == expected


def test_clean_removes_oldest_modification_time_first(handoff, tmp_path, capsysbinary):
    # under the 5-snapshot floor the oldest files go, whatever their numbers
    ages = {'main-0000.md': 20 * DAY_NS, 'main-0001.md': 40 * DAY_NS, 'main-0002.md': 30 * DAY_NS}
    ages.update(('main-%04d.md' % n, YOUNG_NS) for n in range(3, 7))
    sessions = make_sessions(tmp_path / 'sessions', ages)
    expected = removed_lines(sessions, ['main-0001.md', 'main-0002.md']) + b'kept 5\n'
    assert clean(handoff, sessions, capsysbinary).out == expected


def test_clean_orders_equal_times_by_name_descending(handoff, tmp_path, capsysbinary):
    # ASSUMPTION: per the handoff.py comment, equal times sort as `ls -tr` does
    ages = dict.fromkeys(['main-0000.md', 'main-0001.md', 'main-0002.md'], OLD_NS)
    ages.update(('main-%04d.md' % n, YOUNG_NS) for n in range(3, 7))
    sessions = make_sessions(tmp_path / 'sessions', ages)
    expected = removed_lines(sessions, ['main-0002.md', 'main-0001.md']) + b'kept 5\n'
    assert clean(handoff, sessions, capsysbinary).out == expected


def test_clean_leaves_other_files_alone(handoff, tmp_path, capsysbinary):
    # clean deletes only what it selects; a stray file is neither counted nor removed
    ages = {'notes.md': OLD_NS}
    ages.update(('main-%04d.md' % n, YOUNG_NS) for n in range(6))
    sessions = make_sessions(tmp_path / 'sessions', ages)
    assert clean(handoff, sessions, capsysbinary).out == b'kept 6\n'
    assert os.path.exists(os.path.join(sessions, 'notes.md'))


# ---- end to end: snap ----

def test_snap_prints_first_snapshot_path_under_top_level(repo, run_handoff):
    # numbering starts at 0000 and the root is the Git top-level directory
    result = run_handoff(['snap'], repo.path)
    expected = os.path.join(sessions_of(repo.root), 'main-0000.md') + '\n'
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.encode('utf-8'), b'')


def test_snap_creates_sessions_directory_but_not_the_snapshot(repo, run_handoff):
    # the script reserves the path; the agent writes the file
    run_handoff(['snap'], repo.path)
    assert os.listdir(sessions_of(repo.root)) == []


def test_snap_creates_ai_gitignore_ignoring_everything(repo, run_handoff):
    # snapshots must never show up as untracked files in Git
    run_handoff(['snap'], repo.path)
    with open(os.path.join(repo.root, '.ai', '.gitignore'), 'rb') as f:
        assert f.read() == b'*\n'


def test_snap_from_subdirectory_uses_top_level(repo, run_handoff):
    # every session of a repository shares one store
    repo.write('src/deep/file.txt', 'x\n')
    result = run_handoff(['snap'], repo.path / 'src' / 'deep')
    assert result.stdout == (os.path.join(sessions_of(repo.root), 'main-0000.md') + '\n').encode('utf-8')


def test_snap_numbers_after_highest_snapshot_of_any_tag(repo, run_handoff):
    # <nnnn> is the highest number of the branch over every tag plus one
    make_sessions(repo.path / '.ai' / 'sessions', dict.fromkeys(['main-0000.md', 'main-0003-auth.md'], YOUNG_NS))
    result = run_handoff(['snap'], repo.path)
    assert result.stdout == (os.path.join(sessions_of(repo.root), 'main-0004.md') + '\n').encode('utf-8')


def test_snap_appends_lowercased_tag(repo, run_handoff):
    # Auth and auth are one tag on every OS
    result = run_handoff(['snap:Auth'], repo.path)
    assert result.stdout == (os.path.join(sessions_of(repo.root), 'main-0000-auth.md') + '\n').encode('utf-8')


def test_snap_cleans_branch_name(repo, run_handoff):
    # SKILL.md example: feat/some-branch-23761 becomes featsomebranch23761
    repo.write('a.txt', 'a\n')
    repo.commit('initial')
    repo.git('checkout', '-q', '-b', 'feat/some-branch-23761')
    result = run_handoff(['snap'], repo.path)
    expected = os.path.join(sessions_of(repo.root), 'featsomebranch23761-0000.md') + '\n'
    assert result.stdout == expected.encode('utf-8')


def test_snap_on_detached_head_uses_nobranch(repo, run_handoff):
    # a detached HEAD has no branch name to number under
    repo.write('a.txt', 'a\n')
    repo.commit('initial')
    repo.git('checkout', '-q', '--detach')
    result = run_handoff(['snap'], repo.path)
    assert result.stdout == (os.path.join(sessions_of(repo.root), 'nobranch-0000.md') + '\n').encode('utf-8')


def test_snap_keeps_existing_ignoring_gitignore_unchanged(repo, run_handoff):
    # the user's own .ai/.gitignore is respected when it already hides the sessions
    repo.write('.ai/.gitignore', 'sessions/\n')
    result = run_handoff(['snap'], repo.path)
    assert result.stderr == b''
    with open(os.path.join(repo.root, '.ai', '.gitignore'), 'rb') as f:
        assert f.read() == b'sessions/\n'


def test_snap_warns_when_existing_gitignore_leaves_sessions_visible(repo, run_handoff):
    # the agent must tell the user that snapshots could be committed
    repo.write('.ai/.gitignore', 'unrelated.txt\n')
    result = run_handoff(['snap'], repo.path)
    warning = 'warning: the existing %s does not make Git ignore .ai/sessions/\n' % os.path.join(repo.root, '.ai', '.gitignore')
    assert (result.returncode, result.stderr) == (0, warning.encode('utf-8'))
    assert result.stdout == (os.path.join(sessions_of(repo.root), 'main-0000.md') + '\n').encode('utf-8')


def test_snap_takes_number_9999_when_9998_is_highest(repo, run_handoff):
    # 9999 is the last valid number, not already the overflow
    make_sessions(repo.path / '.ai' / 'sessions', {'main-9998.md': YOUNG_NS})
    result = run_handoff(['snap'], repo.path)
    expected = os.path.join(sessions_of(repo.root), 'main-9999.md') + '\n'
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.encode('utf-8'), b'')


def test_snap_fails_when_number_9999_is_taken(repo, run_handoff):
    # four digits cap the numbering; wrapping around would overwrite history
    make_sessions(repo.path / '.ai' / 'sessions', {'main-9999.md': YOUNG_NS})
    result = run_handoff(['snap'], repo.path)
    error = 'error: no free number left: branch main already reached 9999 in %s\n' % sessions_of(repo.root)
    assert (result.returncode, result.stdout, result.stderr) == (2, b'', error.encode('utf-8'))


def test_snap_with_tag_fails_when_number_9999_is_taken_by_another_tag(repo, run_handoff):
    # numbering is shared over every tag, so another tag exhausts it too
    make_sessions(repo.path / '.ai' / 'sessions', {'main-9999-auth.md': YOUNG_NS})
    result = run_handoff(['snap:ui'], repo.path)
    assert (result.returncode, result.stdout) == (2, b'')
    assert result.stderr.startswith(b'error: no free number left: branch main already reached 9999 in ')


def test_snap_reports_os_error_with_path(repo, run_handoff):
    # ASSUMPTION: per handoff.py, an OSError is reported as `error: <strerror>: <path>` with exit code 2
    repo.write('.ai/sessions', 'a file where the directory belongs\n')
    result = run_handoff(['snap'], repo.path)
    assert (result.returncode, result.stdout) == (2, b'')
    assert result.stderr.startswith(b'error: ')
    assert result.stderr.endswith((': %s\n' % sessions_of(repo.root)).encode('utf-8'))


def test_snap_reports_os_error_without_path_as_its_text(handoff, tmp_path, empty_bin, monkeypatch, capsysbinary):
    # ASSUMPTION: per handoff.py, an OSError that names no file is reported as `error: <str(exc)>`
    def fail_without_filename(*args, **kwargs):
        raise OSError(errno.ENOSPC, 'No space left on device')
    monkeypatch.chdir(str(tmp_path))
    monkeypatch.setenv('PATH', empty_bin)
    monkeypatch.setenv('PWD', str(tmp_path))
    monkeypatch.setattr(sys, 'argv', [handoff.__file__, 'snap'])
    monkeypatch.setattr(os, 'makedirs', fail_without_filename)
    with pytest.raises(SystemExit) as caught:
        runpy.run_path(handoff.__file__, run_name='__main__')
    error = 'error: [Errno %d] No space left on device\n' % errno.ENOSPC
    assert (caught.value.code, capsysbinary.readouterr()) == (2, (b'', error.encode('utf-8')))


# ---- end to end: restore ----

def test_restore_without_tag_skips_tagged_snapshots(repo, run_handoff):
    # without a tag only untagged snapshots match, even when a tagged one has a higher number
    make_sessions(repo.path / '.ai' / 'sessions', dict.fromkeys(['main-0000.md', 'main-0001-auth.md'], YOUNG_NS))
    result = run_handoff(['restore'], repo.path)
    expected = os.path.join(sessions_of(repo.root), 'main-0000.md') + '\n'
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.encode('utf-8'), b'')


def test_restore_without_tag_fails_when_only_tagged_exist(repo, run_handoff):
    # nothing untagged means nothing to restore
    make_sessions(repo.path / '.ai' / 'sessions', {'main-0000-auth.md': YOUNG_NS})
    result = run_handoff(['restore'], repo.path)
    error = 'error: no handoff for branch main with no tag in %s\n' % sessions_of(repo.root)
    assert (result.returncode, result.stdout, result.stderr) == (2, b'', error.encode('utf-8'))


def test_restore_with_tag_prints_highest_numbered_snapshot_of_that_tag(repo, run_handoff):
    # a tag selects one parallel line of work on the branch
    make_sessions(repo.path / '.ai' / 'sessions', dict.fromkeys(['main-0000-auth.md', 'main-0001.md'], YOUNG_NS))
    result = run_handoff(['restore:auth'], repo.path)
    assert result.stdout == (os.path.join(sessions_of(repo.root), 'main-0000-auth.md') + '\n').encode('utf-8')


def test_restore_matches_tag_case_insensitively(repo, run_handoff):
    # the tag is lowercased, so AUTH finds the auth snapshot
    make_sessions(repo.path / '.ai' / 'sessions', {'main-0000-auth.md': YOUNG_NS})
    result = run_handoff(['restore:AUTH'], repo.path)
    assert result.stdout == (os.path.join(sessions_of(repo.root), 'main-0000-auth.md') + '\n').encode('utf-8')


def test_restore_named_branch_is_cleaned(repo, run_handoff):
    # the named branch follows the same A-Za-z0-9 cleaning as the current one
    make_sessions(repo.path / '.ai' / 'sessions', dict.fromkeys(['featx1-0002.md', 'main-0005.md'], YOUNG_NS))
    result = run_handoff(['restore', 'feat/x-1'], repo.path)
    assert result.stdout == (os.path.join(sessions_of(repo.root), 'featx1-0002.md') + '\n').encode('utf-8')


def test_restore_named_branch_cleaned_to_empty_uses_nobranch(repo, run_handoff):
    # a named branch with no letters or digits falls back to nobranch, as a detached HEAD does
    make_sessions(repo.path / '.ai' / 'sessions', dict.fromkeys(['nobranch-0000.md', 'main-0001.md'], YOUNG_NS))
    result = run_handoff(['restore', '/'], repo.path)
    expected = os.path.join(sessions_of(repo.root), 'nobranch-0000.md') + '\n'
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.encode('utf-8'), b'')


def test_restore_when_sessions_is_a_file_fails_with_no_handoff(repo, run_handoff):
    # a file in place of .ai/sessions holds no snapshots, so restore finds none
    repo.write('.ai/sessions', 'a file where the directory belongs\n')
    result = run_handoff(['restore'], repo.path)
    error = 'error: no handoff for branch main with no tag in %s\n' % sessions_of(repo.root)
    assert (result.returncode, result.stdout, result.stderr) == (2, b'', error.encode('utf-8'))


def test_restore_without_snapshot_fails(repo, run_handoff):
    # no snapshot for the branch is an error the agent reports, not an empty path
    result = run_handoff(['restore'], repo.path)
    error = 'error: no handoff for branch main with no tag in %s\n' % sessions_of(repo.root)
    assert (result.returncode, result.stdout, result.stderr) == (2, b'', error.encode('utf-8'))


def test_restore_with_unmatched_tag_fails_naming_the_tag(repo, run_handoff):
    # a snapshot of another tag must not stand in for the requested one
    make_sessions(repo.path / '.ai' / 'sessions', {'main-0000.md': YOUNG_NS})
    result = run_handoff(['restore:auth'], repo.path)
    error = 'error: no handoff for branch main with tag auth in %s\n' % sessions_of(repo.root)
    assert (result.returncode, result.stdout, result.stderr) == (2, b'', error.encode('utf-8'))


def test_restore_writes_nothing(repo, run_handoff):
    # Hard Limits: restore writes nothing
    result = run_handoff(['restore'], repo.path)
    assert (result.returncode, result.stdout) == (2, b'')
    assert not os.path.exists(os.path.join(repo.root, '.ai'))


def test_restore_of_existing_snapshot_creates_no_gitignore(repo, run_handoff):
    # Hard Limits: a successful restore writes nothing either, unlike snap
    make_sessions(repo.path / '.ai' / 'sessions', {'main-0000.md': YOUNG_NS})
    result = run_handoff(['restore'], repo.path)
    expected = os.path.join(sessions_of(repo.root), 'main-0000.md') + '\n'
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.encode('utf-8'), b'')
    assert os.listdir(os.path.join(repo.root, '.ai')) == ['sessions']


# ---- end to end: clean ----

def test_clean_removes_old_snapshots_of_repository(repo, run_handoff):
    # the script applies the real clock and reports native paths under the top level
    now_ns = time.time_ns()
    sessions = sessions_of(repo.root)
    os.makedirs(sessions)
    for n, age_ns in enumerate([OLD_NS] + [YOUNG_NS] * 5):
        path = os.path.join(sessions, 'main-%04d.md' % n)
        open(path, 'wb').close()
        os.utime(path, ns=(now_ns - age_ns, now_ns - age_ns))
    result = run_handoff(['clean'], repo.path)
    expected = removed_lines(sessions, ['main-0000.md']) + b'kept 5\n'
    assert (result.returncode, result.stdout, result.stderr) == (0, expected, b'')


def test_clean_when_sessions_is_a_file_keeps_zero_and_leaves_it(repo, run_handoff):
    # a file in place of .ai/sessions is an empty store, never a target for deletion
    target = repo.write('.ai/sessions', 'a file where the directory belongs\n')
    result = run_handoff(['clean'], repo.path)
    assert (result.returncode, result.stdout, result.stderr) == (0, b'kept 0\n', b'')
    assert target.read_bytes() == b'a file where the directory belongs\n'


# ---- end to end: argument errors ----

@pytest.mark.parametrize('args, stderr', [
    ([], NO_MODE),
    (['bogus'], NO_MODE),
    (['snap:bad-tag'], BAD_TAG),
    (['snap:' + 'a' * 33], BAD_TAG),
    (['clean:old'], b'error: clean takes no tag\n'),
])
def test_invalid_arguments_exit_2_with_error_line(repo, run_handoff, args, stderr):
    # SKILL.md: exit code 2 prints `error: <reason>` on stderr and nothing on stdout
    result = run_handoff(args, repo.path)
    assert (result.returncode, result.stdout, result.stderr) == (2, b'', stderr)


# ---- end to end: outside Git ----

def test_snap_outside_git_uses_current_directory_and_nobranch(outside_git, run_handoff):
    # outside Git the root is the current directory and there is no branch
    result = run_handoff(['snap'], outside_git, {'PWD': str(outside_git)})
    expected = os.path.join(sessions_of(str(outside_git)), 'nobranch-0000.md') + '\n'
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.encode('utf-8'), b'')


def test_snap_outside_git_creates_no_gitignore(outside_git, run_handoff):
    # .ai/.gitignore is created only inside Git
    run_handoff(['snap'], outside_git, {'PWD': str(outside_git)})
    assert os.listdir(str(outside_git / '.ai')) == ['sessions']


def test_snap_without_git_on_path_uses_current_directory_and_nobranch(repo, run_handoff, empty_bin):
    # ASSUMPTION: per handoff.py, a missing git behaves as outside Git, even inside a repository
    work = repo.path / 'work'
    work.mkdir()
    result = run_handoff(['snap'], work, {'PATH': empty_bin, 'PWD': str(work)})
    expected = os.path.join(sessions_of(str(work)), 'nobranch-0000.md') + '\n'
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.encode('utf-8'), b'')


@pytest.mark.skipif(os.name == 'nt', reason='PWD is a POSIX shell convention')
def test_snap_outside_git_keeps_logical_directory_through_symlink(tmp_path, outside_git, run_handoff):
    # ASSUMPTION: per handoff.py, POSIX keeps the shell's logical path rather than resolving symlinks
    link = tmp_path / 'link'
    link.symlink_to(outside_git, target_is_directory=True)
    result = run_handoff(['snap'], link, {'PWD': str(link)})
    assert result.stdout == (os.path.join(sessions_of(str(link)), 'nobranch-0000.md') + '\n').encode('utf-8')


@pytest.mark.skipif(os.name == 'nt', reason='PWD is a POSIX shell convention')
def test_snap_outside_git_ignores_stale_pwd(outside_git, run_handoff):
    # a PWD naming another directory must not redirect the snapshot
    result = run_handoff(['snap'], outside_git, {'PWD': os.path.sep})
    expected = os.path.join(sessions_of(os.path.realpath(str(outside_git))), 'nobranch-0000.md') + '\n'
    assert result.stdout == expected.encode('utf-8')


@pytest.mark.skipif(os.name == 'nt', reason='PWD is a POSIX shell convention')
@pytest.mark.parametrize('pwd', ['.', '/no/such/dir'])
def test_snap_outside_git_falls_back_to_physical_directory_for_unusable_pwd(outside_git, run_handoff, pwd):
    # a relative or missing PWD must neither leak into the path nor fail the snap
    result = run_handoff(['snap'], outside_git, {'PWD': pwd})
    expected = os.path.join(sessions_of(os.path.realpath(str(outside_git))), 'nobranch-0000.md') + '\n'
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.encode('utf-8'), b'')
