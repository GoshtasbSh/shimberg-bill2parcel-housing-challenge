"""This package is the bill compiler, which turns a bill into a draft rules file.

Session 07 made it as seven plain-function stages.
They are ingest, pdf, split, provider, extract, verify and assemble.
"""

# Each later work package adds its module here when the module exists.
__all__ = ["assemble", "extract", "ingest", "pdf", "provider", "split", "verify"]
