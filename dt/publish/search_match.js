// BEGIN searchMatch
// One search box behaves the same on every page: a query matches a substation's name, its register code (the key, AREA/id) or its municipality's
// name. `q` is trimmed and lower-cased by the caller; an empty query matches everything. Used by the register and by the lead view.
function searchField(q,s){return String(s||"").toLowerCase().includes(q);}
function searchMatch(q,name,key,muni){
  if(!q)return true;
  return searchField(q,name)||searchField(q,key)||searchField(q,muni);
}
// True when the query is in the municipality's name (a substation is listed under that municipality's heading whatever else matches).
function searchMunicipality(q,muni){return !!q&&searchField(q,muni);}
// END searchMatch
