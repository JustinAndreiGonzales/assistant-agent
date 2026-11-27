"""Where the held-out tasks are, and the record of every use.

Only the files listed in ``tests/source_checks.py`` may use this
module. The harness itself never reads the held-out path. Nothing here
prints or returns anything for a prompt, a skill or ``meta/``.
"""

import yaml

from src.harness.config import SETTINGS_PATH, UniqueKeyLoader
from src.harness.errors import ConfigError


def heldout_path(config):
    """Return the held-out task file named in the settings."""
    text = (config.root / SETTINGS_PATH).read_text(encoding="utf-8")
    try:
        relative = yaml.load(
            text, Loader=UniqueKeyLoader)["paths"]["heldout_tasks"]
    except (KeyError, TypeError) as exc:
        raise ConfigError("missing required key: paths.heldout_tasks") from exc
    return config.root / relative
