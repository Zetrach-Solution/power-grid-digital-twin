// The one rule for a page's first language, shared by the shell, the register, the lead view, the card and the grid page (each builder inlines this file).
// An explicit `?lang=ja` or `?lang=en` in the address wins (and is not stored). Otherwise the reader's stored choice if there is one ("ja" or "en", one key for every page, because the pages share an origin); otherwise Japanese. The grid page's older key
// "gridlang" is read as a fallback. A storage that throws or holds anything else gives Japanese. The choice is stored when the reader switches.
const LANG_KEY="pgdtlang";
function initialLang(){
  try{const q=/[?&]lang=(ja|en)(?![a-z])/.exec(location.search);if(q)return q[1];}catch(e){}
  try{for(const k of [LANG_KEY,"gridlang"]){const s=localStorage.getItem(k);if(s==="ja"||s==="en")return s;}}catch(e){}
  return "ja";
}
function rememberLang(l){try{localStorage.setItem(LANG_KEY,l);}catch(e){}}
