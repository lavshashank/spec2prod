"""The API model: everything later stages need to know about a provider, each part cited to a spec page."""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field as F


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Auth(Base):
    kind: Literal["access_code", "api_key"] = F("api_key", description="access_code: a short-lived code fetched from an endpoint and sent in a header. api_key: fixed credentials sent in headers.")
    code_header: str = F("", description="Header that carries the access code; empty for api_key")
    code_path: str = F("", description="Path that issues the access code; empty for api_key")
    code_field: str = F("accessCode", description="Response field that holds the access code")
    ttl_minutes: int | None = None
    credential_headers: list[str] = F([], description="Headers sent on every call that hold a credential issued by the provider")
    page: int = 0


class Environment(Base):
    name: Literal["UAT", "PROD"]
    base_url: str
    page: int


class FixedHeader(Base):
    name: str
    value: str


class Field(Base):
    name: str = F(description="Exact name used on the wire")
    kind: str = F(description="Type as printed in the spec")
    required: bool
    max_length: int | None
    description: str
    example: str = F(description="Example from the field table, exactly as printed. For a date, convert it to YYYY-MM-DD. Empty if none is given there.")
    page: int


class Endpoint(Base):
    id: str = F(description="Unique snake_case name, for example individual_report")
    name: str
    method: Literal["GET", "POST", "PUT"]
    path: str
    fixed_headers: list[FixedHeader] = F([], description="Headers with a fixed value for this endpoint, such as a product code")
    fields: list[Field] = []
    page: int


Trigger = Literal["auth_invalid", "auth_expired", "missing_field", "invalid_field", "duplicate", "no_record", "other"]


class ErrorCode(Base):
    code: str
    http_status: int
    message: str
    meaning: str
    trigger: Trigger = F(description="invalid_field means one specific field has a bad value; set `field`")
    field: str = F("", description="Field this error is about, for invalid_field, duplicate and no_record; otherwise empty")
    test_value: str = F("", description="Value the spec says produces this error in UAT; otherwise empty")
    page: int


Evidence = Literal["positive_tests", "negative_tests", "masked_logs", "access_code_refresh", "separate_environments", "runbook", "person"]


class ChecklistItem(Base):
    id: str
    area: str
    requirement: str
    evidence: Evidence = F(description="What would prove this item. Use `person` for volumes, IP addresses, contacts, signatures and anything test runs or generated files cannot prove.")
    page: int


class Option(Base):
    label: str
    value: str = F(description="constant: like UAT=T;PROD=L. date_format: strftime format like %d-%m-%Y. note: free text.")


class Question(Base):
    id: str
    field: str = F(description="Field name this is about, or empty")
    kind: Literal["constant", "date_format", "note"] = F(description="constant: the field always takes one value per environment. date_format: which date format the field takes. note: anything else.")
    text: str = F(description="The question, in one plain sentence")
    why: str = F(description="What the spec says and where, in one or two sentences")
    options: list[Option]
    suggested: str = F(description="Value of the option you recommend")
    pages: list[int]


class ApiModel(Base):
    provider: str = ""
    title: str = ""
    version: str = ""
    summary: str = F("", description="One or two plain sentences on what this API does")
    auth: Auth = Auth()
    environments: list[Environment] = []
    endpoints: list[Endpoint] = F([], description="Business endpoints only. The access code endpoint belongs in `auth`.")
    errors: list[ErrorCode] = []
    checklist: list[ChecklistItem] = []
    questions: list[Question] = F([], description="Points where the spec is vague or contradicts itself and a person must decide")

    def error(self, code):
        return next((e for e in self.errors if e.code == code), None)

    def by_trigger(self, trigger):
        return next((e for e in self.errors if e.trigger == trigger), None)

    def problems(self) -> list[str]:
        """Anything that would stop later stages. Names here become Python code, so they are checked strictly."""
        out = [] if self.endpoints else ["no endpoints found"]
        for want in ("UAT", "PROD"):
            if not any(e.name == want for e in self.environments):
                out.append(f"no {want} base URL found")
        ids = [e.id for e in self.endpoints]
        for e in self.endpoints:
            if not re.fullmatch(r"[a-z][a-z0-9_]*", e.id) or ids.count(e.id) > 1 or e.id in RESERVED:
                out.append(f"endpoint id {e.id!r} is not a unique snake_case name")
            if not e.path.startswith("/"):
                out.append(f"endpoint {e.id} has no path")
            out += [f"field name {f.name!r} in {e.id} is not usable" for f in e.fields if not f.name.isidentifier()]
        if self.auth.kind == "access_code" and not (self.auth.code_path and self.auth.code_header):
            out.append("access code auth has no path or header")
        return out


RESERVED = {"call", "auth", "env", "transport", "use_invalid_credentials"}


class Rule(Base):
    """How the client must shape one field before sending it."""
    field: str
    rule: Literal["constant", "date_format", "digits_only", "to_paise", "uppercase"]
    arg: str = ""
    source: str = ""
