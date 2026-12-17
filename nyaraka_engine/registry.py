"""Method registry: name -> WatermarkMethod instance."""
from nyaraka_engine.base import WatermarkMethod
from nyaraka_engine.methods import aegis_freq, dct_page_image, homoglyph, pymupdf_text, pymupdf_text_ocr

_METHODS: dict[str, WatermarkMethod] = {
    dct_page_image.DctPageImageMethod.name: dct_page_image.DctPageImageMethod(),
    pymupdf_text.PyMuPDFTextMethod.name: pymupdf_text.PyMuPDFTextMethod(),
    pymupdf_text_ocr.PyMuPDFTextOcrMethod.name: pymupdf_text_ocr.PyMuPDFTextOcrMethod(),
    aegis_freq.AegisFreqMethod.name: aegis_freq.AegisFreqMethod(),
    homoglyph.HomoglyphMethod.name: homoglyph.HomoglyphMethod(),
}


def get_method(name: str) -> WatermarkMethod:
    """Return the method instance for name (KeyError if unknown)."""
    return _METHODS[name]


def all_methods() -> list[WatermarkMethod]:
    """Return every registered method instance."""
    return list(_METHODS.values())
