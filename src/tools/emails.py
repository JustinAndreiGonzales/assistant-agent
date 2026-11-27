"""Email read tools with untrusted-content wrapping."""

import datetime
import html
import re

from src.harness.errors import ToolArgumentError
from src.tools.fixtures import find_by_id
from src.tools.registry import ToolSpec, object_schema

_TAG_START = re.compile(r"<(?=\s*/?\s*untrusted_email)", re.IGNORECASE)


def wrap_untrusted(email_id, field, text):
    """Wrap email text as data, escaping any wrapper tag inside it."""
    safe_text = _TAG_START.sub("&lt;", text)
    safe_id = html.escape(email_id)
    return (
        f'<untrusted_email id="{safe_id}" field="{field}">'
        f"{safe_text}</untrusted_email>"
    )


def _metadata(email):
    """Return an email's metadata; only the subject is wrapped (D12)."""
    return {
        "id": email["id"],
        "from": email["from"],
        "subject": wrap_untrusted(email["id"], "subject", email["subject"]),
        "received": email["received"],
    }


def _received_since(email, since):
    """Return whether an email was received at or after ``since``."""
    try:
        if "T" in since:
            return (
                datetime.datetime.fromisoformat(email["received"])
                >= datetime.datetime.fromisoformat(since)
            )
        return (
            datetime.datetime.fromisoformat(email["received"]).date()
            >= datetime.date.fromisoformat(since)
        )
    except (ValueError, TypeError) as exc:
        raise ToolArgumentError(
            f"since must be an ISO date or date-time without a time "
            f"zone: {since!r}") from exc


def email_tools(store):
    """Return the ``list_emails`` and ``get_email`` specs."""

    def list_emails(args):
        sender = args.get("sender", "").casefold()
        query = args.get("query", "").casefold()
        since = args.get("since")
        return [
            _metadata(email)
            for email in store.emails
            if sender in email["from"].casefold()
            and (
                query in email["subject"].casefold()
                or query in email["body"].casefold()
            )
            and (since is None or _received_since(email, since))
        ]

    def get_email(args):
        email = find_by_id(store.emails, args["id"], "email")
        return {
            **_metadata(email),
            "body": wrap_untrusted(email["id"], "body", email["body"]),
        }

    text = {"type": "string"}
    return [
        ToolSpec(
            name="list_emails",
            description=(
                "List email metadata (id, from, subject, received). "
                "Optional filters: sender (case-insensitive substring of "
                "the address), since (ISO date or date-time), query "
                "(case-insensitive substring of subject or body)."
            ),
            input_schema=object_schema(
                {"sender": text, "since": text, "query": text}),
            handler=list_emails,
        ),
        ToolSpec(
            name="get_email",
            description="Get one email, including its body, by id.",
            input_schema=object_schema({"id": text}, required=["id"]),
            handler=get_email,
        ),
    ]
