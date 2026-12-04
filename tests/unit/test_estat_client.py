"""The e-Stat application id is read from the file the host setting PGDT_ESTAT_APPID_FILE names, never from code or the repository.

dt/ingest/estat_client.py asks dt/paths.py for the setting (the environment, else the host env file) and reads the first line of that
file. Unset, missing or empty, it stops and names the setting; there is no fallback. No test here reaches e-Stat: the id is a stand-in.
"""

import importlib.util
import pathlib
import re

import pytest

from dt import paths

REPO = pathlib.Path(__file__).resolve().parents[2]
CLIENT = REPO / "dt" / "ingest" / "estat_client.py"
SETTING = "PGDT_ESTAT_APPID_FILE"
STAND_IN = "stand-in-application-id"  # no real id is ever written in a test


@pytest.fixture
def client(monkeypatch, tmp_path):
    """The client module, loaded by its file, with no host env file and the setting unset."""
    monkeypatch.setenv("PGDT_HOST_ENV", str(tmp_path / "absent.env"))
    monkeypatch.delenv(SETTING, raising=False)
    spec = importlib.util.spec_from_file_location("estat_client_under_test", CLIENT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.appid.cache_clear()
    yield mod
    mod.appid.cache_clear()


def test_the_setting_is_listed_in_the_template_and_the_client_asks_for_it(client):
    assert SETTING in paths.names()
    assert client.SETTING == SETTING


def test_the_id_comes_from_the_file_the_environment_names(client, monkeypatch, tmp_path):
    secret = tmp_path / "estat_appid.txt"
    secret.write_text("﻿" + STAND_IN + "\r\nignored second line\n", encoding="utf-8")
    monkeypatch.setenv(SETTING, str(secret))
    assert client.appid() == STAND_IN


def test_the_id_comes_from_the_file_the_host_env_file_names(client, monkeypatch, tmp_path):
    secret = tmp_path / "estat_appid.txt"
    secret.write_text(STAND_IN + "\n", encoding="utf-8")
    host_env = tmp_path / "host.env"
    host_env.write_text(f"{SETTING}={secret.as_posix()}   # the e-Stat id\n", encoding="utf-8")
    monkeypatch.setenv("PGDT_HOST_ENV", str(host_env))
    assert client.appid() == STAND_IN


def test_an_unset_setting_stops_and_names_it(client):
    with pytest.raises(paths.Unset, match=f"{SETTING} is not set"):
        client.appid()


@pytest.mark.parametrize("content", [None, "", "  \n\n"])
def test_a_missing_or_empty_file_stops_and_names_the_setting(
    client, monkeypatch, tmp_path, content
):
    secret = tmp_path / "estat_appid.txt"
    if content is not None:
        secret.write_text(content, encoding="utf-8")
    monkeypatch.setenv(SETTING, str(secret))
    with pytest.raises(RuntimeError, match=SETTING):
        client.appid()


def test_no_id_is_written_in_the_client_and_data_config_is_not_tracked():
    text = CLIENT.read_text(encoding="utf-8")
    assert not re.search(r"[0-9a-f]{32,}", text), "an id-shaped literal is in the client"
    assert "data/config" not in text and "estat_appid.txt" not in text
    rules = [
        line.strip() for line in (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    ]
    assert "data/*" in rules and "!data/config/" not in rules, "data/config/ must stay ignored"
