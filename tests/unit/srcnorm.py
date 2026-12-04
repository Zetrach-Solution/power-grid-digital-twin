"""Compare source text without caring how it is laid out.

Tests that pin an order of calls in a script (the lock before the first write, the batch tracked before the reload) look for a snippet in the file's text.
A formatter moves line breaks, indentation, quote style and trailing commas, so a pin written against one layout breaks on another. `norm` removes the
layout from both sides of the comparison; the order and the content are still checked.
"""

import re


def norm(text):
    """The text with all whitespace removed, single quotes made double, and a trailing comma before a closing bracket dropped."""
    t = re.sub(r"\s+", "", text).replace("'", '"')
    return re.sub(r",([)\]}])", r"\1", t)
