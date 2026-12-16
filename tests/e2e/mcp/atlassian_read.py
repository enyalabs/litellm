from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from mcp_native_read import ToolRequest
from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from mcp.types import CallToolResult

_CLOUD_ID: Final = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_API_ISSUE_URL: Final = re.compile(r"https://api\.atlassian\.com/ex/jira/(?P<cloud_id>[^/]+)/rest/api/3/issue/[^/]+")


@dataclass(frozen=True, slots=True, repr=False)
class Atlassian:
    cloud_id: str
    issue_key: str
    marker: str

    def __post_init__(self) -> None:
        if not _CLOUD_ID.fullmatch(self.cloud_id):
            raise ValueError("expected a lowercase Atlassian cloud ID")
        if not self.issue_key.strip() or not self.marker.strip():
            raise ValueError("expected a Jira issue key and summary marker")
        if self.marker in self.cloud_id or self.marker in self.issue_key:
            raise ValueError("Jira summary marker must be independent of the request")

    def issue_request(self) -> ToolRequest:
        return ToolRequest(
            "getJiraIssue", {"cloudId": self.cloud_id, "issueIdOrKey": self.issue_key}, strict_result=True
        )


@dataclass(frozen=True, slots=True, repr=False)
class Issue:
    key: str
    summary: str
    cloud_id: str

    def is_from(self, cloud_id: str) -> bool:
        return self.cloud_id == cloud_id


class _IssueFields(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, hide_input_in_errors=True)
    summary: str = Field(min_length=1, repr=False)


class _IssueBody(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, hide_input_in_errors=True)
    key: str = Field(min_length=1, repr=False)
    fields: _IssueFields = Field(repr=False)
    self_url: str = Field(alias="self", repr=False)


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields: Final = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate Jira field")
    return fields


def _self_cloud_id(url: str) -> str:
    match: Final = _API_ISSUE_URL.fullmatch(url)
    if match is None:
        raise ValueError("invalid Jira issue URL")
    return match["cloud_id"]


def parse_atlassian_issue(result: CallToolResult) -> Issue:
    from mcp.types import TextContent

    structured: Final[object] = result.model_dump(include={"structured_content"}).get("structured_content")
    if (
        result.is_error
        or result.result_type != "complete"
        or len(result.content) != 1
        or not isinstance(result.content[0], TextContent)
        or structured is not None
    ):
        raise ValueError("expected one completed Jira text result")
    issue: Final = _IssueBody.model_validate(json.loads(result.content[0].text, object_pairs_hook=_unique_fields))
    return Issue(issue.key, issue.fields.summary, _self_cloud_id(issue.self_url))
