from typing import Protocol, runtime_checkable
from core.models.cmm import CanonicalMonitor

@runtime_checkable
class SourceAdapter(Protocol):
    vendor: str
    capabilities: dict

    def parse(self, raw: bytes) -> CanonicalMonitor: ...
