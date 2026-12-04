# Copy: the development preview's banner (port 8767)

Product manager, 2026-10-20, for Platform (`dt/publish/staging_banner.py`). The project lead approved a development
preview on port 8767 on 2026-10-20. It follows the latest merged `main` and is rebuilt after each merge
(`PGDT_state/platform/staging_8767_design.md`). Every HTML page it serves carries this banner at the top, in English and
Japanese, in addition to the page's own internal-preview banner. "Development preview" is in `docs/GLOSSARY.md`.
Platform places the text as given, and any change to the wording comes back here first.

**Rules the text follows.**
- The banner says three things, in this order: what the page is (a development preview), what it is not (a release),
  and which build it is (the `main` commit and the build time). A reader who has the release on port 8765 open beside
  it can tell the two apart at a glance.
- `{sha}` is the `main` commit the pages were built from, as its first seven characters. `{built}` is the time the
  pages were built, as `YYYY-MM-DD HH:MM JST`. Both are filled by the rebuild and never typed. A page whose build
  cannot fill any one of `{sha}`, `{built}` and `{data}` (below) is not served, so the check before the pages are
  swapped in covers all three, not the sha alone.
- The banner says "main at {sha}", not "the latest main". A rebuild waits for a gap in the database lock, so `main`
  can move on before the page is rebuilt; the page names its own commit, which stays true.
- The banner speaks of the pages, and its data line says how old the data behind them is. The data files are not
  rebuilt on 8767: they are read from the host's own output folder, so they can be older or newer than the pages'
  commit. `{data}` is the later of the times the manifests of the preview's two data folders were last written, as
  `YYYY-MM-DD HH:MM JST`, filled by the rebuild and never typed. A data file written after its folder's manifest does
  not move it. The line names no folder or path; a reader needs the age, not the location.
- The banner names no release tag. A development preview may hold work that no release has yet.
- It does not repeat "not for publication": the page's own internal-preview banner says that, directly below it.

| Key | EN |
|---|---|
| Development preview banner | Development preview, not a release: built {built} from main at {sha}. It can change or break without notice. |
| Development preview banner, data line | Its data files were last written {data} and are not rebuilt with these pages. |

JA UI copy (the same item, composed in Japanese with the glossary's terms):

```text
| Development preview banner | 開発プレビュー(リリースではありません):main({sha})から{built}に作成。予告なく変わったり、表示が崩れたりすることがあります。 |
| Development preview banner, data line | データファイルの最終更新は{data}で、これらのページとあわせて作り直してはいません。 |
```
