#!/usr/bin/env python3
"""Tiled OCR of the actual-results system diagrams (15 raster PDFs) into a table of label positions.

Method: the embedded PNG strips are stacked vertically at their native resolution -> 1024 px tiles (128 px overlap) ->
  RapidOCR (PP-OCRv6) -> (pdf, page, text, score, cx, cy). A label detected twice in an overlap band is absorbed later
  by name normalisation.
Use: resolving the 714 far ends of the A matrix (trunk lines and place names). A station pair is inferred from a
  line-name label lying next to station-name labels.
Note: the publisher forbids reproduction of the diagrams: they serve internal name matching only and are never
  redistributed.
Output: out/keitozu_labels.csv
"""

import glob
import os
import sys

import numpy as np
import pandas as pd

from dt.core import pdf_read
from dt.core.repo import repo_root as _repo_root

sys.stdout.reconfigure(encoding="utf-8")
import logging

from PIL import Image
from rapidocr import RapidOCR

logging.getLogger("RapidOCR").setLevel(logging.ERROR)

ROOT = str(_repo_root())
T, OV = 1024, 128
ocr = RapidOCR()
rows = []
pdfs = sorted(glob.glob(f"{ROOT}/data/flow_fy2024/keitozu/*.pdf"))
for fp in pdfs:
    stem = os.path.splitext(os.path.basename(fp))[0]
    for pi, images in enumerate(pdf_read.page_images(fp)):
        strips = []
        for im in images:
            try:
                strips.append(im.convert("RGB"))
            except Exception:
                pass
        if not strips:
            continue
        W = max(s.width for s in strips)
        H = sum(s.height for s in strips)
        if W < 1000:
            continue  # a cover page or similar
        page = Image.new("RGB", (W, H), "white")
        y = 0
        for s in strips:
            page.paste(s, (0, y))
            y += s.height
        n0 = len(rows)
        for ty in range(0, page.height, T - OV):
            for tx in range(0, page.width, T - OV):
                tile = page.crop((tx, ty, min(tx + T, page.width), min(ty + T, page.height)))
                a = np.asarray(tile.convert("L"))
                if a.min() > 240:
                    continue
                try:
                    r = ocr(np.asarray(tile))
                except Exception:
                    continue
                if not (hasattr(r, "txts") and r.txts):
                    continue
                for t_, s_, b_ in zip(r.txts, r.scores, r.boxes, strict=False):
                    if s_ < 0.5 or not t_ or len(t_) < 2:
                        continue
                    cx = tx + float(np.mean([q[0] for q in b_]))
                    cy = ty + float(np.mean([q[1] for q in b_]))
                    rows.append(
                        dict(
                            pdf=stem,
                            page=pi,
                            text=t_,
                            score=round(float(s_), 3),
                            cx=round(cx, 1),
                            cy=round(cy, 1),
                        )
                    )
        print(f"{stem} p{pi}: +{len(rows) - n0} (total {len(rows)})", flush=True)
out = pd.DataFrame(rows)
out.to_csv(f"{ROOT}/artifacts/out/keitozu_labels.csv", index=False, encoding="utf-8-sig")
print(f"[output] keitozu_labels.csv {len(out)} rows / {out.pdf.nunique()} documents")
