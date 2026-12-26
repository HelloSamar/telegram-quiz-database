"""Settings from environment variables."""
import os
import re
from dataclasses import dataclass, field

_TOKEN = re.compile(r"\d+:[A-Za-z0-9_-]+")


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    bot_token: str = field(repr=False)  # never printed
    admin_ids: frozenset  # who may run /start; anyone may send quizzes


def load_config(env=None):
    env = os.environ if env is None else env
    token = env.get("BOT_TOKEN", "").strip()
    if not _TOKEN.fullmatch(token):
        raise ConfigError("BOT_TOKEN is missing or malformed. Set it as a repository secret.")
    ids = [part for part in re.split(r"[,\s]+", env.get("ALLOWED_USER_IDS", "")) if part]
    # Negative (group) ids are accepted because the old bot accepted them; they cannot run /start.
    if not ids or not all(part.removeprefix("-").isdigit() for part in ids):
        raise ConfigError("ALLOWED_USER_IDS must list the admin's numeric Telegram user id(s).")
    return Config(token, frozenset(int(part) for part in ids))
