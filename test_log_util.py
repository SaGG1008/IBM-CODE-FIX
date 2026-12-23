# test_log_util.py
import importlib
import logging
import re

import pytest

import fleet_report
import log_util

LINE = re.compile(r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] (.*)$")


def handler_names():
    """Names of OUR handlers on the logger (pytest adds its own nameless capture handlers)."""
    handlers = logging.getLogger(log_util.LOGGER_NAME).handlers
    return sorted(h.name for h in handlers if h.name and h.name.startswith("km_wachter."))


# --- initialisation ---

def test_logger_has_exactly_one_stdout_and_one_buffer_handler():
    assert handler_names() == ["km_wachter.buffer", "km_wachter.stdout"]


def test_logger_does_not_propagate_to_the_root_logger():
    root_records = []

    class Catch(logging.Handler):
        def emit(self, record):
            root_records.append(record)

    catcher = Catch()
    logging.getLogger().addHandler(catcher)
    try:
        log_util.log("hello")
    finally:
        logging.getLogger().removeHandler(catcher)
    assert root_records == []


def test_configure_is_idempotent():
    before = handler_names()
    first = log_util._configure()
    second = log_util._configure()
    assert handler_names() == before
    assert first is second


# --- output compatibility with the old homemade logger ---

def test_log_prints_a_timestamped_line_once(capsys):
    log_util.log("service run started")
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    assert LINE.match(lines[0]).group(1) == "service run started"


def test_log_remembers_the_same_line_in_log_lines(capsys):
    log_util.log("one")
    printed = capsys.readouterr().out.strip()
    assert log_util.LOG_LINES == [printed]


def test_log_output_follows_a_redirected_stdout(capsys):
    log_util.log("redirected")          # capsys swaps sys.stdout after import time
    assert "redirected" in capsys.readouterr().out


def test_debug_is_silent_by_default(capsys):
    log_util.debug("hidden")
    assert capsys.readouterr().out == "" and log_util.LOG_LINES == []


def test_debug_logs_with_prefix_when_enabled(capsys, monkeypatch):
    monkeypatch.setattr(log_util, "DEBUG", True)
    log_util.debug("shown")
    assert LINE.match(capsys.readouterr().out.strip()).group(1) == "DEBUG: shown"


def test_flush_log_appends_lines_to_the_file_and_clears_the_buffer(tmp_path, capsys):
    path = tmp_path / "out.log"
    log_util.log("first")
    log_util.log("second")
    log_util.flush_log(str(path))
    written = path.read_text(encoding="utf-8").splitlines()
    assert [LINE.match(x).group(1) for x in written] == ["first", "second"]
    assert log_util.LOG_LINES == []


def test_flush_log_twice_does_not_repeat_lines(tmp_path):
    path = tmp_path / "out.log"
    log_util.log("a")
    log_util.flush_log(str(path))
    log_util.flush_log(str(path))
    assert len(path.read_text(encoding="utf-8").splitlines()) == 1


def test_flush_log_appends_to_an_existing_file(tmp_path):
    path = tmp_path / "out.log"
    path.write_text("old line\n", encoding="utf-8")
    log_util.log("new")
    log_util.flush_log(str(path))
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "old line" and len(lines) == 2


def test_flush_log_keeps_the_lines_if_writing_fails(tmp_path):
    log_util.log("must not be lost")
    with pytest.raises(OSError):
        log_util.flush_log(str(tmp_path / "no_such_dir" / "out.log"))
    assert len(log_util.LOG_LINES) == 1


# --- repeated imports ---

def test_importing_again_returns_the_same_module_and_adds_no_handlers():
    before = handler_names()
    again = importlib.import_module("log_util")
    assert again is log_util
    assert handler_names() == before


def test_reloading_the_module_does_not_duplicate_handlers_or_output(capsys):
    importlib.reload(log_util)
    importlib.reload(log_util)
    assert handler_names() == ["km_wachter.buffer", "km_wachter.stdout"]
    log_util.log("after reload")
    assert capsys.readouterr().out.count("after reload") == 1
    assert len(log_util.LOG_LINES) == 1


def test_log_lines_stays_the_buffer_after_a_reload():
    importlib.reload(log_util)
    log_util.log("x")
    assert log_util.LOG_LINES is log_util._buffer.lines
    assert len(log_util.LOG_LINES) == 1


# --- several modules sharing the logger ---

def test_child_loggers_from_different_modules_share_one_output_and_buffer(capsys):
    log_util.get_logger("fleet_report").info("from report")
    log_util.get_logger("km_wachter").info("from checker")
    log_util.log("from plain log")
    out = capsys.readouterr().out.splitlines()
    assert [LINE.match(x).group(1) for x in out] == ["from report", "from checker", "from plain log"]
    assert [LINE.match(x).group(1) for x in log_util.LOG_LINES] == ["from report", "from checker", "from plain log"]


def test_get_logger_without_a_name_is_the_shared_logger():
    assert log_util.get_logger() is logging.getLogger("km_wachter")
    assert log_util.get_logger("x").parent is log_util.get_logger()


def test_fleet_report_logs_through_the_shared_logger(monkeypatch, capsys):
    monkeypatch.setattr(fleet_report, "load_settings", lambda: {"report_title": "My Title"})
    monkeypatch.setattr(fleet_report, "flush_log", lambda path: None)
    fleet_report.print_report([])
    assert len(log_util.LOG_LINES) == 1 and log_util.LOG_LINES[0].endswith("My Title")
    assert capsys.readouterr().out.count("My Title") == 1


def test_buffer_is_not_shared_with_other_loggers(capsys):
    other = logging.getLogger("some.other.library")
    other.warning("not ours")
    assert log_util.LOG_LINES == []


def test_fresh_interpreter_has_exactly_two_handlers_even_after_reimport_and_reload():
    """Outside pytest: no capture handlers, so the full handler list can be checked exactly."""
    import subprocess
    import sys
    code = (
        "import importlib, logging, log_util, fleet_report, km_wachter;"
        "importlib.import_module('log_util'); importlib.reload(log_util); importlib.reload(log_util);"
        "h = logging.getLogger('km_wachter').handlers;"
        "print(sorted(x.name for x in h), len(logging.getLogger().handlers))"
    )
    result = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True,
                            cwd=str(__import__("pathlib").Path(__file__).parent), check=True)
    assert result.stdout.strip() == "['km_wachter.buffer', 'km_wachter.stdout'] 0"
