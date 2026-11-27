"""``save_brief``: write a meeting brief under ``runs/briefs/``."""

from src.harness.gate import resolve_within
from src.tools.drafts import write_markdown
from src.tools.fixtures import find_by_id
from src.tools.registry import ToolSpec, object_schema

BRIEFS_DIR = "runs/briefs"


def brief_tools(config, store, run_id):
    """Return the ``save_brief`` spec."""

    def target(args):
        return f"{BRIEFS_DIR}/{args['event_id']}.md"

    def save_brief(args):
        relative_path = target(args)
        resolve_within(config.root, BRIEFS_DIR, relative_path)
        event = find_by_id(store.events, args["event_id"], "event")
        front_matter = {"event_id": event["id"], "run_id": run_id}
        write_markdown(
            config.root, BRIEFS_DIR, relative_path, front_matter,
            args["body"])
        return {"brief_path": relative_path}

    text = {"type": "string"}
    return [
        ToolSpec(
            name="save_brief",
            description="Save a meeting brief for one calendar event.",
            input_schema=object_schema(
                {"event_id": text, "body": text},
                required=["event_id", "body"]),
            handler=save_brief,
            access="write",
            write_dir=BRIEFS_DIR,
            write_target=target,
        ),
    ]
