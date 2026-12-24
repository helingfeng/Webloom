from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


class VariableDefinition(BaseModel):
    name: str
    type: Literal[
        "string", "number", "boolean", "secret", "header", "cookie", "localStorage"
    ]
    description: str = ""
    default: Any = None
    required: bool = True


class OutputDefinition(BaseModel):
    name: str
    description: str = ""


class ScriptBase(BaseModel):
    @field_validator("binding_ids", mode="before")
    @classmethod
    def _binding_ids_default(cls, value):
        return value or []

    workspace_id: int
    name: str
    description: str = ""
    start_url: str = ""
    inputs: list[VariableDefinition] = Field(default_factory=list)
    outputs: list[OutputDefinition] = Field(default_factory=list)
    code: str = ""
    inherit_global: bool = True
    binding_ids: list[int] = Field(default_factory=list)
    run_mode: Literal["manual", "mock"] = "manual"


class ScriptCreate(ScriptBase):
    pass


class ScriptUpdate(ScriptBase):
    pass


class ScriptOut(ScriptBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class ScriptRunRequest(BaseModel):
    mode: Literal["manual", "mock"] | None = None
    inputs: dict[str, Any] = Field(default_factory=dict)


class BatchDeleteIn(BaseModel):
    ids: list[int] = Field(min_length=1)


class BatchDeleteOut(BaseModel):
    deleted: int
