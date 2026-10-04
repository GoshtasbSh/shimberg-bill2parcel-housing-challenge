"""This package is the bill compiler, which turns a bill into a draft rules file.

Session 07 made it as six plain-function stages.
They are ingest, split, provider, extract, verify and assemble.
"""

__all__ = ["assemble", "extract", "ingest", "provider", "split", "verify"]
