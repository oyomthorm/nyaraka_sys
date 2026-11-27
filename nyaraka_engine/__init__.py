"""Nyaraka watermark engine - independent of Flask and Celery.

This package defines the WatermarkMethod contract and a method registry.
Concrete methods (aegis_freq, pymupdf_text, homoglyph) implement embed and
extract in Batch 5. The contract is fixed now so database, distribution
blueprint, and Celery workers can all be written against it.
"""
from nyaraka_engine.base import WatermarkMethod
from nyaraka_engine.registry import all_methods, get_method

__all__ = ["WatermarkMethod", "get_method", "all_methods"]
