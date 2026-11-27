"""Method registry: name -> WatermarkMethod instance."""
from nyaraka_engine.base import WatermarkMethod
from nyaraka_engine.methods import aegis_freq, homoglyph, pymupdf_text

_METHODS: dict[str, WatermarkMethod] = {
    aegis_freq.AegisFreqMethod.name: aegis_freq.AegisFreqMethod(),
    pymupdf_text.PyMuPDFTextMethod.name: pymupdf_text.PyMuPDFTextMethod(),
    homoglyph.HomoglyphMethod.name: homoglyph.HomoglyphMethod(),
}


def get_method(name: str) -> WatermarkMethod:
    """Return the method instance for name (KeyError if unknown)."""
    return _METHODS[name]


def all_methods() -> list[WatermarkMethod]:
    """Return every registered method instance."""
    return list(_METHODS.values())
