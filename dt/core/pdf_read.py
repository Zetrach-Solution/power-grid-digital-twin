"""Reading the utilities' PDF files: text and embedded images, through pypdf (BSD-3-Clause, already in requirements_lock.txt).

One module for the concern, so a script never imports a PDF library of its own. Not pymupdf: its AGPL-3.0 cannot be combined with the
repository's licence (decision 0057, issue Zetrach-Solution/power-grid-dt-history#2067). Three views of a file, each a plain Python value:

  page_cells(path)   per page, the text pieces in drawing order, one per text run, stripped and without empty ones. A table cell that the
                     file draws as its own run is its own piece, so a parser can walk a table cell by cell (the Kansai roster).
  text_rows(path)    every page's text as pypdf lays it out, one table row per line (the TEPCO forecast flow tables).
  page_images(path)  per page, the embedded raster images as Pillow images, in the order the page's resources list them. A JPEG stream
                     is opened from its own bytes, as the file stores it; any other image is decoded by pypdf. An image that cannot be
                     decoded is left out, and inline images are not included.
"""

from __future__ import annotations

import io
import pathlib
from collections.abc import Iterator

import pypdf
from PIL import Image

PathLike = str | pathlib.Path


def page_cells(path: PathLike) -> Iterator[list[str]]:
    """Per page, the stripped, non-empty text pieces in drawing order."""
    for page in pypdf.PdfReader(path).pages:
        cells: list[str] = []

        def visit(text, _cm, _tm, _font, _size, cells=cells):
            cells.extend(part.strip() for part in text.split("\n") if part.strip())

        page.extract_text(visitor_text=visit)
        yield cells


def text_rows(path: PathLike) -> list[str]:
    """The whole file's text, one laid-out line per element, pages in order."""
    rows: list[str] = []
    for page in pypdf.PdfReader(path).pages:
        rows.extend(page.extract_text().split("\n"))
    return rows


def _is_jpeg(obj) -> bool:
    f = obj.get("/Filter")
    return f == "/DCTDecode" or (isinstance(f, list) and list(f) == ["/DCTDecode"])


def page_images(path: PathLike) -> Iterator[list[Image.Image]]:
    """Per page, the embedded images that decode, as Pillow images."""
    for page in pypdf.PdfReader(path).pages:
        out: list[Image.Image] = []
        images = page.images
        for i in range(len(images)):
            try:
                f = images[i]  # pypdf decodes the image here, so a broken one raises here
                if f.name.startswith("~"):  # an inline image, not an image object of the page
                    continue
                obj = (
                    f.indirect_reference.get_object() if f.indirect_reference is not None else None
                )
                if obj is not None and _is_jpeg(obj):
                    out.append(Image.open(io.BytesIO(obj.get_data())))
                else:
                    out.append(f.image)
            except Exception:
                continue
        yield out
