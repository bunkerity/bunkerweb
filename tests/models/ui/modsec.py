from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, model_validator

from models.ui.step_base import StepBase


class Probe(BaseModel):
    """One request sent without a session, straight to the service (no browser): ModSecurity answers before the application does."""

    method: Literal["GET", "POST"] = "POST"
    # Path and query string, appended to the base URL as written
    path: str
    # Body, one of: urlencoded fields, a JSON document, or multipart fields. Nothing sends no body
    form: Optional[Dict[str, str]] = None
    json_body: Optional[Any] = None
    multipart: Optional[Dict[str, str]] = None
    # Request headers that replace the client's defaults, for instance the content type of a form body
    headers: Dict[str, str] = {}
    # Expected outcome. `blocked` needs a 403 and every rule id of `expect` in the log; `passed` needs any other status and no
    # ModSecurity match of the service at all (the application then answers with its login redirect)
    outcome: Literal["blocked", "passed"]
    expect: List[str] = []


class Modsec(StepBase):
    """Reads the ModSecurity matches BunkerWeb logged for one service, lifts the bans the run caused, or sends probe requests.

    Exactly one of `mark`, `since`, `unban` or `send` is set.
    """

    type: Literal["modsec"] = "modsec"
    # Save the current instant under this key; a later `since` step reads the logs from there
    mark: Optional[str] = None
    # Scan the BunkerWeb log lines written since the instant saved under this key
    since: Optional[str] = None
    # Only the lines of this service count (matched against the `hostname`/`server` fields of the log line)
    host: str = "www.example.com"
    # Rule ids of tracked false positives. Any other rule id in the window fails the step; a listed id
    # that did not fire is only reported, so a fix does not turn the spec red but is visible
    known: List[str] = []
    # Positive control: at least this many matches are required (0 means no match may exist outside `known`)
    min_matches: int = 0
    # With `min_matches`: rule ids that must all appear among the matches (a control proves which rule blocks)
    expect: List[str] = []
    # Lift every ban `bwcli bans` lists. Three bad-behaviour 403s in a burst ban the client address
    unban: bool = False
    # Probe requests, sent in order. Each one checks its own outcome and lifts the ban a 403 may cause
    send: List[Probe] = []

    @model_validator(mode="after")
    def check_fields(self):
        if sum(bool(value) for value in (self.mark, self.since, self.unban, self.send)) != 1:
            raise ValueError("exactly one of mark, since, unban or send must be set")
        return self


__all__ = ("Modsec", "Probe")
