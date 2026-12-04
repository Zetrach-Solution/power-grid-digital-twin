"""Registration of the engine registry in MLflow (Zetrach-Solution/power-grid-dt-history#792): a temporary SQLite store, nothing else. The entries are made here; the committed one is read once."""
import pathlib
import sys

import pytest
import yaml

mlflow = pytest.importorskip("mlflow")
REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests" / "unit"))
from dt.engine import mlflow_registry, registry  # noqa: E402
from dt.engine.interface import BaseEngine  # noqa: E402

ENTRY = {"id": "national_estimate", "entry_point": "dt.engine.estimate.national_estimate:NationalEstimateEngine", "module": "dt.engine.estimate.v6_5",
         "engine_class": "R", "aliases": ["champion"], "description": "d"}


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MLFLOW_DISABLE_TELEMETRY", "true")        # mlflow's usage telemetry posts from a background thread; a unit test sends nothing outside
    return f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}", (tmp_path / "artifacts").as_posix(), tmp_path


def test_the_entry_hash_does_not_depend_on_the_line_endings(tmp_path):
    lf, crlf = tmp_path / "lf.yaml", tmp_path / "crlf.yaml"
    text = "id: national_estimate\naliases:\n- champion\n"
    lf.write_bytes(text.encode("utf-8"))
    crlf.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    assert crlf.read_bytes() != lf.read_bytes()
    assert mlflow_registry.entry_sha256({"path": lf}) == mlflow_registry.entry_sha256({"path": crlf})
    other = tmp_path / "other.yaml"
    other.write_bytes(b"id: other\n")
    assert mlflow_registry.entry_sha256({"path": other}) != mlflow_registry.entry_sha256({"path": lf})


def entries_in(tmp_path, *docs):
    folder = tmp_path / "engines"
    folder.mkdir(exist_ok=True)
    for d in docs:
        (folder / f"{d['id']}.yaml").write_text(yaml.safe_dump(d), encoding="utf-8")
    return registry.load(folder)


def client(uri):
    return mlflow.MlflowClient(tracking_uri=uri, registry_uri=uri)


def test_the_committed_entry_is_registered_with_its_alias_class_and_hash(store):
    uri, art, _ = store
    out = mlflow_registry.register(uri, artifact_root=art)
    assert out == {"national_estimate": (1, True)}
    c = client(uri)
    model = c.get_registered_model("engine.national_estimate")
    assert model.tags["engine_class"] == "R" and {k: int(v) for k, v in model.aliases.items()} == {"champion": 1}
    version = c.get_model_version("engine.national_estimate", "1")
    assert version.tags["entry_sha256"] == mlflow_registry.entry_sha256(registry.champion()) and version.tags["engine_class"] == "R"


def test_registering_again_adds_no_version_and_a_changed_entry_adds_one_and_moves_the_alias(store):
    uri, art, tmp = store
    entries = entries_in(tmp, ENTRY)
    assert mlflow_registry.register(uri, entries, art) == {"national_estimate": (1, True)}
    assert mlflow_registry.register(uri, entries, art) == {"national_estimate": (1, False)}
    changed = entries_in(tmp, ENTRY | {"description": "changed"})
    assert mlflow_registry.register(uri, changed, art) == {"national_estimate": (2, True)}
    assert {k: int(v) for k, v in client(uri).get_registered_model("engine.national_estimate").aliases.items()} == {"champion": 2}


class Rival(BaseEngine):
    engine_id = "rival"
    engine_class = "R"


RIVAL = ENTRY | {"id": "rival", "entry_point": "test_engine_mlflow:Rival", "aliases": ["challenger"]}


def test_a_challenger_gets_the_challenger_alias_and_swapping_the_roles_moves_both_aliases(store):
    uri, art, tmp = store
    mlflow_registry.register(uri, entries_in(tmp, ENTRY, RIVAL), art)
    c = client(uri)
    assert {k: int(v) for k, v in c.get_registered_model("engine.national_estimate").aliases.items()} == {"champion": 1}
    assert {k: int(v) for k, v in c.get_registered_model("engine.rival").aliases.items()} == {"challenger": 1}
    swapped = entries_in(tmp, ENTRY | {"aliases": ["challenger"]}, RIVAL | {"aliases": ["champion"]})
    mlflow_registry.register(uri, swapped, art)
    assert {k: int(v) for k, v in c.get_registered_model("engine.national_estimate").aliases.items()} == {"challenger": 2}, "the champion alias is taken off"
    assert {k: int(v) for k, v in c.get_registered_model("engine.rival").aliases.items()} == {"champion": 2}
