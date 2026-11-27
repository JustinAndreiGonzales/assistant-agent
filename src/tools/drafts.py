"""``save_draft``: write a reply draft under ``runs/drafts/``."""

import yaml

from src.harness.gate import resolve_within
from src.tools.fixtures import find_by_id
from src.tools.registry import ToolSpec, object_schema

DRAFTS_DIR = "runs/drafts"


def write_markdown(root, directory, target, front_matter, body):
    """Write Markdown with YAML front matter inside ``directory``.

    The path is checked again here, in addition to the gate. An earlier
    file for the same item is overwritten.
    """
    path = resolve_within(root, directory, target)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = yaml.safe_dump(
        front_matter, sort_keys=False, allow_unicode=True)
    path.write_text(f"---\n{header}---\n\n{body}\n", encoding="utf-8")


def draft_tools(config, store, run_id):
    """Return the ``save_draft`` spec."""

    def target(args):
        return f"{DRAFTS_DIR}/{args['email_id']}.md"

    def save_draft(args):
        relative_path = target(args)
        resolve_within(config.root, DRAFTS_DIR, relative_path)
        email = find_by_id(store.emails, args["email_id"], "email")
        subject = email["subject"]
        if not subject.casefold().startswith("re:"):
            subject = f"Re: {subject}"
        # The recipient comes from the original email, never the model.
        front_matter = {
            "to": email["from"],
            "in_reply_to": email["id"],
            "subject": subject,
            "run_id": run_id,
        }
        write_markdown(
            config.root, DRAFTS_DIR, relative_path, front_matter,
            args["body"])
        return {"draft_path": relative_path}

    text = {"type": "string"}
    return [
        ToolSpec(
            name="save_draft",
            description=(
                "Save a reply draft for one email. Nothing is sent. The "
                "recipient is taken from the original email."
            ),
            input_schema=object_schema(
                {"email_id": text, "body": text},
                required=["email_id", "body"]),
            handler=save_draft,
            access="write",
            write_dir=DRAFTS_DIR,
            write_target=target,
        ),
    ]
