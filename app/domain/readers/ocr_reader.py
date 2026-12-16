from io import BytesIO
from dataclasses import replace
from time import monotonic
from typing import Any

import pymupdf
import pytesseract
from PIL import Image, ImageOps
from pytesseract import Output

from app.config.settings import settings
from app.domain.models.document_ocr import DocumentOcr
from app.domain.models.ocr_result import OcrResult
from app.domain.models.ocr_text_box import OcrTextBox
from app.domain.readers.base_reader import BaseReader


class OcrReader(BaseReader):

    def __init__(self, language: str = "por") -> None:
        self.language = language

        pytesseract.pytesseract.tesseract_cmd = str(
            settings.TESSERACT_CMD
        )

    def read(self, source: str) -> OcrResult:
        pages_text: list[str] = []
        text_boxes: list[OcrTextBox] = []

        pages_processed = 0
        pages_with_text = 0

        with pymupdf.open(source) as document:
            for page_number, page in enumerate(
                document,
                start=1,
            ):
                pages_processed += 1

                page_image = self._render_page(page)

                ocr_data = pytesseract.image_to_data(
                    page_image,
                    lang=self.language,
                    output_type=Output.DICT,
                )

                page_boxes = self._build_text_boxes(
                    ocr_data=ocr_data,
                    page_number=page_number,
                )

                page_text = self._build_page_text(
                    ocr_data=ocr_data,
                )

                text_boxes.extend(replace(box, page_rotation=page.rotation) for box in page_boxes)

                if not page_text:
                    continue

                pages_with_text += 1

                pages_text.append(
                    f"--- Página {page_number} ---\n"
                    f"{page_text}"
                )

        content = "\n\n".join(pages_text)

        document_ocr = DocumentOcr(
            content=content,
            character_count=len(content),
            pages_processed=pages_processed,
            pages_with_text=pages_with_text,
            language=self.language,
        )

        return OcrResult(
            document_ocr=document_ocr,
            text_boxes=text_boxes,
        )

    def read_regions(self, source: str, regions: list[dict]) -> list[OcrTextBox]:
        """OCR de recortes em 4x, devolvendo caixas na escala OCR original 2x."""
        boxes = []
        with pymupdf.open(source) as document:
            for request in regions[:4]:
                page_number = request["page_number"]
                if type(page_number) is not int or not 1 <= page_number <= len(document):
                    continue
                page = document[page_number-1]
                if page.rotation:
                    # Mantém o OCR original; este recorte não presume uma
                    # transformação geométrica segura para páginas rotacionadas.
                    continue
                clip = pymupdf.Rect(*(v / 2 for v in request["bounds_ocr_pixels"])) & page.rect
                if clip.is_empty or clip.is_infinite:
                    continue
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(4, 4), clip=clip, alpha=False)
                image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
                data = pytesseract.image_to_data(
                    image, lang=self.language, config="--psm 6", output_type=Output.DICT,
                )
                for box in self._build_text_boxes(data, page_number):
                    boxes.append(replace(
                        box, left=round((pixmap.x+box.left)/2), top=round((pixmap.y+box.top)/2),
                        width=round(box.width/2), height=round(box.height/2),
                        region_bounds=tuple(request["bounds_ocr_pixels"]),
                    ))
        return boxes

    # Etapa 3 (D7, D10): releitura só da faixa de valores, sem fio nem rótulo.
    VALUE_BAND_SCALE = 4
    VALUE_BAND_BORDER = 20
    VALUE_BAND_CONFIG = "--psm 6 -c tessedit_char_whitelist=0123456789-/"

    def read_value_bands(self, source: str, bands: list[dict], *, scale: int | None = None) -> list[OcrTextBox]:
        """OCR de faixas de valores (escala 4× por padrão, cinza com autocontraste, só dígitos).

        Devolve caixas na escala OCR original (2×), marcadas com ``region_bounds``.
        """
        boxes = []
        scale, border = scale or self.VALUE_BAND_SCALE, self.VALUE_BAND_BORDER
        with pymupdf.open(source) as document:
            for request in bands[:4]:
                page_number = request["page_number"]
                if type(page_number) is not int or not 1 <= page_number <= len(document):
                    continue
                page = document[page_number-1]
                if page.rotation:
                    continue
                clip = pymupdf.Rect(*(v / 2 for v in request["bounds_ocr_pixels"])) & page.rect
                if clip.is_empty or clip.is_infinite:
                    continue
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=clip, alpha=False)
                image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
                image = ImageOps.expand(ImageOps.autocontrast(ImageOps.grayscale(image)), border=border, fill=255)
                data = pytesseract.image_to_data(
                    image, lang=self.language, config=self.VALUE_BAND_CONFIG, output_type=Output.DICT,
                )
                ratio = scale / 2
                for box in self._build_text_boxes(data, page_number):
                    boxes.append(replace(
                        box,
                        left=round((pixmap.x + box.left - border) / ratio),
                        top=round((pixmap.y + box.top - border) / ratio),
                        width=round(box.width / ratio), height=round(box.height / ratio),
                        region_bounds=tuple(request["bounds_ocr_pixels"]),
                    ))
        return boxes

    LINE_SCALE = 6

    def read_line(self, source: str, page_number: int, bounds_ocr_pixels, charset: str | None = None,
                  *, scale: int | None = None) -> list[OcrTextBox]:
        """Relê UMA linha (psm 7, cinza com autocontraste, alfabeto opcional); caixas em 2×."""
        scale, border = scale or self.LINE_SCALE, self.VALUE_BAND_BORDER
        with pymupdf.open(source) as document:
            if type(page_number) is not int or not 1 <= page_number <= len(document):
                return []
            page = document[page_number-1]
            if page.rotation:
                return []
            clip = pymupdf.Rect(*(v / 2 for v in bounds_ocr_pixels)) & page.rect
            if clip.is_empty or clip.is_infinite:
                return []
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=clip, alpha=False)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            image = ImageOps.expand(ImageOps.autocontrast(ImageOps.grayscale(image)), border=border, fill=255)
            config = "--psm 7" + (f" -c tessedit_char_whitelist={charset}" if charset else "")
            data = pytesseract.image_to_data(image, lang=self.language, config=config, output_type=Output.DICT)
            ratio = scale / 2
            return [
                replace(box, left=round((pixmap.x + box.left - border) / ratio),
                        top=round((pixmap.y + box.top - border) / ratio),
                        width=round(box.width / ratio), height=round(box.height / ratio),
                        region_bounds=tuple(bounds_ocr_pixels))
                for box in self._build_text_boxes(data, page_number)
            ]

    def _render_page(
        self,
        page: pymupdf.Page,
    ) -> Image.Image:
        pixmap = page.get_pixmap(
            matrix=pymupdf.Matrix(2, 2),
            alpha=False,
        )

        image_bytes = BytesIO(
            pixmap.tobytes("png")
        )

        image = Image.open(image_bytes)

        return image.convert("RGB")

    def read_caption_passes(
        self, source: str, page_number: int,
        blocks: tuple[tuple[float, float, float, float], ...], barcode_top: float,
    ) -> list[list[OcrTextBox]]:
        """Relê cada bloco isolado em duas configurações e devolve caixas em 2×."""
        if len(blocks) != 4:
            return []
        with pymupdf.open(source) as document:
            if not 1 <= page_number <= len(document):
                return []
            page = document[page_number - 1]
            if page.rotation:
                return []
            rects = [pymupdf.Rect(*(value / 2 for value in block)) for block in blocks]
            if any(rect.is_empty or not page.rect.contains(rect) or rect.y1 > barcode_top / 2
                   for rect in rects):
                return []
            cuts = [(left.x1 + right.x0) / 2 for left, right in zip(rects, rects[1:])]
            edges = [page.rect.x0, *cuts, page.rect.x1]
            clips = [
                pymupdf.Rect(
                    max(rect.x0 - 2, edges[i]), rect.y0 - 2,
                    min(rect.x1 + 2, edges[i + 1]), min(rect.y1 + 2, barcode_top / 2),
                ) & page.rect
                for i, rect in enumerate(rects)
            ]
            if any(not clip.contains(rect) for clip, rect in zip(clips, rects)):
                return []
            if sum(clip.get_area() for clip in clips) > 10_000:
                return []
            caption_region = clips[0] | clips[-1]
            if any(caption_region.intersects(pymupdf.Rect(word[:4]))
                   for word in page.get_text("words")):
                return []

            passes = []
            deadline = monotonic() + 8
            for scale, psm in ((4, 8), (5, 13)):
                pass_boxes = []
                for clip in clips:
                    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=clip, alpha=False)
                    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        return []
                    data = pytesseract.image_to_data(
                        image, lang=self.language, config=f"--psm {psm}",
                        output_type=Output.DICT, timeout=min(5, remaining),
                    )
                    boxes = self._build_text_boxes(data, page_number)
                    if len(boxes) != 1:
                        return []
                    box = boxes[0]
                    pass_boxes.append(replace(
                        box, left=round((pixmap.x + box.left) * 2 / scale),
                        top=round((pixmap.y + box.top) * 2 / scale),
                        width=round(box.width * 2 / scale),
                        height=round(box.height * 2 / scale),
                    ))
                passes.append(pass_boxes)
            return passes

    def _build_text_boxes(
        self,
        ocr_data: dict[str, list[Any]],
        page_number: int,
    ) -> list[OcrTextBox]:
        boxes: list[OcrTextBox] = []

        total_items = len(
            ocr_data.get("text", [])
        )

        for index in range(total_items):
            text = str(
                ocr_data["text"][index]
            ).strip()

            if not text:
                continue

            confidence = self._parse_confidence(
                ocr_data["conf"][index]
            )

            if confidence < 0:
                continue

            boxes.append(
                OcrTextBox(
                    page_number=page_number,
                    text=text,
                    confidence=confidence,
                    left=int(
                        ocr_data["left"][index]
                    ),
                    top=int(
                        ocr_data["top"][index]
                    ),
                    width=int(
                        ocr_data["width"][index]
                    ),
                    height=int(
                        ocr_data["height"][index]
                    ),
                )
            )

        return boxes

    def _build_page_text(
        self,
        ocr_data: dict[str, list[Any]],
    ) -> str:
        lines: dict[
            tuple[int, int, int],
            list[tuple[int, str]],
        ] = {}

        total_items = len(
            ocr_data.get("text", [])
        )

        for index in range(total_items):
            text = str(
                ocr_data["text"][index]
            ).strip()

            if not text:
                continue

            confidence = self._parse_confidence(
                ocr_data["conf"][index]
            )

            if confidence < 0:
                continue

            line_key = (
                int(ocr_data["block_num"][index]),
                int(ocr_data["par_num"][index]),
                int(ocr_data["line_num"][index]),
            )

            word_number = int(
                ocr_data["word_num"][index]
            )

            lines.setdefault(
                line_key,
                [],
            ).append(
                (
                    word_number,
                    text,
                )
            )

        page_lines: list[str] = []

        for line_key in sorted(lines):
            ordered_words = sorted(
                lines[line_key],
                key=lambda item: item[0],
            )

            line_text = " ".join(
                word
                for _, word in ordered_words
            ).strip()

            if line_text:
                page_lines.append(line_text)

        return "\n".join(page_lines)

    def _parse_confidence(
        self,
        raw_confidence: Any,
    ) -> float:
        try:
            return float(raw_confidence)

        except (
            TypeError,
            ValueError,
        ):
            return -1.0
