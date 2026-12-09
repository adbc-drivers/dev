# Copyright (c) 2026 ADBC Drivers Contributors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#         http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import subprocess
import sys

import pytest

from adbc_drivers_dev import release


@pytest.mark.parametrize("prefix", ["", "rust/"])
def test_release_changelog(tmp_path, prefix, monkeypatch, capsys):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)

    git("init", "--quiet")
    git("config", "user.name", "Test User")
    git("config", "user.email", "test@example.com")
    driver = tmp_path / prefix
    driver.mkdir(exist_ok=True)
    versions = ["v1.0.0", "v1.1.0-rc1", "v1.1.0-rc2", "v1.1.0"]
    for version in versions:
        (driver / "manifest.toml").write_text(f'name = "Test"\nversion = "{version}"\n')
        git("add", ".")
        git("commit", "--quiet", "-m", f"fix: {version}")
        git("tag", prefix + version)

    # Ensure tags for siblings don't get counted
    git("tag", "go/v1.0.1", prefix + versions[2])
    for version, expected in zip(versions, [[0], [1], [2], [1, 2, 3]], strict=True):
        monkeypatch.setattr(
            sys, "argv", ["release", str(tmp_path), prefix + version, "--dry-run"]
        )
        release.main()
        notes = capsys.readouterr().out.split("## Detailed Changelog\n")[1]
        subjects = [
            line.split(": ", 1)[1]
            for line in notes.splitlines()
            if line.startswith("- ")
        ]
        assert sorted(subjects) == sorted(f"fix: {versions[i]}" for i in expected)
