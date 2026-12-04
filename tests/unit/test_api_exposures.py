"""The API's read-only routes and the web pages as dbt exposures (dbt/api_exposures.py, written into dbt/models/exposures.yml and
dbt/models/page_exposures.yml by dbt/catalogue_facts.py).

Reads files and builds the application with a store that is never called: no dbt, no database. What keeps the exposures true: the file is exactly
what the routes produce; read back as YAML, each exposure depends on the sources of the tables its route declares and on nothing else; a route
whose tables are all declared has an exposure, every other route that declares reads is named as left out; and a changed declaration changes the
file, so a route and its exposure cannot drift apart unnoticed. A page's exposure lists the routes its code calls and depends on the sources those
routes read; a page that starts calling another route changes the file, and what the reading cannot follow stops it.
"""

import pathlib
import re
import shutil
import sys

import pytest
import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "dbt"))
import api_exposures as ax  # noqa: E402
import catalogue_facts as cf  # noqa: E402
import firewall_check as fc  # noqa: E402

SOURCE_CALL = re.compile(r"source\('([a-z_]+)', '([a-z_]+)'\)")
LEFT_OUT = re.compile(r"^# left out: GET (\S+) reads (.+), which dbt does not declare$")


@pytest.fixture(scope="module")
def served():
    return ax.routes()


def _file():
    return ax.EXPOSURES.read_text(encoding="utf-8")


def _relation_of_source():
    """(source name, table name) -> schema.table, read from the source files directly."""
    out = {}
    for _, doc in fc.source_documents():
        for s in doc.get("sources") or []:
            for t in s.get("tables") or []:
                out[(s["name"], t["name"])] = (
                    f"{s.get('schema') or s['name']}.{t.get('identifier') or t['name']}"
                )
    return out


def test_the_files_are_exactly_what_the_routes_and_the_pages_produce():
    made = cf.exposures_texts()
    assert [path for path, _, _ in made] == [ax.EXPOSURES, ax.PAGE_EXPOSURES]
    for path, text, new in made:
        assert new == text, f"run dbt/catalogue_facts.py --write ({path.name})"


def test_each_exposure_depends_on_the_sources_of_the_tables_its_route_declares(served):
    relation = _relation_of_source()
    exposures = {e["meta"]["route"]: e for e in yaml.safe_load(_file())["exposures"]}
    reads = {path: set(r) for path, _, r, *_ in served}
    more = {path: (internal, files) for path, _, _, internal, files in served}
    assert exposures and set(exposures) <= set(reads)
    for path, e in exposures.items():
        assert (
            e["type"] == "application"
            and e["name"] == ax.name_of(path)
            and e["owner"]["name"] == "platform"
        )
        assert (
            {relation[SOURCE_CALL.fullmatch(d).groups()] for d in e.get("depends_on", [])}
            == reads[path]
            == set(e["meta"]["reads"])
        ), path
        # what only the internal view reads, and the files, are named in meta and are no source
        assert (e["meta"].get("reads_internal", []), e["meta"].get("reads_files", [])) == more[path], path
    assert any(i for i, _ in more.values()) and any(f for _, f in more.values())


def test_every_route_that_declares_reads_has_an_exposure_or_is_left_out_naming_an_undeclared_table(
    served,
):
    tables = set(ax.declared())
    exposed = {e["meta"]["route"] for e in yaml.safe_load(_file())["exposures"]}
    left = {
        m[1]: m[2].split(", ") for m in (LEFT_OUT.match(line) for line in _file().split("\n")) if m
    }
    for path, _, reads, *_ in served:
        missing = [t for t in reads if t not in tables]
        assert (path in exposed) != bool(missing), path
        assert left.get(ax.contract_path(path), []) == missing, path
    assert len(exposed) + len(left) == len(served)


def test_a_changed_declaration_changes_the_file(served):
    tables = ax.declared()
    path, module, reads = next(r for r in served if r[2] and all(t in tables for t in r[2]))[:3]
    as_is = ax.render(served, tables)
    fewer = [(p, m, r[:-1] if p == path else r, *x) for p, m, r, *x in served]
    assert ax.render(fewer, tables) != as_is  # a table dropped from the route
    inner = next(e for e in served if e[3])
    hidden = [(*e[:3], [], e[4]) if e is inner else e for e in served]
    assert ax.render(hidden, tables) != as_is  # an internal read dropped from a route
    more = [(p, m, r + ["pub.planted"] if p == path else r, *x) for p, m, r, *x in served]
    assert (
        f"# left out: GET {ax.contract_path(path)} reads pub.planted, which dbt does not declare"
        in ax.render(more, tables)
    )
    gone = {k: v for k, v in tables.items() if k != reads[0]}
    assert ax.name_of(path) not in "\n".join(
        ax.render(served, gone)
    )  # a source no longer declared takes the exposure with it


def test_no_route_left_with_an_exposure_gives_an_empty_list_and_two_routes_may_not_share_a_name():
    assert ax.render([("/v1/x", "dt/api/routes/meta.py", ["pub.planted"])], {}) == [
        "exposures: []",
        "# left out: GET /v1/x reads pub.planted, which dbt does not declare",
    ]
    twins = [
        ("/v1/a-b", "dt/api/routes/meta.py", ["pub.station"]),
        ("/v1/a_b", "dt/api/routes/meta.py", ["pub.station"]),
    ]
    with pytest.raises(SystemExit):
        ax.render(twins, {"pub.station": [("pgdt_pub", "station_register")]})


