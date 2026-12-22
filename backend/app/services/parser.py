from dataclasses import dataclass
import pymupdf


@dataclass(frozen=True)
class Page:
    width: float
    height: float
    rotation: int
    text: str
    words: tuple  # (x0, y0, x1, y1, text, block, line, word)


def parse_pdf(data: bytes) -> tuple[Page, ...]:
    if not data.startswith(b"%PDF-"):
        raise ValueError
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        if not pdf.is_pdf or pdf.needs_pass or not 1 <= len(pdf) <= 500:
            raise ValueError
        pages = []
        remaining = 200_000
        for page in pdf:
            layout = page.get_textpage()
            words = tuple(layout.extractWORDS())
            remaining -= len(words)
            if remaining < 0:
                raise ValueError
            bounds = page.rect * page.derotation_matrix
            pages.append(Page(bounds.width, bounds.height, page.rotation,
                              layout.extractText(), words))
        return tuple(pages)

