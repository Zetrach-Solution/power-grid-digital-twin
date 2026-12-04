"""A copy file in the one shape (docs/product/copy, issue 782) for tests: an English `| Key | EN |` table, then a JA UI copy fence of `| Key | JA |` rows."""

NL = chr(10)


def copy_text(en, ja, heading="## English"):
    """en and ja are {key: text} dicts (or lists of pairs); the file text has the English table and then the Japanese fence."""
    en_rows = en.items() if hasattr(en, "items") else en
    ja_rows = ja.items() if hasattr(ja, "items") else ja
    return NL.join([heading, "", "| Key | EN |", "|---|---|"] + [f"| {k} | {v} |" for k, v in en_rows] + ["", "JA UI copy:", "", "```text"] + [f"| {k} | {v} |" for k, v in ja_rows] + ["```", ""])
