"""Configuration. The only module that reads environment variables.

Values come from the process environment, then from a `.env` file in the working
directory for anything not already set (so a key can be added without restarting
the editor). Secrets are never written anywhere by this module, and are kept out of
BlackboxConfig so they can't leak through a repr or a log line.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DOTENV_FILE = ".env"
PROVIDERS = ("gemini", "anthropic")
DEFAULT_MODELS = {"gemini": "gemini-3.5-flash", "anthropic": "claude-opus-5-5"}
DEFAULT_EFFORT = "high"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
# Accepted names for a Vertex AI express-mode key; the first one set wins.
GEMINI_KEY_NAMES = ("expresskey", "VERTEX_EXPRESS_KEY", "GOOGLE_API_KEY")
ANTHROPIC_KEY_NAMES = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


@dataclass(frozen=True)
class BlackboxConfig:
    provider: str
    model: str
    effort: str
    use_fallbacks: bool
    cache_dir: str
    has_credentials: bool
    find_fix: bool = True   # the "where to fix" call after the verdict; `blackbox --no-fix` turns it off


def load_dotenv(path: str | Path = DOTENV_FILE) -> None:
    """Copy KEY=VALUE lines from a .env file into os.environ, without overriding."""
    file = Path(path)
    if not file.is_file():
        return
    # utf-8-sig: Windows Notepad may save a BOM, which would otherwise hide the first key
    for line in file.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def blackbox_config() -> BlackboxConfig:
    load_dotenv()
    provider = os.environ.get("BLACKBOX_PROVIDER") or ("gemini" if gemini_api_key() and not _first_set(ANTHROPIC_KEY_NAMES)
                                                      else "anthropic")
    if provider not in PROVIDERS:
        raise ValueError(f"BLACKBOX_PROVIDER must be one of {PROVIDERS}, got {provider!r}")
    effort = os.environ.get("BLACKBOX_EFFORT", DEFAULT_EFFORT)
    if effort not in EFFORTS:
        raise ValueError(f"BLACKBOX_EFFORT must be one of {EFFORTS}, got {effort!r}")
    credentials = gemini_api_key() if provider == "gemini" else _first_set(ANTHROPIC_KEY_NAMES)
    return BlackboxConfig(
        provider=provider,
        model=os.environ.get("BLACKBOX_MODEL", DEFAULT_MODELS[provider]),
        effort=effort,
        use_fallbacks=os.environ.get("BLACKBOX_FALLBACKS", "1") != "0",
        cache_dir=os.environ.get("BLACKBOX_CACHE_DIR", ".cache/blackbox"),
        has_credentials=bool(credentials),
    )


def gemini_api_key() -> str:
    load_dotenv()
    return _first_set(GEMINI_KEY_NAMES)


def _first_set(names: tuple[str, ...]) -> str:
    return next((os.environ[n] for n in names if os.environ.get(n)), "")
