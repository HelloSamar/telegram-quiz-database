"""Minimal Telegram Bot API client (standard library only).

Error messages never contain the request URL, because the URL holds the bot token.
"""
import json
import logging
import time
import urllib.error
import urllib.request

log = logging.getLogger("quizfetch")
MAX_ATTEMPTS = 3


class TelegramError(RuntimeError):
    pass


class TelegramAPI:
    def __init__(self, token, opener=urllib.request.urlopen, sleep=time.sleep):
        self._base = f"https://api.telegram.org/bot{token}/"
        self._open = opener
        self._sleep = sleep

    def get_updates(self, offset, limit=100):
        """Return pending updates. Telegram forgets every update whose id is below `offset`."""
        return self._call("getUpdates", retry_errors=True, offset=offset, limit=limit,
                          timeout=0, allowed_updates=["message", "channel_post"])

    def send_message(self, chat_id, text):
        # Not retried after a network or server error: the message may already have been
        # delivered, and a retry would send the report twice.
        return self._call("sendMessage", retry_errors=False, chat_id=chat_id, text=text)

    def _call(self, method, retry_errors, **params):
        body = json.dumps(params).encode()
        for attempt in range(1, MAX_ATTEMPTS + 1):
            last = attempt == MAX_ATTEMPTS
            try:
                request = urllib.request.Request(
                    self._base + method, body, {"Content-Type": "application/json"})
                with self._open(request, timeout=30) as response:
                    data = json.load(response)
            except urllib.error.HTTPError as err:
                data = _error_body(err)
            except Exception as err:  # network, TLS, bad JSON; the text may include the URL
                if retry_errors and not last:
                    self._sleep(2 ** attempt)
                    continue
                raise TelegramError(f"{method}: network error ({type(err).__name__})") from None

            if data.get("ok"):
                return data["result"]
            code = data.get("error_code")
            if code == 429 and not last:  # rate limited: Telegram did not act on the request
                wait = (data.get("parameters") or {}).get("retry_after", 5)
                if wait <= 60:
                    log.warning("Rate limited, waiting %ss", wait)
                    self._sleep(wait + 1)
                    continue
            if retry_errors and not last and isinstance(code, int) and code >= 500:
                self._sleep(2 ** attempt)
                continue
            raise TelegramError(f"{method} failed: {code} {data.get('description')}")


def _error_body(err):
    try:
        body = json.load(err)
        if isinstance(body, dict):
            return body
    except Exception:
        pass
    return {"ok": False, "error_code": err.code, "description": "HTTP error"}
