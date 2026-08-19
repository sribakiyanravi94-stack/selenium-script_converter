from sqlmodel import SQLModel, Field
from datetime import datetime
from typing import Optional
import enum

class MonitorState(str, enum.Enum):
    PENDING = "PENDING"
    CONVERTED = "CONVERTED"
    VALIDATED = "VALIDATED"
    IMPORTED = "IMPORTED"
    TESTED = "TESTED"
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"

class MigrationJob(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: str
    source_vendor: str
    state: MonitorState = MonitorState.PENDING
    created_at: datetime = Field(default_factory=datetime.utcnow)
    total: int = 0
    completed: int = 0
    failed: int = 0

class MonitorRecord(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    job_id: int = Field(foreign_key="migrationjob.id")
    idempotency_key: str = Field(index=True, unique=True)
    source_native_id: str
    state: MonitorState = MonitorState.PENDING
    site24x7_id: Optional[str] = None
    confidence: float = 0.0
    error: Optional[str] = None
