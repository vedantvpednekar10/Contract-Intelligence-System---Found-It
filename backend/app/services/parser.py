from pathlib import Path
from dataclasses import dataclass
import pymupdf


TESSDATA = Path(__file__).resolve().parents[2] / "models" / "tessdata"


@dataclass(frozen=True)
class Page:
    width: float
    height: float
    rotation: int
    text: str
    words: tuple  # (x0, y0, x1, y1, text, block, line, word)

    extraction: str = "native"


def extract(page, defer=False):
    native = page.get_textpage()
    words = tuple(native.extractWORDS())
    if len(words) >= 8 or not page.get_images():
        return native.extractText(), words, "native"
    # Ignore tiny logos. A sparse text layer can consist of a page number alone.
    area = page.rect.get_area()
    if not any(pymupdf.Rect(im["bbox"]).get_area() >= area * .15 for im in page.get_image_info()):
        return native.extractText(), words, "native"
    fallback = (native.extractText(), words, "incomplete")
    if defer or not (TESSDATA / "eng.traineddata").exists():
        return fallback
    rotation = page.rotation
    try:
        if rotation:
            page.set_rotation(0)
        dpi = min(200, int(72 * (6500000 / max(area, 1)) ** .5))
        if dpi < 36:
            return fallback
        layout = page.get_textpage_ocr(full=True, language="eng", dpi=dpi, tessdata=str(TESSDATA))
        recognized = tuple(layout.extractWORDS())
        if len(recognized) <= len(words):
            return fallback
        return layout.extractText(), recognized, "ocr"
    except (RuntimeError, ValueError, OSError):
        return fallback
    finally:
        if rotation:
            page.set_rotation(rotation)


def recognize_page(data, index):
    # Reopen on the single PDF worker so other uploads can run between pages.
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        return extract(pdf[index])


def parse_pdf(data: bytes, defer=False) -> tuple[Page, ...]:
    if not data.startswith(b"%PDF-"):
        raise ValueError
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        if not pdf.is_pdf or pdf.needs_pass or not 1 <= len(pdf) <= 500:
            raise ValueError
        pages = []
        remaining = 200_000
        for page in pdf:
            text, words, extraction = extract(page, defer)
            remaining -= len(words)
            if remaining < 0:
                raise ValueError
            bounds = page.rect * page.derotation_matrix
            pages.append(Page(bounds.width, bounds.height, page.rotation,
                              text, words, extraction))
        return tuple(pages)

