"""The web image's Dockerfile (Zetrach-Solution/power-grid-dt-history#1649): what must hold for one image to serve every origin and to build without reaching anywhere but the pinned registries.
Static: nothing here runs docker. The build itself was run and its result is in the pull request that added the file."""
import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parents[2]
DOCKERFILE = (REPO / "conf" / "gateway" / "Dockerfile.web").read_text(encoding="utf-8")
PREPARE = (REPO / "conf" / "gateway" / "prepare_glyphs.sh").read_text(encoding="utf-8")
IGNORE = (REPO / "conf" / "gateway" / "Dockerfile.web.dockerignore").read_text(encoding="utf-8").splitlines()


def args():
    return dict(re.findall(r"^ARG (\w+)=(\S+)", DOCKERFILE, flags=re.M))


def test_every_base_image_is_pinned_by_digest():
    a = args()
    assert set(a) == {"PYTHON_IMAGE", "NODE_IMAGE", "CADDY_IMAGE"}
    for name, ref in a.items():
        assert re.fullmatch(r"mirror\.gcr\.io/library/[a-z]+@sha256:[0-9a-f]{64}", ref), (name, ref)


def test_the_build_names_no_origin_and_never_downloads_the_glyphs():
    env = DOCKERFILE.split("ENV ", 1)[1].split("RUN ", 1)[0]
    assert "PGDT_GLYPHS=offline" in env
    for name in ("VITE_API_URL", "VITE_OIDC_AUTHORITY", "VITE_BASEMAP_PMTILES_URL"):
        value = re.search(name + r"=(\S+)", env).group(1)
        assert value.startswith("/"), (name, value)          # a path, resolved against the page's origin when it runs
    assert "https://localhost" not in DOCKERFILE and not re.search(r"https?://\d", DOCKERFILE)     # no origin by name or by address


def test_the_python_layer_is_installed_with_hashes_and_stays_in_the_builder():
    assert "--require-hashes -r requirements_lock.txt" in DOCKERFILE
    final = DOCKERFILE.rsplit("FROM ${CADDY_IMAGE}", 1)[1]
    assert "COPY --from=build /src/web/dist /srv/web" in final and "/opt/venv" not in final


def test_the_glyphs_come_in_as_a_named_build_context_kept_out_of_the_main_one():
    assert "COPY --from=glyphs . web/public/glyphs/NotoSansJP-Regular/" in DOCKERFILE
    assert "web/public/glyphs" in IGNORE


def test_the_glyph_preparation_uses_the_same_node_image_and_the_manifest():
    assert "ARG NODE_IMAGE=" in PREPARE and "Dockerfile.web" in PREPARE
    assert "fetch-glyphs.mjs" in PREPARE and "glyphs.manifest.json" in PREPARE
