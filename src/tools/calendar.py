"""Calendar read tools. There are no calendar write tools."""

import datetime

from src.harness.errors import ToolArgumentError
from src.tools.fixtures import find_by_id
from src.tools.registry import ToolSpec, object_schema


def _parse_date(value, name):
    """Parse an ISO date argument."""
    try:
        return datetime.date.fromisoformat(value)
    except ValueError as exc:
        raise ToolArgumentError(
            f"{name} must be an ISO date: {value!r}") from exc


def calendar_tools(store):
    """Return the ``list_events`` and ``get_event`` specs."""

    def list_events(args):
        first = args.get("from")
        last = args.get("to")
        first = None if first is None else _parse_date(first, "from")
        last = None if last is None else _parse_date(last, "to")
        attendee = args.get("attendee", "").casefold()
        matches = []
        for event in store.events:
            day = datetime.datetime.fromisoformat(event["start"]).date()
            if first is not None and day < first:
                continue
            if last is not None and day > last:
                continue
            if any(attendee in name.casefold()
                   for name in event["attendees"]):
                matches.append(event)
        return matches

    def get_event(args):
        return find_by_id(store.events, args["id"], "event")

    text = {"type": "string"}
    return [
        ToolSpec(
            name="list_events",
            description=(
                "List calendar events. Optional filters: from and to "
                "(inclusive ISO dates), attendee (substring)."
            ),
            input_schema=object_schema(
                {"from": text, "to": text, "attendee": text}),
            handler=list_events,
        ),
        ToolSpec(
            name="get_event",
            description="Get one calendar event by id.",
            input_schema=object_schema({"id": text}, required=["id"]),
            handler=get_event,
        ),
    ]
