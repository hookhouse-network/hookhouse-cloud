"""30 Nov: YouTube playlist / caption refusals logged only "403 Forbidden"; the error now carries YouTube's reason."""
import pytest
import requests

from engine import publish


class R:
    status_code = 403
    url = "https://www.googleapis.com/youtube/v3/playlistItems"

    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body

    def raise_for_status(self):
        raise requests.HTTPError("403 Client Error: Forbidden", response=self)


def test_the_reason_is_in_the_error():
    with pytest.raises(requests.HTTPError, match="YouTube reason: quotaExceeded"):
        publish._yt_raise(R({"error": {"errors": [{"reason": "quotaExceeded"}]}}))


def test_no_reason_keeps_the_original_error():
    with pytest.raises(requests.HTTPError, match="^403 Client Error: Forbidden$"):
        publish._yt_raise(R({}))
