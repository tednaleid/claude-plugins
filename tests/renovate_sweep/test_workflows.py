# ABOUTME: tests for renovate_sweep's workflow trigger detection, remote URL
# ABOUTME: normalization, and discovery of local checkouts
import subprocess

from renovate_sweep import find_checkouts, normalize_remote, push_only_workflows

DEPLOY = "name: Deploy\non:\n  push:\n    branches: [main]\n"
CI = "on:\n  push:\n    branches: [main]\n  pull_request:\n"
RELEASE = "on:\n  push:\n    tags: ['v*']\n"
BARE = "on: push\n"
LIST = "on: [push, pull_request]\n"
OTHER_BRANCH = "on:\n  push:\n    branches: [release]\n"


def test_push_only_workflows():
    files = {"deploy.yml": DEPLOY, "ci.yml": CI, "release.yml": RELEASE,
             "bare.yml": BARE, "list.yml": LIST, "other.yml": OTHER_BRANCH, "broken.yml": ": : :"}
    assert push_only_workflows(files, "main") == ["bare.yml", "deploy.yml"]


def test_push_only_workflows_tolerates_non_string_branch_patterns():
    assert push_only_workflows({"a.yml": "on:\n  push:\n    branches: [1.0, main]\n"}, "main") == ["a.yml"]
    assert push_only_workflows({"a.yml": "on: [push, {pull_request: {branches: [main]}}]\n"}, "main") == []


def test_normalize_remote():
    assert normalize_remote("git@github.com:TedNaleid/Quoth.git") == "tednaleid/quoth"
    assert normalize_remote("https://github.com/tednaleid/quoth") == "tednaleid/quoth"
    assert normalize_remote("https://github.com/tednaleid/quoth.git") == "tednaleid/quoth"
    assert normalize_remote("git@gitlab.com:x/y.git") is None


def test_find_checkouts(tmp_path):
    with_origin = tmp_path / "a"
    subprocess.run(["git", "init", "-q", str(with_origin)], check=True)
    subprocess.run(["git", "-C", str(with_origin), "remote", "add", "origin", "git@github.com:o/a.git"], check=True)
    (tmp_path / "b").mkdir()
    subprocess.run(["git", "init", "-q", str(tmp_path / "c")], check=True)
    assert find_checkouts(tmp_path) == {"o/a": with_origin}
