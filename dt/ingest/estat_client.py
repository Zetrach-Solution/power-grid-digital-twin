"""A thin client for e-Stat, the government statistics API (version 3.0): table search, table metadata and table data.

The application id (appId) is read from the file the host setting PGDT_ESTAT_APPID_FILE names (dt/paths.py: the
environment, else the host env file), a file outside the repository. It is never written in code or kept in the
repository, and never printed.

    from dt.ingest.estat_client import meta_info, stats_data, stats_list
    for t in stats_list("<search word>"):
        print(t["@id"], t["title"])
    rows = stats_data("<statsDataId>", cdCat02="<code>")   # a list of value dicts

Note (2026-07): e-Stat's electricity survey series ended in March 2016 with retail liberalisation; demand by voltage
and area is published outside e-Stat today.
"""

import functools
import pathlib

import requests

from dt import paths

BASE = "https://api.e-stat.go.jp/rest/3.0/app/json"
SETTING = "PGDT_ESTAT_APPID_FILE"  # the host setting that names the file holding the appId (conf/deploy/host.env.template)


@functools.lru_cache(maxsize=1)
def appid():
    """The e-Stat appId: the first line of the file the host setting PGDT_ESTAT_APPID_FILE names. There is no fallback.

    An unset setting raises paths.Unset, naming the setting and the host env file; a missing or empty file raises RuntimeError
    naming the setting. The value itself is never printed."""
    file = pathlib.Path(paths.setting(SETTING))
    try:
        text = file.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise RuntimeError(
            f"no e-Stat appId: the file that the host setting {SETTING} names does not exist ({file})"
        ) from None
    value = text.strip().splitlines()[0].strip() if text.strip() else ""
    if not value:
        raise RuntimeError(
            f"no e-Stat appId: the file that the host setting {SETTING} names is empty ({file})"
        )
    return value


def _get(endpoint, **params):
    params = {"appId": appid(), **params}
    return requests.get(f"{BASE}/{endpoint}", params=params, timeout=120).json()


def _norm(x):
    """e-Stat wraps a value as {"$": "..."}; return the bare value."""
    return x.get("$", x) if isinstance(x, dict) else x


def stats_list(search_word=None, stats_code=None, limit=200, **kw):
    p = {"limit": str(limit), "searchKind": "1", **kw}
    if search_word:
        p["searchWord"] = search_word
    if stats_code:
        p["statsCode"] = stats_code
    j = _get("getStatsList", **p)
    ts = j.get("GET_STATS_LIST", {}).get("DATALIST_INF", {}).get("TABLE_INF", [])
    if isinstance(ts, dict):
        ts = [ts]
    return [
        {
            "@id": t.get("@id"),
            "title": _norm(t.get("TITLE", "")),
            "stat_name": _norm(t.get("STAT_NAME", "")),
            "survey": t.get("SURVEY_DATE", ""),
        }
        for t in ts
    ]


def meta_info(stats_data_id):
    j = _get("getMetaInfo", statsDataId=stats_data_id)
    cls = (
        j.get("GET_META_INFO", {}).get("METADATA_INF", {}).get("CLASS_INF", {}).get("CLASS_OBJ", [])
    )
    if isinstance(cls, dict):
        cls = [cls]
    out = {}
    for c in cls:
        objs = c.get("CLASS", [])
        objs = [objs] if isinstance(objs, dict) else objs
        out[c.get("@id")] = {
            "name": c.get("@name"),
            "codes": [(o.get("@code"), o.get("@name")) for o in objs],
        }
    return out


def stats_data(stats_data_id, limit=100000, **filters):
    p = {"statsDataId": stats_data_id, "limit": str(limit), **filters}
    j = _get("getStatsData", **p)
    vals = (
        j.get("GET_STATS_DATA", {}).get("STATISTICAL_DATA", {}).get("DATA_INF", {}).get("VALUE", [])
    )
    return [vals] if isinstance(vals, dict) else vals
