"""Pulls text out of a PDF while keeping page numbers, font sizes and table cells."""
import io
from dataclasses import dataclass

import pdfplumber


class SpecError(Exception):
    """A problem the user can act on. The message is shown as it is."""


@dataclass
class Line:
    page: int
    size: float
    cells: list  # (x, text)

    @property
    def text(self):
        return "  |  ".join(t for _, t in self.cells)


def read(data: bytes, max_pages=200) -> list[Line]:
    lines = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(pdf.pages) > max_pages:
                raise SpecError(f"This PDF has {len(pdf.pages)} pages. The limit is {max_pages}.")
            for n, page in enumerate(pdf.pages, 1):
                rows = {}
                for w in page.extract_words(keep_blank_chars=True, x_tolerance=3, extra_attrs=["size"]):
                    rows.setdefault(round(w["bottom"]), []).append(w)
                for _, words in sorted(rows.items()):
                    words.sort(key=lambda w: w["x0"])
                    lines.append(Line(n, words[0]["size"], [(w["x0"], w["text"].strip()) for w in words]))
    except SpecError:
        raise
    except Exception as error:
        raise SpecError("This file could not be read as a PDF. Check that it opens and has no password.") from error
    if not lines:
        raise SpecError("This PDF has no readable text. It may be a scan, which Spec2Prod cannot read yet. Upload a text-based PDF, or run OCR on the scan and save it as a searchable PDF first.")
    return lines


def pages(lines) -> list[str]:
    """Plain text per page; index 0 is page 1."""
    out = [""] * max((l.page for l in lines), default=0)
    for l in lines:
        out[l.page - 1] += l.text + "\n"
    return out
