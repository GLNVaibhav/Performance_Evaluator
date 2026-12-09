"""Operator-reviewed staging metadata for offline discovery and previews."""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.schemas.intent import IntentCompilationResponse


_HTTPS_ORIGIN = re.compile(
    r"https://(?P<host>[a-z0-9.-]+)(?::443)?/?", re.ASCII | re.IGNORECASE
)
_HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")

ExactPath = Annotated[str, StringConstraints(max_length=256)]


def is_exact_path(value: str) -> bool:
    return (
        0 < len(value) <= 256
        and re.fullmatch(r"/(?:[A-Za-z0-9._~-]+/)*[A-Za-z0-9._~-]*", value) is not None
        and not {".", ".."}.intersection(value.split("/"))
    )


class ExternalTargetDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=80)
    origin: str = Field(max_length=270)
    authorization_reference: str = Field(min_length=1, max_length=160)
    authorization_attested: Literal[True]
    get_paths: list[ExactPath] = Field(min_length=1, max_length=16)
    max_duration_s: int = Field(default=5, ge=1, le=15, strict=True)

    @field_validator("origin")
    @classmethod
    def normalize_origin(cls, value: str) -> str:
        match = _HTTPS_ORIGIN.fullmatch(value)
        if match is None:
            raise ValueError("Use an HTTPS origin on port 443 without a path")
        host = match["host"].lower()
        labels = host.split(".")
        if (len(host) > 253 or len(labels) < 2 or any(not _HOST_LABEL.fullmatch(label) for label in labels)
                or not labels[-1].isalpha() or labels[-1] in {"local", "localhost", "internal", "lan", "onion"}):
            raise ValueError("Use a qualified HTTPS hostname")
        return "https://" + host

    @field_validator("get_paths")
    @classmethod
    def validate_paths(cls, values: list[str]) -> list[str]:
        if any(not is_exact_path(value) for value in values) or len(values) != len(set(values)):
            raise ValueError("Use unique literal paths without query strings, traversal, or wildcards")
        return values


class ExternalTargetView(ExternalTargetDraft):
    id: str
    enabled: bool
    execution_enabled: bool = False
    executable_paths: list[str] = Field(default_factory=list)
    max_baseline_vus: Literal[1, 2] = 1


class ExternalTargetState(BaseModel):
    enabled: bool = Field(strict=True)


class SpecImport(BaseModel):
    document: str = Field(min_length=2, max_length=64 * 1024)


class ImportedEndpoint(BaseModel):
    method: Literal["GET"] = "GET"
    path: str
    provenance: Literal["specification_derived"] = "specification_derived"
    verified: Literal[False] = False
    enrolled: bool


class ExternalPlanPreview(BaseModel):
    target_id: str
    origin: str
    execution_enabled: bool = False
    compilation: IntentCompilationResponse
