# test_config_loader.py
from pathlib import Path

import pytest

import config_loader
import km_wachter
from config_loader import ConfigError, get_int, get_setting, load_settings

REAL_SETTINGS = Path(__file__).parent / "settings.cfg"


def write_cfg(tmp_path, text):
    path = tmp_path / "test.cfg"
    path.write_text(text, encoding="utf-8")
    return str(path)


# --- the real settings.cfg and the code must agree (the file says "keep them identical, always") ---

def test_real_settings_file_loads():
    s = load_settings(str(REAL_SETTINGS))
    assert s["report_title"] == "Vossberg Mobility - nightly fleet report"
    assert s["history_file"] == "fleet_history.csv"


def test_settings_cfg_matches_the_constants_in_km_wachter():
    s = load_settings(str(REAL_SETTINGS))
    assert get_int(s, "service_interval_km", -1) == km_wachter.SERVICE_INTERVAL_KM == 15000
    assert get_int(s, "warn_at_percent", -1) == km_wachter.WARN_AT_PERCENT == 80


# --- normal parsing ---

def test_parses_keys_values_comments_and_blank_lines(tmp_path):
    path = write_cfg(tmp_path, "# a comment\n\nwarn_at_percent = 80\nlog_file=out.log\n")
    assert load_settings(path) == {"warn_at_percent": "80", "log_file": "out.log"}


def test_empty_file_gives_empty_settings(tmp_path):
    assert load_settings(write_cfg(tmp_path, "")) == {}


def test_empty_value_is_allowed(tmp_path):
    assert load_settings(write_cfg(tmp_path, "report_title =\n")) == {"report_title": ""}


