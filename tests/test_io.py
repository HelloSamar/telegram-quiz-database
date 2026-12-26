import io
import json
import urllib.error

import pytest

from src.telegram_api import TelegramAPI, TelegramError

TOKEN = "123456:SECRET-token"


def api(*outcomes):
    """A client whose HTTP layer returns (or raises) the given outcomes in order."""
    calls = []

    def opener(request, timeout):
        calls.append(request.full_url)
        outcome = outcomes[min(len(calls), len(outcomes)) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return io.BytesIO(json.dumps(outcome).encode())

    return TelegramAPI(TOKEN, opener=opener, sleep=lambda s: None), calls


def http_error(code, body):
    return urllib.error.HTTPError(f"https://api.telegram.org/bot{TOKEN}/x", code, "err", {},
                                  io.BytesIO(json.dumps(body).encode()))


@pytest.mark.parametrize("failure", [
    urllib.error.URLError("boom"),
    ValueError(f"bad url https://api.telegram.org/bot{TOKEN}/getUpdates"),
    http_error(401, {"ok": False, "error_code": 401, "description": "Unauthorized"}),
])
def test_errors_never_contain_the_token(failure):
    client, _ = api(failure)
    with pytest.raises(TelegramError) as caught:
        client.get_updates(0)
    assert "SECRET" not in str(caught.value)
    assert caught.value.__suppress_context__ or caught.value.__context__ is None


def test_get_updates_retries_network_errors_and_rate_limits():
    limited = http_error(429, {"ok": False, "error_code": 429, "parameters": {"retry_after": 1}})
    client, calls = api(urllib.error.URLError("x"), limited, {"ok": True, "result": []})
    assert client.get_updates(0) == [] and len(calls) == 3


def test_report_is_not_resent_after_a_network_error():
    client, calls = api(TimeoutError(), {"ok": True, "result": {}})
    with pytest.raises(TelegramError):
        client.send_message(1, "hi")
    assert len(calls) == 1
