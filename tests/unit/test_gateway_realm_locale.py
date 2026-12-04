"""conf/gateway/realm_locale.py: the sign-in languages of the live realm. Run against a fake container that holds a realm and records every command, and proves: it changes
only the three language settings, only when they differ, not on --check, twice changes nothing, the admin password is never an argument, and it signs out of kcadm at the end."""
import importlib.util
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
GW = ROOT / "conf" / "gateway"
sys.path.insert(0, str(GW))
_spec = importlib.util.spec_from_file_location("gateway_realm_locale", GW / "realm_locale.py")
realm_locale = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(realm_locale)
Failed = realm_locale.Failed


class FakeBox:
    """Stands for `docker compose exec -T keycloak`: a realm with settings, kcadm's get and update, and a record of every command."""

    def __init__(self, realm=None, ignore_update=False, fail_on=None):
        self.realm = dict(realm or {"realm": "pgdt", "bruteForceProtected": True})
        self.calls, self.ignore_update, self.fail_on = [], ignore_update, fail_on

    def run(self, argv, stdin=None):
        self.calls.append(list(argv))
        text = " ".join(argv)
        if self.fail_on and self.fail_on in text:
            raise Failed(f"`{text[:30]}` failed (exit 1): fake")
        if "update realms/pgdt" in text and not self.ignore_update:
            args = argv[argv.index("realms/pgdt") + 1:]
            for flag, setting in zip(args[::2], args[1::2], strict=False):
                assert flag == "-s"
                key, value = setting.split("=", 1)
                self.realm[key] = json.loads(value) if value[:1] in "[{" or value in ("true", "false") else value
        if "get realms/pgdt" in text:
            fields = argv[argv.index("--fields") + 1].split(",")
            return json.dumps({k: self.realm[k] for k in fields if k in self.realm}) + "\n"
        return ""

    def updates(self):
        return [c for c in self.calls if "update" in c and "realms/pgdt" in c]


def test_an_untouched_realm_gets_exactly_the_three_language_settings_and_nothing_else():
    box = FakeBox()
    before, now = realm_locale.apply(box)
    assert set(before) == {"internationalizationEnabled", "supportedLocales", "defaultLocale"}
    assert now == realm_locale.WANT
    assert len(box.updates()) == 1
    update = box.updates()[0]
    assert update[-6:] == ["-s", "internationalizationEnabled=true", "-s", 'supportedLocales=["ja","en"]', "-s", "defaultLocale=ja"]
    assert box.realm["bruteForceProtected"] is True and box.realm["realm"] == "pgdt"       # nothing else of the realm was touched


def test_running_it_twice_changes_nothing_the_second_time_and_the_order_of_the_list_does_not_matter():
    box = FakeBox()
    realm_locale.apply(box)
    n = len(box.updates())
    before, _ = realm_locale.apply(box)
    assert before == {} and len(box.updates()) == n
    flipped = FakeBox({"internationalizationEnabled": True, "supportedLocales": ["en", "ja"], "defaultLocale": "ja"})
    assert realm_locale.apply(flipped)[0] == {} and flipped.updates() == []


def test_only_the_settings_that_differ_are_sent():
    box = FakeBox({"internationalizationEnabled": True, "supportedLocales": ["ja", "en"], "defaultLocale": "en"})
    before, now = realm_locale.apply(box)
    assert before == {"defaultLocale": "en"} and now["defaultLocale"] == "ja"
    assert box.updates()[0][-2:] == ["-s", "defaultLocale=ja"] and "supportedLocales" not in " ".join(box.updates()[0])


def test_check_reads_and_reports_and_changes_nothing():
    box = FakeBox()
    before, _ = realm_locale.apply(box, check_only=True)
    assert before and box.updates() == [] and "internationalizationEnabled" not in box.realm
    assert realm_locale.main(["--check"], box=FakeBox()) == 1                         # a realm that is not as wanted: exit 1, so a script can tell
    done = FakeBox()
    realm_locale.apply(done)
    assert realm_locale.main(["--check"], box=done) == 0


def test_a_change_that_does_not_take_is_reported_as_a_failure_not_as_done(capsys):
    box = FakeBox(ignore_update=True)
    with pytest.raises(Failed, match="still differs"):
        realm_locale.apply(box)
    assert realm_locale.main([], box=FakeBox(ignore_update=True)) == 2
    assert "FAILED" in capsys.readouterr().err


def test_it_signs_in_from_the_containers_own_environment_never_with_a_password_argument_and_signs_out_even_on_failure():
    box = FakeBox(fail_on="update realms/pgdt")
    with pytest.raises(Failed):
        realm_locale.apply(box)
    flat = [" ".join(c) for c in box.calls]
    login = [c for c in flat if "config credentials" in c]
    assert len(login) == 1 and "$KC_BOOTSTRAP_ADMIN_PASSWORD" in login[0] and "--password" not in login[0] and "-p " not in login[0]
    assert flat[-1] == "bash -c rm -rf ~/.keycloak"                                    # signed out of kcadm after a failed update too


def test_the_message_after_a_change_names_the_previous_values_and_the_reversal(capsys):
    box = FakeBox({"defaultLocale": "en"})
    assert realm_locale.main([], box=box) == 0
    out = capsys.readouterr().out
    assert "Previous values" in out and '"defaultLocale": "en"' in out and "Reversal:" in out and "kcadm.sh update realms/pgdt" in out
    realm_locale.main([], box=box)
    assert "already as wanted" in capsys.readouterr().out


def test_the_realm_file_carries_the_same_settings_for_a_new_stack():
    realm = json.loads((GW / "realm-pgdt.json").read_text(encoding="utf-8").replace("${GATEWAY_ORIGIN}", "https://host.example"))
    assert {k: realm[k] for k in realm_locale.WANT} == realm_locale.WANT
