"""Tool registry: name, schema, handler and access for each tool."""

from collections.abc import Callable
from dataclasses import dataclass

from jsonschema import Draft202012Validator

from src.harness.errors import ToolArgumentError


@dataclass(frozen=True)
class ToolSpec:
    """One tool definition."""

    name: str
    description: str
    input_schema: dict
    handler: Callable
    access: str = "read"
    write_dir: str | None = None
    write_target: Callable | None = None
    validates_own_args: bool = False


def object_schema(properties, required=()):
    """Return a closed JSON object schema."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


class Registry:
    """Hold tool specs and validate arguments."""

    def __init__(self, specs):
        """Index the specs by name."""
        self._specs = {}
        for spec in specs:
            if spec.access not in ("read", "write"):
                raise ValueError(f"bad access for {spec.name}")
            if spec.access == "write" and not (
                    spec.write_dir and spec.write_target):
                raise ValueError(f"{spec.name} needs a write target")
            if spec.name in self._specs:
                raise ValueError(f"duplicate tool: {spec.name}")
            self._specs[spec.name] = spec

    def get(self, name):
        """Return the spec for ``name``, or ``None``."""
        return self._specs.get(name)

    def names(self):
        """Return all registered tool names."""
        return tuple(self._specs)

    def validate_args(self, spec, args):
        """Check ``args`` against the schema before the handler runs.

        ``submit_result`` validates inside its handler so that every
        bad submission counts toward the retry limit.
        """
        if spec.validates_own_args:
            return
        errors = sorted(
            error.message
            for error in Draft202012Validator(spec.input_schema)
            .iter_errors(args)
        )
        if errors:
            raise ToolArgumentError("; ".join(errors))

    def api_tools(self, exposed):
        """Return API tool definitions for the exposed tools.

        The order follows registration so requests are reproducible.
        """
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "input_schema": spec.input_schema,
            }
            for spec in self._specs.values()
            if spec.name in exposed
        ]
