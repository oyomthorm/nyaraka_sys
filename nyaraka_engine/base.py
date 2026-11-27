"""WatermarkMethod contract.

Payload is an opaque bytes blob (see nyaraka.services.fingerprint) - NOT a
string. Methods must treat it as bytes end-to-end and must not peek inside.
"""
from abc import ABC, abstractmethod


class WatermarkMethod(ABC):
    name: str
    detectable_by_recipient: bool
    survives: list[str]

    @abstractmethod
    def embed(self, source_path: str, payload: bytes, out_path: str) -> None:
        """Write a watermarked copy of source_path to out_path.

        The method MUST NOT modify source_path.
        """

    @abstractmethod
    def extract(self, watermarked_path: str) -> bytes | None:
        """Return the embedded payload from a candidate document, or None.

        Returning None means "no payload recoverable from this file".
        Returning arbitrary bytes is allowed - the caller runs
        nyaraka.services.fingerprint.parse() to decide if they are ours.
        """
