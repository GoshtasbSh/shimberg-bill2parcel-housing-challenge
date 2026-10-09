"""This module checks every PDF stream pypdf is about to decode, and what it decodes.

check_stream refuses a stream whose /Filter lists more than MAX_FILTERS filters, and
any stream once the reader's deadline has passed. guarded_decoding runs it before
every decode pypdf makes while it is open (cross-reference and object streams, page
content, forms, fonts), and refuses a file once its decodes pass MAX_DECODED bytes in
all. The millage-dor and income-limits-fhfc readers read inside it. Session 03 made
it after reviews found pypdf applies every filter a stream lists, with no cap on how
many (a 277 KB file read for 13.2 s), and keeps every object stream it decodes, each
up to 75,000,000 bytes (a 1.7 MB file filled 2 GB of memory in 0.7 s).
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pypdf
import pypdf.filters
from pypdf.errors import LimitReachedError

# Chosen, above every real file: measured 2026-10-05 over every stream of the 2026
# FHFC PDF and the 58 2025 TACD PDFs (1,736 streams), at most 2 filters on one stream
# (one DeSoto image, [/FlateDecode /DCTDecode]); none had an indirect /Filter.
MAX_FILTERS = 4
# Chosen, above every real file: measured 2026-10-09 by summing every decode the
# readers made, 2,677,100 bytes for the 2026 FHFC PDF (largest one stream 224,660
# bytes) and 37,388 for the 2025 Alachua TACD PDF. The largest TACD file in content
# (Collier, 1,335,912 content units, 2026-10-05) was not re-measured. It is also
# pypdf's limit for one Flate, LZW, run-length or page-content-array decode.
MAX_DECODED = 20_000_000


class Refused(ValueError):
    """A stream the reader will not decode; the message follows the file name."""


class TooManyFilters(Refused):
    """A stream lists more filters than the reader allows."""


class TooMuchDecoded(Refused):
    """The file's streams decode to more bytes than the reader allows."""


class TooSlow(ValueError):
    """Reading ran past the reader's deadline."""


def check_stream(stream: Any, deadline: float | None) -> None:
    """Refuse a stream with more than MAX_FILTERS filters, or one past deadline.

    deadline is a time.monotonic() value, or None for no deadline. Nothing is decoded
    here; a /Filter given by reference is followed, as pypdf 6.19.0 does.
    """
    if deadline is not None and time.monotonic() > deadline:
        raise TooSlow("took longer than the reading time cap")
    found: Any = stream.get("/Filter") if hasattr(stream, "get") else None
    found = found.get_object() if hasattr(found, "get_object") else found
    if isinstance(found, list) and len(found) > MAX_FILTERS:
        raise TooManyFilters(f"has a stream with more than {MAX_FILTERS} filters")


@contextmanager
def guarded_decoding(deadline: float | None) -> Iterator[None]:
    """Run check_stream before every stream decode pypdf makes while this is open.

    pypdf 6.19.0 decodes every stream through pypdf.filters.decode_stream_data, which
    it looks up at each decode, so that is the one name replaced here and put back at
    the end. The bytes each decode returns are summed, and pypdf's own output limits
    are lowered to MAX_DECODED, so one decode cannot pass it either. pypdf catches
    some errors itself (around a form it cannot read, or while it rebuilds a broken
    cross-reference), so after the first refusal every later decode is refused too,
    and the refusal is raised when the block ends. It swaps a module-wide name, so it
    is neither reentrant nor thread-safe: the fetchers read one PDF at a time, and
    concurrent reads would need a lock around it.
    """
    original = pypdf.filters.decode_stream_data
    refused: list[ValueError] = []
    decoded = 0

    def guarded(stream: Any) -> bytes:
        nonlocal decoded
        if refused:
            raise refused[0]
        try:
            check_stream(stream, deadline)
            try:
                data: bytes = original(stream)
            except LimitReachedError as exc:
                past = f"has a stream past the {MAX_DECODED} byte decode limit"
                raise TooMuchDecoded(past) from exc
            decoded += len(data)
            if decoded > MAX_DECODED:
                raise TooMuchDecoded(f"decodes more than {MAX_DECODED} stream bytes")
        except (Refused, TooSlow) as exc:
            refused.append(exc)
            raise
        return data

    pypdf.filters.decode_stream_data = guarded
    try:
        with pypdf.apply_configuration(
            zlib_maximum_output_length=MAX_DECODED,
            lzw_maximum_output_length=MAX_DECODED,
            run_length_maximum_output_length=MAX_DECODED,
            array_based_stream_maximum_output_length=MAX_DECODED,
        ):
            yield
    except Exception as exc:
        if refused and exc is not refused[0]:
            raise refused[0] from exc
        raise
    finally:
        pypdf.filters.decode_stream_data = original
    if refused:
        raise refused[0]