def test_each_file_has_its_one_marked_block_and_no_other_file_declares_exposures():
    for path, block in ((ax.EXPOSURES, ax.BLOCK), (ax.PAGE_EXPOSURES, ax.PAGE_BLOCK)):
        text = path.read_text(encoding="utf-8")
        assert [m["table"] for m in (cf.BEGIN.match(line) for line in text.split("\n")) if m] == [
            block
        ]
    others = [
        p.name
        for p in (REPO / "dbt" / "models").rglob("*.yml")
        if p not in (ax.EXPOSURES, ax.PAGE_EXPOSURES)
        and "exposures:" in p.read_text(encoding="utf-8")
    ]
    assert others == []


PAGE_LEFT_OUT = re.compile(
    r"^# left out: (web/src/pages/\w+\.tsx): (?:calls no route|no exposure for GET (.+))$"
)


@pytest.fixture(scope="module")
def pages():
    return ax.page_routes()


def test_each_page_exposure_lists_the_routes_its_code_calls_and_the_sources_they_read(
    served, pages
):
    from governance import policy

    relation, declared = _relation_of_source(), ax.declared()
    text = ax.PAGE_EXPOSURES.read_text(encoding="utf-8")
    exposures = {e["meta"]["page"]: e for e in yaml.safe_load(text)["exposures"]}
    left = {
        m[1]: m[2].split(", GET ") if m[2] else []
        for m in map(PAGE_LEFT_OUT.match, text.split("\n"))
        if m
    }
    reads = {ax.contract_path(p): r for p, _, r, *_ in served}
    more = {ax.contract_path(p): x for p, _, _, *x in served}
    exposed = {r for r, t in reads.items() if all(x in declared for x in t)}
    assert len(pages) >= 10 and len(exposures) + len(left) == len(pages)
    for module, called in pages:
        missing = [r for r in called if r not in exposed]
        assert (module in exposures) == bool(called and not missing), module
        if module not in exposures:
            assert left[module] == missing, module
            continue
        e = exposures[module]
        assert (e["type"], e["name"], e["owner"]["name"]) == (
            "dashboard",
            ax.page_name(module),
            policy.resolve(module)["owner"],
        )
        assert e["meta"]["routes"] == called
        tables = {t for r in called for t in reads[r]}
        assert (
            {relation[SOURCE_CALL.fullmatch(d).groups()] for d in e.get("depends_on", [])}
            == tables
            == set(e["meta"]["reads"])
        ), module
        assert set(e["meta"].get("reads_internal", [])) == {t for r in called for t in more[r][0]}, module
        assert set(e["meta"].get("reads_files", [])) == {f for r in called for f in more[r][1]}, module


@pytest.fixture
def web(tmp_path):
    """A copy of web/src to plant a change in."""
    return pathlib.Path(shutil.copytree(REPO / "web" / "src", tmp_path / "src"))


def _plant(path, line):
    path.write_text(path.read_text(encoding="utf-8") + "\n" + line + "\n", encoding="utf-8")


def test_a_page_that_starts_calling_another_route_changes_the_file(served, pages, web):
    tables = ax.declared()
    as_is = ax.render_pages(pages, served, tables)
    page = "web/src/pages/DatasetsPage.tsx"
    assert dict(pages)[page] == dict(ax.page_routes(web))[page]
    # a call in a module the page imports is the page's call
    _plant(
        web / "pages" / "DataTabs.tsx",
        'import { useKeyNumbers } from "@/data/hooks";\nexport const planted = () => useKeyNumbers();',
    )
    more = ax.page_routes(web)
    assert "/v1/key-numbers" in dict(more)[page] and "/v1/key-numbers" not in dict(pages)[page]
    assert ax.render_pages(more, served, tables) != as_is
    # a route with no exposure (here a table it reads no longer declared) takes the page's exposure away and names the route
    _plant(
        web / "pages" / "DatasetsPage.tsx",
        'import { useBundle } from "@/data/hooks";\nexport const planted2 = () => useBundle();',
    )
    gone = {k: v for k, v in tables.items() if k != "pub.finding"}
    assert f"# left out: {page}: no exposure for GET /v1/bundle" in ax.render_pages(
        ax.page_routes(web), served, gone
    )


@pytest.mark.parametrize(
    "where, line",
    [
        ("pages/DatasetsPage.tsx", "export const planted = gridData;"),
        ("pages/DatasetsPage.tsx", 'import { useBundle as planted } from "@/data/hooks";'),
        ("pages/DatasetsPage.tsx", 'import { planted } from "@/lib/planted";'),
        ("pages/DatasetsPage.tsx", "export const planted = () => gridData.getPlanted();"),
        ("data/api.ts", 'export const planted = (client: never) => client.GET("/v1/planted", {});'),
    ],
)
def test_what_the_reading_cannot_follow_stops_it(web, where, line):
    _plant(web / where, line)
    with pytest.raises(SystemExit):
        ax.page_routes(web)


def test_a_page_with_no_route_is_named_and_no_page_exposed_gives_an_empty_list():
    assert ax.render_pages([("web/src/pages/X.tsx", [])], [], {}) == [
        "exposures: []",
        "# left out: web/src/pages/X.tsx: calls no route",
    ]
