"""Load one skill in the Agent Skills format.

Format rules: https://agentskills.io/specification. The course also
asks each description to say "Use when ...". Only the requested skill's
file is opened.
"""

import hashlib
import re
from dataclasses import dataclass

import yaml

from src.harness.config import UniqueKeyLoader
from src.harness.errors import ConfigError

SKILL_FILE = "SKILL.md"
# Limits set by the Agent Skills specification.
MAX_NAME_CHARS = 64
MAX_DESCRIPTION_CHARS = 1024
_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_DOCUMENT = re.compile(r"---\n(.*?)\n---\n(.*)", re.DOTALL)


@dataclass(frozen=True)
class Skill:
    """A loaded skill; ``body`` excludes the frontmatter."""

    name: str
    description: str
    body: str
    path: str
    sha256: str


def _parse(text, label):
    """Split a skill file into its frontmatter and body."""
    match = _DOCUMENT.fullmatch(text)
    if match is None:
        raise ConfigError(f"{label} needs YAML frontmatter between ---")
    try:
        metadata = yaml.load(match.group(1), Loader=UniqueKeyLoader)
    except yaml.YAMLError as exc:
        raise ConfigError(f"{label} has invalid frontmatter: {exc}") from exc
    if not isinstance(metadata, dict):
        raise ConfigError(f"{label} frontmatter must be a mapping")
    return metadata, match.group(2).strip()


def _check_name(name, folder, label):
    """Check the ``name`` field."""
    if not (
        isinstance(name, str)
        and len(name) <= MAX_NAME_CHARS
        and _NAME.fullmatch(name)
    ):
        raise ConfigError(f"{label} has an invalid name: {name!r}")
    if name != folder:
        raise ConfigError(f"{label} name must match its folder: {folder}")


def _check_description(description, label):
    """Check the ``description`` field."""
    if not (
        isinstance(description, str)
        and 0 < len(description.strip())
        and len(description) <= MAX_DESCRIPTION_CHARS
    ):
        raise ConfigError(
            f"{label} needs a description of 1 to "
            f"{MAX_DESCRIPTION_CHARS} characters")
    if "Use when" not in description:
        raise ConfigError(f"{label} description must say 'Use when'")


def load_skill(config, name):
    """Return the validated skill called ``name``."""
    path = config.skills_dir / name / SKILL_FILE
    label = f"skill {name}"
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"cannot load {label}: {exc}") from exc
    metadata, body = _parse(text, label)
    _check_name(metadata.get("name"), name, label)
    _check_description(metadata.get("description"), label)
    if not body:
        raise ConfigError(f"{label} has no instructions")
    return Skill(
        name=name,
        description=metadata["description"],
        body=body,
        path=path.relative_to(config.root).as_posix(),
        sha256=hashlib.sha256(raw).hexdigest(),
    )
