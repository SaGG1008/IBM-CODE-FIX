# config_loader.py
# Liest settings.cfg. Selbst geschrieben, weil uns ConfigParser 2013 "zu kompliziert" war.
# (Reads settings.cfg. Hand-rolled, because ConfigParser felt "too complicated" in 2013.)

import difflib
from pathlib import Path

# The default settings file sits next to this module, so it is found whatever the current
# working directory is (the nightly job does not always start in the repo folder).
SETTINGS_FILE = str(Path(__file__).resolve().with_name("settings.cfg"))

KNOWN_KEYS = [
    "service_interval_km",
    "warn_at_percent",
    "report_title",
    "history_file",               # read by analyze.py
    "log_file",                   # read by fleet_report.py
    "mileage_unit",               # accepted but not used: the report always shows miles (UK partner)
]

# Keys that must be whole numbers, with the (min, max) each one may take. None = no upper limit.
NUMERIC_KEYS = {
    "service_interval_km": (1, None),   # 0 would divide by zero in wear_percent
    "warn_at_percent": (0, 100),
}


class ConfigError(ValueError):
    """The settings file (or a value read from it) is missing, malformed or invalid."""


def _check_number(key: str, text: str) -> int:
    """Return text as an int, or raise ConfigError if it is not a whole number in range."""
    try:
        number = int(text)
    except ValueError:
        raise ConfigError(f"{key} must be a whole number, got {text!r}") from None
    low, high = NUMERIC_KEYS.get(key, (None, None))
    if low is not None and number < low:
        raise ConfigError(f"{key} must be at least {low}, got {number}")
    if high is not None and number > high:
        raise ConfigError(f"{key} must be at most {high}, got {number}")
    return number


def load_settings(path: str | None = None) -> dict[str, str]:
    """Read a settings file into a dict of strings.

    Raises ConfigError for a missing file, a line without "=", an unknown (e.g. misspelled)
    key, or a numeric key whose value is not a valid number.
    """
    if path is None:
        path = SETTINGS_FILE
    settings = {}
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
    except FileNotFoundError:
        raise ConfigError(f"settings file not found: {path}") from None
    except UnicodeDecodeError:
        raise ConfigError(f"settings file is not valid UTF-8: {path}") from None
    except OSError as e:
        raise ConfigError(f"cannot read settings file {path}: {e}") from None
    for number, line in enumerate(lines, start=1):
        line = line.strip()
        if line == "" or line.startswith("#"):
            continue
        if "=" not in line:
            raise ConfigError(f"{path} line {number}: expected 'key = value', got {line!r}")
        key, value = line.split("=", 1)          # only the first "=" separates key from value
        key = key.strip()
        value = value.strip()
        if key not in KNOWN_KEYS:
            hint = difflib.get_close_matches(key, KNOWN_KEYS, n=1)
            maybe = f" (did you mean {hint[0]!r}?)" if hint else ""
            raise ConfigError(f"{path} line {number}: unknown setting {key!r}{maybe}")
        if key in NUMERIC_KEYS:
            try:
                _check_number(key, value)
            except ConfigError as e:
                raise ConfigError(f"{path} line {number}: {e}") from None
        settings[key] = value                    # everything stays a string, the callers deal with it
    return settings


def get_int(settings: dict[str, str], key: str, fallback: int) -> int:
    """Return settings[key] as an int, or fallback if the key is absent.

    A present but invalid value raises ConfigError; it is never replaced by the fallback.
    """
    if key in settings:
        return _check_number(key, settings[key])
    return fallback


def require_int(settings: dict[str, str], key: str) -> int:
    """Return settings[key] as an int; a missing key is an error (there is no safe default)."""
    if key not in settings:
        raise ConfigError(f"required setting {key!r} is missing")
    return _check_number(key, settings[key])


def resolve_path(name: str, settings_file: str | None = None) -> Path:
    """Return a file named in the settings as an absolute path.

    A relative name is taken relative to the folder of settings_file (default: the standard
    settings.cfg), not to the current working directory, so the same file is used however
    the job is started.
    """
    path = Path(name)
    if path.is_absolute():
        return path
    return Path(SETTINGS_FILE if settings_file is None else settings_file).parent / path


def get_setting(settings: dict[str, str], key: str, fallback: str = "") -> str:
    # Duplikat von dict.get -- war schon 2013 ueberfluessig. (A duplicate of dict.get.)
    if key in settings:
        return settings[key]
    return fallback
