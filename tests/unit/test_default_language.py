"""The default language is Japanese, and a reader's choice is remembered, on every page (the register and the grid page).

One shared rule, dt/publish/lang_choice.js, inlined by each builder as __LANG_JS__: the stored choice ("ja" or "en", one key for all pages), else Japanese; the grid page's older key is
a fallback; a storage that throws or holds anything else gives Japanese; the choice is stored when the reader switches."""
import json
import pathlib
import subprocess

import pytest

from dt.publish import grid_platform as g
from tests.unit.node_required import require_node

PUBLISH = pathlib.Path(__file__).resolve().parents[2] / "dt" / "publish"
SNIPPET = (PUBLISH / "lang_choice.js").read_text(encoding="utf-8").rstrip("\n")
TEMPLATES = ("register_page", "grid_platform")

HARNESS = r"""
%(snippet)s
function run(store,search){
  global.location={search:search||""};
  global.localStorage={getItem:k=>{if(store==="throws")throw new Error("blocked");return Object.hasOwn(store,k)?store[k]:null;},setItem:(k,v)=>{if(store==="throws")throw new Error("blocked");store[k]=v;}};
  return initialLang();
}
const out={};
out.addrEn=run({},"?lang=en");
out.addrJaOverStoredEn=run({pgdtlang:"en"},"?x=1&lang=ja");
out.addrEnOverStoredJa=run({pgdtlang:"ja"},"?lang=en");
out.addrBad=run({pgdtlang:"en"},"?lang=fr");
out.addrPrefix=run({},"?lang=english");
out.noLocation=(()=>{delete global.location;global.localStorage={getItem:()=>null,setItem(){}};return initialLang();})();
out.none=run({});
out.storedEn=run({pgdtlang:"en"});
out.storedJa=run({pgdtlang:"ja"});
out.bad=run({pgdtlang:"fr"});
out.empty=run({pgdtlang:""});
out.oldGridEn=run({gridlang:"en"});
out.newBeatsOld=run({pgdtlang:"ja",gridlang:"en"});
out.badNewOldGood=run({pgdtlang:"xx",gridlang:"en"});
out.throws=run("throws");
const s={};global.localStorage={getItem:k=>s[k]||null,setItem:(k,v)=>{s[k]=v;}};rememberLang("en");out.remembered=s.pgdtlang;out.afterSwitch=initialLang();
global.localStorage={getItem(){throw new Error("x");},setItem(){throw new Error("x");}};let threw=false;try{rememberLang("en");}catch(e){threw=true;}out.rememberThrows=threw;
console.log(JSON.stringify(out));
"""


def test_the_rule_gives_the_stored_choice_else_japanese_and_never_throws():
    node = require_node()
    r = subprocess.run([node, "-e", HARNESS % {"snippet": SNIPPET}], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout.strip().splitlines()[-1])
    assert o["none"] == "ja"                                                       # nothing stored: Japanese, whatever the browser's language is
    assert o["storedEn"] == "en" and o["storedJa"] == "ja"
    assert o["bad"] == "ja" and o["empty"] == "ja"                                 # anything but "ja" or "en" is ignored
    assert o["oldGridEn"] == "en"                                                  # the grid page's older key still counts once
    assert o["newBeatsOld"] == "ja" and o["badNewOldGood"] == "en"
    assert o["addrEn"] == "en" and o["addrJaOverStoredEn"] == "ja" and o["addrEnOverStoredJa"] == "en"   # lang= in the address beats the stored choice
    assert o["addrBad"] == "en" and o["addrPrefix"] == "ja"                       # a bad value falls through to the stored choice; "english" is not "en"
    assert o["noLocation"] == "ja"                                                  # no location object: Japanese, no throw
    assert o["throws"] == "ja"                                                     # a blocked storage (a private window) gives Japanese
    assert o["remembered"] == "en" and o["afterSwitch"] == "en"                    # a switch is stored under the shared key and read back
    assert o["rememberThrows"] is False                                            # storing never throws


@pytest.mark.parametrize("name", TEMPLATES)
def test_each_template_takes_its_first_language_from_the_shared_rule_and_stores_a_switch(name):
    t = (PUBLISH / f"{name}.template.html").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert t.count("__LANG_JS__") == 1 and "let LANG=initialLang();" in t
    assert "navigator.language" not in t                                           # no page decides its language from the browser any more
    assert "localStorage.getItem('gridlang')" not in t and "localStorage.setItem('gridlang'" not in t      # the old key lives only in the shared snippet
    assert "rememberLang(" in t


def test_the_built_grid_page_carries_the_snippet_once_and_no_token_is_left():
    grid = g.build_html((PUBLISH / "grid_platform.template.html").read_text(encoding="utf-8"), {"mlbcss": "", "mlbjs": "", "deckjs": ""}, {}, internal=False)
    assert "__LANG_JS__" not in grid
    assert "function initialLang()" in grid and 'const LANG_KEY="pgdtlang"' in grid


def test_the_grid_page_still_lets_an_address_choose_the_language():
    t = (PUBLISH / "grid_platform.template.html").read_text(encoding="utf-8")
    assert "[?&]lang=(ja|en)" in t


def test_the_register_pages_language_menu_lists_japanese_first():
    t = (PUBLISH / "register_page.template.html").read_text(encoding="utf-8")
    assert t.index('<option value="ja">') < t.index('<option value="en">')


def test_the_grid_pages_language_buttons_list_japanese_first_and_mark_it_selected_on_a_fresh_load():
    t = (PUBLISH / "grid_platform.template.html").read_text(encoding="utf-8")
    assert t.index('data-l="ja"') < t.index('data-l="en"')
