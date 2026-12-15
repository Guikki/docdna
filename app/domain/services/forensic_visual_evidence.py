from hashlib import sha256
from math import isfinite
from pathlib import Path

import pymupdf


def _comparison_rectangle(page, details, region):
    bounds = details.get("line_bounds_ocr" if region == "line" else "itf_bounds_pdf")
    if (
        not isinstance(bounds, (tuple, list)) or len(bounds) != 4
        or not all(type(value) in (int, float) and isfinite(value) for value in bounds)
    ):
        raise ValueError("Localização visual indisponível.")
    if region == "line":
        rect = pymupdf.Rect(*(coordinate / 2 for coordinate in bounds))
    else:
        x, y, width, height = bounds
        rect = pymupdf.Rect(x, y, x + width, y + height)
    if rect.is_empty or not page.rect.contains(rect) or rect.get_area() > 100_000:
        raise ValueError("Geometria visual sem suporte.")
    return rect


def render_comparison_crop(source: Path, digest: str, details: dict, region: str) -> bytes:
    """Render localized evidence without modifying the verified original."""
    if not digest or details.get("pdf_sha256") != digest:
        raise ValueError("A referência ao PDF original não está disponível.")
    page_number = details.get("page")
    if region not in {"line", "itf", "overview"} or type(page_number) is not int or page_number < 1:
        raise ValueError("Localização visual indisponível.")
    pdf_bytes = source.read_bytes()
    if sha256(pdf_bytes).hexdigest() != digest:
        raise ValueError("O PDF original não corresponde ao SHA-256 registrado.")
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as document:
        if page_number > len(document):
            raise ValueError("Página não disponível no PDF original.")
        page = document[page_number - 1]
        if page.rotation:
            raise ValueError("Geometria visual sem suporte.")
        if region == "overview":
            if page.rect.get_area() > 2_000_000:
                raise ValueError("Página excede a área suportada.")
            line = _comparison_rectangle(page, details, "line")
            itf = _comparison_rectangle(page, details, "itf")
            page.draw_rect(line, color=(0, 0.25, 1), width=2)
            page.draw_rect(itf, color=(1, 0.4, 0), width=2)
            return page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False).tobytes("png")
        rect = _comparison_rectangle(page, details, region)
        clip = pymupdf.Rect(rect.x0 - 2, rect.y0 - 2, rect.x1 + 2, rect.y1 + 2) & page.rect
        return page.get_pixmap(matrix=pymupdf.Matrix(3, 3), clip=clip, alpha=False).tobytes("png")
