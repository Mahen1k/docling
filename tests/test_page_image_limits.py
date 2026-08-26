# SPDX-FileCopyrightText: The Docling Contributors
# SPDX-License-Identifier: MIT

from io import BytesIO

import pytest

from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend
from docling.datamodel.base_models import InputFormat, Page
from docling.datamodel.document import InputDocument


def _single_page_pdf(width: float, height: float) -> bytes:
    """Build a minimal, contentless one-page PDF with the given MediaBox."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] >>" % (width, height),
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref_offset = len(out)
    out += b"xref\n0 %d\n" % (len(objects) + 1)
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref_offset,
    )
    return bytes(out)


def _page_for(pdf_bytes: bytes, max_image_size: int | None) -> Page:
    in_doc = InputDocument(
        path_or_stream=BytesIO(pdf_bytes),
        format=InputFormat.PDF,
        filename="synthetic.pdf",
        backend=PyPdfiumDocumentBackend,
    )
    backend = PyPdfiumDocumentBackend(in_doc, BytesIO(pdf_bytes))
    page_backend = backend.load_page(0)

    page = Page(page_no=0)
    page._backend = page_backend
    page.size = page_backend.get_size()
    page._max_image_size = max_image_size
    return page


def test_oversized_page_is_capped_to_max_image_size():
    """A page declaring huge dimensions must not render to an unbounded bitmap.

    PDF permits a MediaBox up to 14400x14400 pt, so an untrusted file can ask
    for a multi-gigabyte render from a document of a few hundred bytes.
    """
    page = _page_for(_single_page_pdf(14400, 14400), max_image_size=1024)

    image = page.get_image(scale=1.0)

    assert image is not None
    assert max(image.size) == 1024


def test_cap_applies_to_scales_requested_by_later_stages():
    """The ceiling is page-wide, not just for the scale preprocessing asked for.

    Table structure and enrichment call get_image with their own scale; without
    a page-wide cap those calls would re-render unbounded.
    """
    page = _page_for(_single_page_pdf(14400, 14400), max_image_size=1024)

    image = page.get_image(scale=4.0)

    assert image is not None
    assert max(image.size) == 1024


@pytest.mark.parametrize("scale", [1.0, 2.0])
def test_ordinary_page_is_unaffected_by_the_cap(scale):
    """A normal page at a normal scale renders exactly as it did before."""
    page = _page_for(_single_page_pdf(595, 842), max_image_size=8192)

    image = page.get_image(scale=scale)

    assert image is not None
    assert image.size == (round(595 * scale), round(842 * scale))
