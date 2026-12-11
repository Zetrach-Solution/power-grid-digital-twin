"""The scaler's image rebuild (--rebuild-image): main's lock against the sha256 baked in the runner image, and in the migration image when the
scaler serves esi-migrate."""
import hashlib
import importlib.util
import pathlib
import subprocess
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("pgdt_scaler_under_test", ROOT / "orchestration" / "runners" / "scaler.py")
scaler = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scaler)

LOCK = b"pkg==1 --hash=sha256:abc\n"
SHA = hashlib.sha256(LOCK).hexdigest()


def _run_factory(baked, calls):
    def run(argv, **kw):
        calls.append(argv)
        out = b""
        if "show" in argv:
            out = LOCK
        if "archive" in argv:
            pathlib.Path(argv[argv.index("-o") + 1]).write_bytes(b"tar")
        if "cat" in argv:
            return subprocess.CompletedProcess(argv, 0 if baked else 1, stdout=baked or "", stderr="")
        return subprocess.CompletedProcess(argv, 0, stdout=out if isinstance(out, bytes) and "show" in argv else "", stderr=b"")
    return run


def _cfg(**kw):
    return SimpleNamespace(**{"rebuild_image": True, "image": "pgdt-runner", "migrate_image": "pgdt-runner-migrate", "dry_run": False,
                              "labels": ["esi-db"], **kw})


def _go(baked, cfg=None, state=None, now=1000):
    calls = []
    run = _run_factory(baked, calls)
    docker = scaler.Docker("docker", run, environ={})
    scaler.ensure_image(cfg or _cfg(), docker, run, now, {} if state is None else state)
    return calls


def _builds(calls):
    return [c for c in calls if "buildx" in c]


def test_same_lock_builds_nothing():
    assert _builds(_go(SHA)) == []


def test_different_lock_tags_prev_and_builds_from_main():
    calls = _go("0" * 64)
    assert len(_builds(calls)) == 1
    assert any(c[-3:] == ["tag", "pgdt-runner:latest", "pgdt-runner:prev"][-3:] for c in calls)
    assert any("origin/main" in c for c in calls if "archive" in c)


def test_no_image_builds_without_prev_tag():
    calls = _go(None)
    assert len(_builds(calls)) == 1
    assert not any("tag" in c for c in calls)


def test_dry_run_and_flag_off_build_nothing():
    assert _builds(_go("0" * 64, _cfg(dry_run=True))) == []
    assert _go("0" * 64, _cfg(rebuild_image=False)) == []


def test_the_migration_image_is_rebuilt_after_the_runner_image_only_when_esi_migrate_is_served():
    builds = _builds(_go("0" * 64, _cfg(labels=["esi-migrate", "esi-db"])))
    assert [(b[b.index("--target") + 1], b[b.index("-t") + 1]) for b in builds] == [("runner", "pgdt-runner"), ("migrate", "pgdt-runner-migrate")]
    assert [b[b.index("--target") + 1] for b in _builds(_go("0" * 64))] == ["runner"]
    assert scaler.IMAGES == {scaler.IMAGE: "runner", scaler.MIGRATE_IMAGE: "migrate"}


def test_checked_at_most_every_interval():
    state = {}
    _go(SHA, state=state, now=1000)
    assert _go("0" * 64, state=state, now=1000 + scaler.IMAGE_CHECK_S - 1) == []
    assert _builds(_go("0" * 64, state=state, now=1000 + scaler.IMAGE_CHECK_S))


def test_a_failed_git_is_logged_not_raised(capsys):
    def run(argv, **kw):
        return subprocess.CompletedProcess(argv, 1, stdout=b"", stderr=b"no network")
    scaler.ensure_image(_cfg(), scaler.Docker("docker", run, environ={}), run, 1000, {})
    assert "image-failed" in capsys.readouterr().out
