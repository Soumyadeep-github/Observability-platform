"""Request models for the HTTP edge."""
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class Publication(BaseModel):
    model_config = ConfigDict(extra="forbid")
    eventId: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_.:-]+$")
    assetId: str = Field(min_length=1, max_length=128)
    publishedAt: AwareDatetime
    evidenceKind: Literal["sink_commit"]


class IncidentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["acknowledged", "resolved"]


class Identity(BaseModel):
    model_config = ConfigDict(extra='allow')
    namespace: str = Field(min_length=1, max_length=1024)
    name: str = Field(min_length=1, max_length=1024)


class RunIdentity(BaseModel):
    model_config = ConfigDict(extra='allow')
    runId: UUID


class RunEventEnvelope(BaseModel):
    """Bounded RunEvent envelope only; Marquez validates the full specification.

    Extra facets/extensions survive forwarding. Schema URLs are metadata and are
    never fetched by this application. DatasetEvent/JobEvent are not supported by
    this POC ingress; it intentionally accepts RunEvents only.
    """
    model_config = ConfigDict(extra='allow')
    eventType: Literal['START', 'RUNNING', 'COMPLETE', 'ABORT', 'FAIL', 'OTHER']
    eventTime: AwareDatetime
    producer: str = Field(min_length=1, max_length=2048)
    schemaURL: str = Field(min_length=1, max_length=2048)
    run: RunIdentity
    job: Identity
    inputs: list[Identity] = Field(default_factory=list, max_length=100)
    outputs: list[Identity] = Field(default_factory=list, max_length=100)
