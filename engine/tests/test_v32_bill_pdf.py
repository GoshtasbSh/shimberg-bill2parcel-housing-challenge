"""These tests plant hostile PDFs at the bill reader (b2p.compiler.pdf) and check it
runs under the shared decoding guard of the layer readers (b2p.pdf_forms): a filter
chain past MAX_FILTERS and a stream that inflates past MAX_DECODED are refused as
too_large before the bytes are held, and every committed bill fixture reads as before.
Session V32 made them (F2, lead decision Q4); files are built in memory."""

import hashlib
import tracemalloc
import zlib
from pathlib import Path

import pytest
from b2p.compiler import pdf
from b2p.compiler.ingest import IngestError
from b2p.pdf_forms import MAX_DECODED
from synth_pdf import _file, chained_pdf

BILLS = Path(__file__).parent / "fixtures" / "compiler" / "bills"


def _bomb(decoded: int) -> bytes:
    """A one-page PDF whose content stream inflates to decoded bytes of moveto ops."""
    packed = zlib.compress(b"0 0 m\n" * (decoded // 6), 9)
    return _file(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << >> >>",
            b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream"
            % (len(packed), packed),
        ]
    )


@pytest.mark.parametrize("where", ["contents", "form", "font"])
def test_a_filter_chain_past_the_shared_cap_is_too_large(
    tmp_path: Path, where: str
) -> None:
    path = tmp_path / "chain.pdf"
    path.write_bytes(chained_pdf(8, where))
    with pytest.raises(IngestError) as hit:
        pdf.pdf_text(path)
    assert hit.value.code == "too_large", hit.value
    with pytest.raises(IngestError) as again:
        pdf.pdf_bill_text(path.read_bytes(), path.name)
    assert again.value.code == "too_large", again.value


def test_a_stream_that_inflates_past_the_decode_cap_is_refused_unheld(
    tmp_path: Path,
) -> None:
    """60 MB of page content from a tiny file: refused as too_large, and the reader
    never holds all the inflated bytes (pypdf's own limit alone is 75 MB)."""
    body = _bomb(60_000_000)
    assert len(body) < 1_000_000
    path = tmp_path / "bomb.pdf"
    path.write_bytes(body)
    tracemalloc.start()
    try:
        with pytest.raises(IngestError) as hit:
            pdf.pdf_text(path)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert hit.value.code == "too_large", hit.value
    # pypdf copies a decoded stream about twice; capped at MAX_DECODED that peaks
    # near 52 MB here, where the unguarded reader held 135 MB (V32, measured).
    assert peak < 3 * MAX_DECODED, peak


# Text sha of each committed text-layer bill, recorded before V32 (main 5f36a99).
BEFORE = {
    "hb1389-2026-er.pdf": "7eddc5ce7a5617fd8611f76ecf665562"
    "b9cd6318b6c627f573e7964ab4c1cf89",
    "sb1730-2025-er.pdf": "ae8b9538c5b148e5d682981725dab800"
    "c4b558ba90e5fbf046b8586c37ef43bf",
    "sb962-2026-filed.pdf": "6f0e85712c83eb82f50982012c8422bb"
    "f9b46bacffbfb6e2e88deec25e0d285a",
}


@pytest.mark.parametrize(("name", "sha"), sorted(BEFORE.items()))
def test_every_committed_bill_reads_as_before_under_the_guard(
    name: str, sha: str
) -> None:
    """Each committed text-layer bill gives the text it gave before V32."""
    text = pdf.pdf_text(BILLS / name)
    assert hashlib.sha256(text.encode()).hexdigest() == sha
