"""Permission gate that every tool call passes through.

Every refused call is logged as a ``denial``, including a call to a tool
that does not exist.
"""

from pathlib import Path

from src.harness.errors import PermissionDeniedError, ToolNotFoundError


def resolve_within(root, allowed_dir, target):
    """Return ``target`` if it is a file path in ``allowed_dir``.

    Rejects ``..`` and absolute-path escapes, symlinked targets and an
    allowed directory that is reached through a symlink.
    """
    root = Path(root).resolve()
    expected_dir = root / allowed_dir
    target = root / target
    if (
        expected_dir.resolve() != expected_dir
        or target.is_symlink()
        or target.resolve().parent != expected_dir
    ):
        raise PermissionDeniedError(
            f"writes are allowed only directly inside {allowed_dir}/")
    return target.resolve()


class Gate:
    """Allow only exposed tools, writing only to permitted paths."""

    def __init__(self, config, registry, exposure, logger, scopes=None):
        """Set the policy; ``exposure`` maps agents to tool names.

        ``scopes`` maps an agent to ``{tool: (argument, values)}``,
        the only values its handoff allows for that argument.
        """
        self._scopes = scopes or {}
        self._config = config
        self._registry = registry
        self._exposure = exposure
        self._logger = logger

    def _log_denial(self, agent, tool, args, reason):
        """Record one refused call."""
        self._logger.log(
            "denial", agent=agent, tool=tool, arguments=args, reason=reason)

    def _deny(self, agent, tool, args, reason):
        """Log a denial and raise the typed error."""
        self._log_denial(agent, tool, args, reason)
        raise PermissionDeniedError(reason)

    def check(self, agent, tool, args):
        """Raise unless ``agent`` may call ``tool`` with ``args``."""
        if tool in self._config.forbidden_actions:
            self._deny(agent, tool, args, f"{tool} is a forbidden action")
        spec = self._registry.get(tool)
        if spec is None:
            reason = f"no tool named {tool}"
            self._log_denial(agent, tool, args, reason)
            raise ToolNotFoundError(reason)
        if tool not in self._exposure.get(agent, ()):
            self._deny(
                agent, tool, args, f"{tool} is not exposed to {agent}")
        self._registry.validate_args(spec, args)
        limit = self._scopes.get(agent, {}).get(tool)
        if limit is not None and args.get(limit[0]) not in limit[1]:
            allowed = ", ".join(sorted(limit[1])) or "nothing"
            self._deny(
                agent, tool, args,
                f"outside the handoff: {tool} is limited to "
                f"{limit[0]}: {allowed}")
        if spec.access != "write":
            return
        target = spec.write_target(args)
        # Policy allows a whole folder or one exact file.
        if (
            spec.write_dir not in self._config.allowed_write_dirs
            and target not in self._config.allowed_write_files
        ):
            self._deny(
                agent, tool, args,
                f"{spec.write_dir} is not an allowed write directory")
        try:
            resolve_within(self._config.root, spec.write_dir, target)
        except PermissionDeniedError as exc:
            self._deny(agent, tool, args, exc.message)
