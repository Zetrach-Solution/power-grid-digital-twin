"""dt/grid/jis_mesh.py: the JIS regional mesh code arithmetic (decision 0019 §5.2, phase
1). Pure functions, no database, no geometry engine -- the whole point of using this
mesh as the platform's base grid is that placing a point in its cell, and finding a
cell's own bounds, are both closed-form.
"""
import importlib.util
import pathlib

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("jis_mesh", REPO / "dt" / "grid" / "jis_mesh.py")
jm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jm)

# A spread of real Japanese coordinates: Hokkaido, Tokyo, Osaka, Kyushu, Okinawa,
# Wakkanai (near the northern tip) and Yonaguni (the westernmost inhabited island) --
# the actual span the platform's ten utility areas need to cover.
POINTS = [
    (43.0621, 141.3544),   # Sapporo
    (35.6895, 139.6917),   # Tokyo
    (34.6937, 135.5023),   # Osaka
    (33.5904, 130.4017),   # Fukuoka
    (26.2124, 127.6809),   # Naha
    (45.4165, 141.6673),   # Wakkanai
    (24.4001, 123.8001),   # near Yonaguni, nudged off an exact mesh boundary
]


def test_tokyos_level_1_mesh_is_the_standard_reference_code():
    """5339 is cited constantly in Japanese municipal statistics as the textbook
    level-1 (primary, ~80 km) mesh for central Tokyo -- independent of anything this
    module computes, so it is a real external check, not a round-trip of itself."""
    assert jm.mesh_code(35.6895, 139.6917, 1) == "5339"


@pytest.mark.parametrize("lat,lon", POINTS)
@pytest.mark.parametrize("level", [1, 2, 3, 4])
def test_mesh_bounds_contains_the_point_that_produced_the_code(lat, lon, level):
    code = jm.mesh_code(lat, lon, level)
    lat_min, lat_max, lon_min, lon_max = jm.mesh_bounds(code)
    assert lat_min <= lat < lat_max
    assert lon_min <= lon < lon_max


@pytest.mark.parametrize("level,digits", [(1, 4), (2, 6), (3, 8), (4, 9)])
def test_mesh_code_length_matches_its_level(level, digits):
    assert len(jm.mesh_code(35.6895, 139.6917, level)) == digits


def test_mesh_level_reads_the_length():
    assert jm.mesh_level("5339") == 1
    assert jm.mesh_level("533946") == 2
    assert jm.mesh_level("53394611") == 3
    assert jm.mesh_level("533946111") == 4


def test_mesh_level_refuses_an_invalid_length():
    with pytest.raises(ValueError, match="not a valid"):
        jm.mesh_level("123")


def test_mesh_code_refuses_an_invalid_level():
    with pytest.raises(ValueError, match="level must be 1-4"):
        jm.mesh_code(35.0, 139.0, level=5)


def test_mesh_code_refuses_arguments_swapped():
    """A caller passing (lon, lat) in the wrong order produces a `lat` nowhere near
    Japan -- refuse loudly rather than emit a code that silently means nothing."""
    with pytest.raises(ValueError, match="lat=139.0 is outside"):
        jm.mesh_code(139.0, 35.0)   # swapped


def test_mesh_code_refuses_a_longitude_outside_the_mesh_domain():
    with pytest.raises(ValueError, match="lon=35.0 is outside"):
        jm.mesh_code(35.0, 35.0)   # a plausible lat, but lon west of the mesh's domain


def test_mesh_code_refuses_a_negative_latitude(monkeypatch):
    """The reviewer's own catch: a negative (or otherwise out-of-domain) latitude
    produced a negative level-1 row, and Python's `f"{-8:02d}"` formats it as `"-8"`
    rather than raising -- the resulting code was still 4 characters long, so
    mesh_level() accepted it as a plausible level-1 code, and only a stray `-`
    inside it gave away that it named nothing. The domain guard now checks the
    computed row/column against their two-digit width directly, not just longitude."""
    with pytest.raises(ValueError, match="lat=-5.*outside"):
        jm.mesh_code(-5.0, 139.0)


def test_mesh_code_refuses_a_latitude_too_far_north_for_two_digits():
    with pytest.raises(ValueError, match="outside"):
        jm.mesh_code(70.0, 139.0)   # p1 = floor(70*60/40) = 105, does not fit 0-99


def test_the_four_level_4_children_of_one_level_3_cell_tile_it_exactly():
    """No gap, no overlap -- the property the whole crosswalk design (IWA-154) leans
    on: every level-4 cell belongs to exactly one level-3 parent, and every point in
    the parent belongs to exactly one of the four children."""
    parent = "53393611"
    lat3_min, lat3_max, lon3_min, lon3_max = jm.mesh_bounds(parent)
    lat_mid = (lat3_min + lat3_max) / 2
    lon_mid = (lon3_min + lon3_max) / 2
    expected = {
        1: (lat3_min, lat_mid, lon3_min, lon_mid),
        2: (lat3_min, lat_mid, lon_mid, lon3_max),
        3: (lat_mid, lat3_max, lon3_min, lon_mid),
        4: (lat_mid, lat3_max, lon_mid, lon3_max),
    }
    for digit, want in expected.items():
        got = jm.mesh_bounds(parent + str(digit))
        for g, w in zip(got, want, strict=False):
            assert g == pytest.approx(w, abs=1e-9)


def test_mesh_bounds_refuses_an_invalid_final_digit():
    with pytest.raises(ValueError, match="final digit must be 1-4"):
        jm.mesh_bounds("533946115")


def test_mesh_parent_truncates_to_the_requested_level():
    code4 = jm.mesh_code(35.6895, 139.6917, 4)
    assert jm.mesh_parent(code4, 3) == code4[:8]
    assert jm.mesh_parent(code4, 2) == code4[:6]
    assert jm.mesh_parent(code4, 1) == code4[:4]
    assert jm.mesh_parent(code4, 4) == code4


def test_mesh_parent_refuses_a_level_finer_than_the_codes_own():
    code3 = jm.mesh_code(35.6895, 139.6917, 3)
    with pytest.raises(ValueError, match="finer than"):
        jm.mesh_parent(code3, 4)


def test_self_test_passes():
    ok, lines = jm.self_test()
    assert ok, "\n".join(lines)