def test_default_path_is_the_settings_file_next_to_the_module_whatever_the_cwd(tmp_path, monkeypatch):
    # Replaces the old "default is settings.cfg in the current directory" test: that behaviour
    # made the nightly job fail whenever it was started outside the repo folder.
    (tmp_path / "settings.cfg").write_text("mileage_unit = decoy\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)                   # a decoy file in the cwd must be ignored
    assert load_settings() == load_settings(str(REAL_SETTINGS))
    assert load_settings()["warn_at_percent"] == "80"


def test_default_settings_path_is_absolute_and_beside_the_module():
    assert Path(config_loader.SETTINGS_FILE).is_absolute()
    assert Path(config_loader.SETTINGS_FILE) == Path(config_loader.__file__).resolve().with_name("settings.cfg")


# --- regression: a value containing "=" was cut at the second "=" ---

def test_value_containing_equals_sign_is_kept_whole(tmp_path):
    path = write_cfg(tmp_path, "report_title = Fleet = nightly = report\n")
    assert load_settings(path)["report_title"] == "Fleet = nightly = report"


# --- regression: unknown / misspelled keys were silently dropped ---

def test_unknown_key_is_rejected_with_line_number(tmp_path):
    path = write_cfg(tmp_path, "report_title = x\nsomething_else = 1\n")
    with pytest.raises(ConfigError, match=r"line 2: unknown setting 'something_else'"):
        load_settings(path)


def test_misspelled_key_gets_a_suggestion(tmp_path):
    path = write_cfg(tmp_path, "warn_at_precent = 80\n")
    with pytest.raises(ConfigError, match="did you mean 'warn_at_percent'"):
        load_settings(path)


def test_key_with_no_name_is_rejected(tmp_path):
    with pytest.raises(ConfigError, match="unknown setting"):
        load_settings(write_cfg(tmp_path, "= 80\n"))


# --- regression: malformed lines were silently skipped ---

def test_line_without_equals_is_rejected_with_line_number(tmp_path):
    path = write_cfg(tmp_path, "report_title = x\nthis line is broken\n")
    with pytest.raises(ConfigError, match=r"line 2: expected 'key = value'"):
        load_settings(path)


# --- regression: invalid numbers were silently replaced by the fallback ---

@pytest.mark.parametrize("bad", ["eighty", "", "80.5", "8 0", "1e3"])
def test_non_numeric_value_is_rejected_at_load_time(tmp_path, bad):
    with pytest.raises(ConfigError, match="warn_at_percent must be a whole number"):
        load_settings(write_cfg(tmp_path, f"warn_at_percent = {bad}\n"))


@pytest.mark.parametrize("text", [
    "service_interval_km = 0",      # would divide by zero
    "service_interval_km = -15000",
    "warn_at_percent = -1",
    "warn_at_percent = 101",
])
def test_out_of_range_number_is_rejected(tmp_path, text):
    with pytest.raises(ConfigError):
        load_settings(write_cfg(tmp_path, text + "\n"))


@pytest.mark.parametrize("text", ["warn_at_percent = 0", "warn_at_percent = 100", "service_interval_km = 1"])
def test_range_limits_themselves_are_accepted(tmp_path, text):
    assert load_settings(write_cfg(tmp_path, text + "\n"))


def test_error_message_names_the_file_and_line(tmp_path):
    path = write_cfg(tmp_path, "\nwarn_at_percent = abc\n")
    with pytest.raises(ConfigError) as info:
        load_settings(path)
    assert path in str(info.value) and "line 2" in str(info.value)


def test_get_int_returns_the_number():
    assert get_int({"warn_at_percent": "80"}, "warn_at_percent", -1) == 80


def test_get_int_uses_fallback_only_when_key_is_absent():
    assert get_int({}, "warn_at_percent", 80) == 80


def test_get_int_raises_on_an_invalid_value_instead_of_using_the_fallback():
    with pytest.raises(ConfigError):
        get_int({"warn_at_percent": "eighty"}, "warn_at_percent", 80)


def test_get_int_applies_the_range_check():
    with pytest.raises(ConfigError):
        get_int({"service_interval_km": "0"}, "service_interval_km", 15000)


def test_get_setting_returns_value_or_fallback():
    assert get_setting({"log_file": "a.log"}, "log_file", "x.log") == "a.log"
    assert get_setting({}, "log_file", "x.log") == "x.log"
    assert get_setting({}, "log_file") == ""


# --- regression: missing / unreadable files ---

def test_missing_file_raises_a_clear_config_error(tmp_path):
    missing = str(tmp_path / "nope.cfg")
    with pytest.raises(ConfigError, match="settings file not found"):
        load_settings(missing)


def test_missing_default_file_raises_a_clear_config_error(tmp_path, monkeypatch):
    missing = str(tmp_path / "gone" / "settings.cfg")
    monkeypatch.setattr(config_loader, "SETTINGS_FILE", missing)
    with pytest.raises(ConfigError, match="settings file not found") as info:
        load_settings()
    assert missing in str(info.value)


def test_a_directory_instead_of_a_file_raises_a_config_error(tmp_path):
    with pytest.raises(ConfigError, match="cannot read settings file"):
        load_settings(str(tmp_path))


def test_file_that_is_not_utf8_raises_a_config_error(tmp_path):
    path = tmp_path / "bad.cfg"
    path.write_bytes(b"report_title = \xff\xfe\x00bad\n")
    with pytest.raises(ConfigError, match="not valid UTF-8"):
        load_settings(str(path))


def test_non_ascii_text_in_values_and_comments_is_read_correctly(tmp_path):
    path = write_cfg(tmp_path, "# Wartungsregeln \u2014 Fleet Ops\nreport_title = Fl\u00fcgel\n")
    assert load_settings(path) == {"report_title": "Fl\u00fcgel"}


def test_config_error_is_a_value_error():
    assert issubclass(ConfigError, ValueError)


# --- regression: the file handle was never closed if parsing failed ---

@pytest.mark.parametrize("text", ["warn_at_percent = 80\n", "unknown_key = 1\n", "no equals here\n"])
def test_file_is_closed_whether_parsing_succeeds_or_fails(tmp_path, monkeypatch, text):
    path = write_cfg(tmp_path, text)
    opened = []
    real_open = open

    def tracking_open(*args, **kwargs):
        f = real_open(*args, **kwargs)
        opened.append(f)
        return f

    monkeypatch.setattr(config_loader, "open", tracking_open, raising=False)
    try:
        load_settings(path)
    except ConfigError:
        pass
    assert len(opened) == 1 and opened[0].closed


# --- require_int: a rule value must come from the file, never from a silent default ---

def test_require_int_returns_the_number():
    assert config_loader.require_int({"warn_at_percent": "80"}, "warn_at_percent") == 80


def test_require_int_raises_when_the_key_is_missing():
    with pytest.raises(ConfigError, match="required setting 'warn_at_percent' is missing"):
        config_loader.require_int({}, "warn_at_percent")


def test_require_int_raises_on_an_invalid_value():
    with pytest.raises(ConfigError, match="must be a whole number"):
        config_loader.require_int({"warn_at_percent": "x"}, "warn_at_percent")


# --- resolve_path: files named in settings.cfg do not depend on the working directory ---

def test_resolve_path_leaves_an_absolute_path_alone(tmp_path):
    target = tmp_path / "x.log"
    assert config_loader.resolve_path(str(target)) == target


def test_resolve_path_puts_a_relative_name_next_to_settings_cfg(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    expected = Path(config_loader.SETTINGS_FILE).parent / "x.log"
    assert config_loader.resolve_path("x.log") == expected
    assert expected.is_absolute()


def test_resolve_path_can_use_another_settings_file(tmp_path):
    other = tmp_path / "sub" / "settings.cfg"
    assert config_loader.resolve_path("x.log", str(other)) == tmp_path / "sub" / "x.log"


def test_resolve_path_follows_a_patched_default_settings_file(monkeypatch, tmp_path):
    monkeypatch.setattr(config_loader, "SETTINGS_FILE", str(tmp_path / "settings.cfg"))
    assert config_loader.resolve_path("x.log") == tmp_path / "x.log"