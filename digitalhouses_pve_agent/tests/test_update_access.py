import io
import json
import time
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import Mock

import pytest

from app.update_access import github_json


@pytest.mark.parametrize("code,headers", [(403, {}), (429, {"Retry-After": "120"}),
                                           (403, {"X-RateLimit-Reset": str(time.time()+240)})])
def test_rate_gate_persists_and_blocks_all_later_calls(tmp_path, code, headers):
    opener = Mock(side_effect=HTTPError("https://example.invalid", code, "rate limit", headers, None))
    with pytest.raises(ValueError, match="rate limit"):
        github_json("https://example.invalid", opener=opener, state_dir=tmp_path)
    state = json.loads((tmp_path / "update_api.json").read_text())
    assert state["next_access_at"] > time.time()
    if not headers:
        assert state["next_access_at"] >= time.time() + 3599
    with pytest.raises(ValueError, match="rate limit"):
        github_json("https://example.invalid", opener=opener, state_dir=tmp_path)
    opener.assert_called_once()


def test_rate_gate_expires(tmp_path):
    (tmp_path / "update_api.json").write_text(json.dumps({"next_access_at": time.time()-1}))
    opener = Mock(return_value=io.BytesIO(b"[]"))
    assert github_json("https://example.invalid", opener=opener, state_dir=tmp_path) == []
    opener.assert_called_once()


def test_bootstrap_embeds_exact_shared_rate_gate():
    root = Path(__file__).resolve().parents[1]
    embedded = (root / "install.sh").read_text().split("# BEGIN SHARED GITHUB ACCESS\n", 1)[1].split("# END SHARED GITHUB ACCESS", 1)[0]
    assert embedded == (root / "app/update_access.py").read_text()
