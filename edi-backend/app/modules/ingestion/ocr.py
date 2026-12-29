from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Generator, Iterable
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import BinaryIO

RENDER_TIMEOUT_SECONDS = 12
RECOGNITION_TIMEOUT_SECONDS = 20
RENDER_MAX_PIXELS_PER_SIDE = 2500


class OcrError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _run(
    command: list[str],
    directory: Path,
    *,
    failure_code: str,
    timeout: int,
    env: dict[str, str] | None = None,
) -> None:
    try:
        subprocess.run(
            command,
            cwd=directory,
            env=env,
            check=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        raise OcrError("OCR_TIMEOUT") from None
    except subprocess.CalledProcessError:
        raise OcrError(failure_code) from None
    except OSError:
        raise OcrError("OCR_UNAVAILABLE") from None


def recognize_pdf_pages(
    source: BinaryIO, page_numbers: Iterable[int], *, text_limit: int
) -> Generator[tuple[int, str], None, None]:
    # Copy the stored PDF once. The tools only receive generated names in a private directory.
    try:
        with TemporaryDirectory(prefix="edi-ocr-") as temporary:
            directory = Path(temporary)
            source.seek(0)
            with (directory / "original.pdf").open("wb") as copied:
                shutil.copyfileobj(source, copied)

            environment = {**os.environ, "OMP_THREAD_LIMIT": "1"}
            for page_number in page_numbers:
                name = f"page-{page_number}"
                image = directory / f"{name}.pgm"
                output = directory / f"{name}.txt"
                _run(
                    [
                        "pdftoppm",
                        "-f",
                        str(page_number),
                        "-l",
                        str(page_number),
                        "-scale-to",
                        str(RENDER_MAX_PIXELS_PER_SIDE),
                        "-gray",
                        "-singlefile",
                        "original.pdf",
                        name,
                    ],
                    directory,
                    failure_code="OCR_RENDER_FAILED",
                    timeout=RENDER_TIMEOUT_SECONDS,
                )
                _run(
                    ["tesseract", image.name, name, "-l", "eng"],
                    directory,
                    env=environment,
                    failure_code="OCR_FAILED",
                    timeout=RECOGNITION_TIMEOUT_SECONDS,
                )
                with output.open(encoding="utf-8", errors="replace") as recognized:
                    text = recognized.read(text_limit + 1)
                if len(text) > text_limit:
                    raise OcrError("EXTRACTED_TEXT_LIMIT")
                image.unlink()
                output.unlink()
                yield page_number, text.replace("\x00", "").strip()
    except OSError:
        raise OcrError("OCR_UNAVAILABLE") from None
