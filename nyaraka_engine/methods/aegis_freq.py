from nyaraka_engine.base import WatermarkMethod


class AegisFreqMethod(WatermarkMethod):
    """Frequency-domain blind watermark. Covert. Ships in v0.2.

    When implemented, this becomes the default for PDFs because it is:
      - visually imperceptible,
      - text-extraction silent,
      - robust to re-save and mild transforms.

    v0.1 does not ship it. Distribute requests selecting this method will
    fail during Batch 5b when the worker calls .embed() and receives
    NotImplementedError. Callers should use pymupdf_text in v0.1."""

    name = "aegis_freq"
    detectable_by_recipient = False
    survives = ["pdf_resave", "mild_compression", "crop"]

    def embed(self, source_path: str, payload: bytes, out_path: str) -> None:
        raise NotImplementedError(
            "aegis_freq lands in v0.2; use pymupdf_text for v0.1"
        )

    def extract(self, watermarked_path: str) -> bytes | None:
        raise NotImplementedError(
            "aegis_freq lands in v0.2; use pymupdf_text for v0.1"
        )
