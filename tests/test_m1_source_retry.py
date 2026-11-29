from io import BytesIO
from unittest.mock import patch

import pytest
import requests

from src.crawling.download import download_version


@pytest.mark.parametrize("first_body,declared_length", [(b"partial", 100), (b"<html>Busy</html>", 17)])
def test_bad_http_200_retries_and_commits_only_the_complete_source(tmp_path, first_body, declared_length):
    source = rb"\documentclass{article}\begin{document}Done.\end{document}"
    responses = []
    for body, size in [(first_body, declared_length), (source, len(source))]:
        response = requests.Response()
        response.status_code = 200
        response.headers.update({"Content-Length": str(size), "Retry-After": "9"})
        response.raw = BytesIO(body)
        responses.append(response)
    policy = dict(timeout_seconds=5, arxiv_delay_seconds=3, s2_delay_seconds=3,
                  max_attempts=2, backoff_cap_seconds=4, user_agent="test")
    target = tmp_path / "v1"
    with patch("src.crawling.download.requests.get", side_effect=responses) as http, \
            patch("src.crawling.download.time.sleep") as sleep:
        result = download_version("2609.02834", 1, target, policy=policy)
        assert result["status"] == "success" and result["attempts"] == 2
        assert next(target.glob("*.tex")).read_bytes() == source
        assert sleep.call_args.args == (9,)
        assert download_version("2609.02834", 1, target, policy=policy)["used_cache"]
        assert http.call_count == 2
