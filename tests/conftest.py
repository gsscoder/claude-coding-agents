"""Shared fixtures for the tests of the workflow skill scripts: handoff.py and census.py

The scripts are not packages, so they load as modules from their real paths. End-to-end fixtures run
them as `python -I <script>` inside throwaway Git repositories with Git configuration isolated from
the developer's machine; they skip when git is not on PATH
"""
import importlib.util
import os
import shutil
import subprocess
import sys

import pytest

# The scripts ship inside the skill directories: a __pycache__ written next to them would ship too
sys.dont_write_bytecode = True

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW_SKILLS = os.path.join(REPO_ROOT, 'skills', 'workflow')
HANDOFF_SCRIPT = os.path.join(WORKFLOW_SKILLS, 'handoff', 'scripts', 'handoff.py')
CENSUS_SCRIPT = os.path.join(WORKFLOW_SKILLS, 'change-report', 'scripts', 'census.py')
RULES_PATH = os.path.join(WORKFLOW_SKILLS, 'change-report', 'rules.tsv')


def load_script(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='session')
def handoff():
    return load_script('handoff_script', HANDOFF_SCRIPT)


@pytest.fixture(scope='session')
def census():
    return load_script('census_script', CENSUS_SCRIPT)


@pytest.fixture(scope='session')
def rules_path():
    """The rules.tsv that census.py loads from <script dir>/../rules.tsv"""
    return RULES_PATH


@pytest.fixture(scope='session')
def git_env(tmp_path_factory):
    """Environment for git and the scripts: no developer or system Git configuration, no repository above the test sandbox"""
    if shutil.which('git') is None:
        pytest.skip('git is not on PATH')
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    env.update({
        'GIT_CONFIG_GLOBAL': os.devnull,
        'GIT_CONFIG_SYSTEM': os.devnull,
        'GIT_CONFIG_NOSYSTEM': '1',
        'GIT_CEILING_DIRECTORIES': str(tmp_path_factory.getbasetemp()),
    })
    return env


class GitRepo:
    """A throwaway repository on branch main, driven through the git CLI"""

    def __init__(self, path, env):
        self.path = path
        self.env = env
        path.mkdir(parents=True, exist_ok=True)
        self.git('-c', 'init.defaultBranch=main', 'init', '-q')
        self.git('config', 'user.name', 'Test User')
        self.git('config', 'user.email', 'test@example.com')
        self.git('config', 'core.autocrlf', 'false')

    def git(self, *args):
        """Runs git in the repository and returns its stdout without the final newline; fails the test on a non-zero exit"""
        proc = subprocess.run(['git'] + list(args), cwd=str(self.path), env=self.env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if proc.returncode != 0:
            raise AssertionError('git %s failed with exit code %d: %s'
                                 % (' '.join(args), proc.returncode, proc.stderr.decode('utf-8', 'replace')))
        return proc.stdout.decode('utf-8').rstrip('\n')

    def write(self, relpath, content):
        """Writes a file given by its '/'-separated repository path; str content is written as UTF-8"""
        target = self.path.joinpath(*relpath.split('/'))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content if isinstance(content, bytes) else content.encode('utf-8'))
        return target

    def commit(self, message):
        """Stages everything and commits; returns the new commit hash"""
        self.git('add', '-A')
        self.git('commit', '-q', '-m', message)
        return self.git('rev-parse', 'HEAD')

    @property
    def root(self):
        """The top-level directory as Git reports it, in native form"""
        return os.path.normpath(self.git('rev-parse', '--show-toplevel'))


@pytest.fixture
def repo(tmp_path, git_env):
    return GitRepo(tmp_path / 'repo', git_env)


@pytest.fixture
def outside_git(tmp_path, git_env):
    """A directory that no repository contains; GIT_CEILING_DIRECTORIES stops discovery above the sandbox"""
    path = tmp_path / 'outside'
    path.mkdir()
    return path


def run_script(env, script, args, cwd, env_overrides):
    merged = dict(env)
    merged.update(env_overrides or {})
    return subprocess.run([sys.executable, '-I', script] + list(args), cwd=str(cwd), env=merged,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)


@pytest.fixture
def run_handoff(git_env):
    """Runs handoff.py; returns the CompletedProcess with stdout and stderr as bytes"""
    def run(args, cwd, env_overrides=None):
        return run_script(git_env, HANDOFF_SCRIPT, args, cwd, env_overrides)
    return run


@pytest.fixture
def run_census(git_env):
    """Runs census.py; returns the CompletedProcess with stdout and stderr as bytes"""
    def run(args, cwd, env_overrides=None):
        return run_script(git_env, CENSUS_SCRIPT, args, cwd, env_overrides)
    return run


@pytest.fixture
def fake_git(tmp_path):
    """An empty executable named like git in <tmp>/bin; returns its absolute path"""
    directory = tmp_path / 'bin'
    directory.mkdir()
    fake = directory / ('git.exe' if os.name == 'nt' else 'git')
    fake.write_bytes(b'')
    fake.chmod(0o755)
    return str(fake)


@pytest.fixture
def empty_bin(tmp_path):
    """A PATH holding no executable, so the scripts find no git"""
    path = tmp_path / 'empty-bin'
    path.mkdir()
    return str(path)
