from pydantic import BaseModel
from typing import Optional, Literal, Any

class TargetLocator(BaseModel):
    strategy: Literal["css", "xpath", "id", "name", "link_text"]
    value: str

class StepTarget(BaseModel):
    primary: TargetLocator
    fallbacks: list[TargetLocator] = []

class WaitConfig(BaseModel):
    kind: str   # element_visible, element_clickable, network_idle, etc.
    timeout_ms: int = 10000

class StepMeta(BaseModel):
    source_line: Optional[int] = None
    lowering: Literal["exact", "lossy", "unsupported"] = "exact"

class CanonicalStep(BaseModel):
    op: str
    target: Optional[StepTarget] = None
    value: Optional[str] = None
    wait: Optional[WaitConfig] = None
    meta: StepMeta = StepMeta()

class CanonicalMonitor(BaseModel):
    cmm_version: str = "1.0"
    source: dict[str, Any]
    identity: dict[str, Any]
    schedule: dict[str, Any]
    browser: dict[str, Any] = {}
    auth: Optional[dict[str, Any]] = None
    transaction: dict[str, Any]   # {"steps": list[CanonicalStep]}
    conversion: dict[str, Any] = {
        "confidence": 0.0,
        "unsupported": [],
        "manual_review": []
    }
