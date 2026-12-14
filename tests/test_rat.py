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

from unittest.mock import MagicMock

import pytest

from adbc_drivers_dev.rat import cli


@pytest.mark.parametrize("hook,venv", [(True, True), (False, True), (True, False)])
def test_cache_dir(monkeypatch, tmp_path, hook, venv):
    monkeypatch.delenv("PRE_COMMIT", raising=False)
    if hook:
        monkeypatch.setenv("PRE_COMMIT", "1")
    monkeypatch.setattr(cli.sys, "prefix", str(tmp_path))
    monkeypatch.setattr(cli.sys, "base_prefix", "" if venv else str(tmp_path))
    standalone = tmp_path / "standalone"
    monkeypatch.setattr(cli.platformdirs, "user_cache_dir", lambda *_: standalone)
    expected = tmp_path / "share/adbc-drivers-dev" if hook and venv else standalone
    assert cli._rat_cache_dir() == expected


def test_download_retry_and_reuse(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "_rat_cache_dir", lambda: tmp_path)
    get = MagicMock()
    monkeypatch.setattr(cli.requests, "get", get)
    chunks = get.return_value.__enter__.return_value.iter_content
    chunks.side_effect = [OSError("interrupted"), [b"jar"]]
    with pytest.raises(OSError, match="interrupted"):
        cli._get_rat_jar()
    assert list(tmp_path.iterdir()) == []
    assert cli._get_rat_jar().read_bytes() == b"jar"
    assert cli._get_rat_jar().read_bytes() == b"jar"
    assert get.call_count == 2
