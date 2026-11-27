"""``submit_result`` and validation against the handoff contract."""

import collections
import copy
import json

from jsonschema import Draft202012Validator
from referencing import Registry as SchemaRegistry
from referencing import Resource

from src.harness.errors import ConfigError, ResultValidationError
from src.tools.registry import ToolSpec, object_schema

CONTRACT_PATH = "contracts/handoff.schema.json"
_CONTRACT_URI = "urn:capstone:handoffs"
# The contract leaves needs_reply optional, but it is graded.
_EXTRA_REQUIRED = ["needs_reply"]


def load_contract(root):
    """Load the handoff contract."""
    try:
        with open(root / CONTRACT_PATH, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"cannot load {CONTRACT_PATH}: {exc}") from exc


def contract_errors(contract, definition, instance, required=()):
    """Validate ``instance`` against a contract definition by ``$ref``.

    ``required`` adds required fields on top of the definition.
    """
    schema = {"allOf": [{"$ref": f"{_CONTRACT_URI}#/$defs/{definition}"}]}
    if required:
        schema["required"] = list(required)
    resources = SchemaRegistry().with_resource(
        _CONTRACT_URI, Resource.from_contents(contract))
    validator = Draft202012Validator(schema, registry=resources)
    return sorted(
        f"{'/'.join(map(str, error.path)) or '(root)'}: {error.message}"
        for error in validator.iter_errors(instance)
    )


# Fields the harness requires on top of the contract because they are
# graded.
HANDOFF_EXTRAS = {
    "triage_result": tuple(_EXTRA_REQUIRED),
    "brief_result": ("missing_agenda",),
}


def validate_handoff(contract, schema, payload):
    """Return the contract errors for one handoff payload.

    A ``triage_result`` handoff is a list with one result per email.
    """
    extras = HANDOFF_EXTRAS.get(schema, ())
    if schema != "triage_result":
        return contract_errors(contract, schema, payload, extras)
    if not isinstance(payload, list):
        return ["(root): a triage result handoff must be a list"]
    return [
        f"[{index}] {error}"
        for index, item in enumerate(payload)
        for error in contract_errors(contract, schema, item, extras)
    ]


class Submitter:
    """Accept one valid result for a task.

    Subclasses list what is wrong with a submission. Every rejected
    submission counts toward the retry limit in the loop.
    """

    definition = ""
    description = ""

    def __init__(self, contract):
        """Validate against definitions in ``contract``."""
        self._contract = contract
        self.results = None

    def observe(self, tool, output):
        """Note the output of a successful tool call."""

    def _problems(self, args):
        """Return every reason the submission is invalid."""
        raise NotImplementedError

    def _accepted(self, args):
        """Return the value to keep from a valid submission."""
        return args

    def _input_schema(self):
        """Return the API input schema for ``submit_result``."""
        raise NotImplementedError

    def submit(self, args):
        """Store the result or raise ``ResultValidationError``."""
        if self.results is not None:
            raise ResultValidationError("a result was already accepted")
        problems = self._problems(args)
        if problems:
            raise ResultValidationError("; ".join(problems))
        self.results = self._accepted(args)
        return {"accepted": True}

    def tool_spec(self):
        """Return the ``submit_result`` spec."""
        return ToolSpec(
            name="submit_result",
            description=self.description,
            input_schema=self._input_schema(),
            handler=self.submit,
            validates_own_args=True,
        )


def _definition_schema(contract, definition, extra_required=()):
    """Copy a contract definition, in memory, as an input schema.

    The API cannot follow a ``$ref`` into a local file.
    """
    schema = copy.deepcopy(contract["$defs"][definition])
    schema["required"] = schema["required"] + [
        name for name in extra_required if name not in schema["required"]]
    return schema


class ResultSubmitter(Submitter):
    """Accept one complete, valid set of triage results."""

    definition = "triage_result"
    description = (
        "Submit the final triage results, one object per requested "
        "email. This ends the task."
    )

    def __init__(self, contract, requested_ids):
        """Expect exactly one result for each requested id."""
        super().__init__(contract)
        self._requested_ids = tuple(requested_ids)

    def _input_schema(self):
        """Return a list of triage results."""
        item = _definition_schema(
            self._contract, self.definition, _EXTRA_REQUIRED)
        return object_schema(
            {"results": {"type": "array", "items": item}},
            required=["results"])

    def _accepted(self, args):
        """Keep the list of results."""
        return args["results"]

    def _problems(self, args):
        """Return every reason the submission is invalid."""
        if (
            not isinstance(args, dict)
            or set(args) != {"results"}
            or not isinstance(args["results"], list)
        ):
            return ["arguments must be exactly {\"results\": [...]}"]
        problems = []
        ids = []
        for index, item in enumerate(args["results"]):
            errors = contract_errors(
                self._contract, self.definition, item, _EXTRA_REQUIRED)
            problems.extend(f"results[{index}] {text}" for text in errors)
            if isinstance(item, dict) and isinstance(
                    item.get("email_id"), str):
                ids.append(item["email_id"])
        counts = collections.Counter(ids)
        checks = {
            "missing email ids": set(self._requested_ids) - set(counts),
            "unrequested email ids": set(counts) - set(self._requested_ids),
            "duplicate email ids": {
                key for key, count in counts.items() if count > 1},
        }
        problems.extend(
            f"{label}: {', '.join(sorted(found))}"
            for label, found in checks.items() if found
        )
        return problems


class _SavedFileSubmitter(Submitter):
    """Accept a result that points at a file saved during this run."""

    id_field = ""
    path_field = ""
    save_tool = ""
    extra_required = ()

    def __init__(self, contract, requested_id):
        """Expect a result about ``requested_id``."""
        super().__init__(contract)
        self._requested_id = requested_id
        self._saved_paths = set()

    def observe(self, tool, output):
        """Remember each path the save tool returned."""
        if tool == self.save_tool:
            self._saved_paths.add(output[self.path_field])

    def _input_schema(self):
        """Return the contract definition."""
        return _definition_schema(
            self._contract, self.definition, self.extra_required)

    def _problems(self, args):
        """Check the schema, the requested id and the saved path."""
        problems = contract_errors(
            self._contract, self.definition, args, self.extra_required)
        if problems:
            return problems
        if args[self.id_field] != self._requested_id:
            problems.append(
                f"{self.id_field} must be {self._requested_id}")
        if args[self.path_field] not in self._saved_paths:
            problems.append(
                f"{self.path_field} must be a path that {self.save_tool} "
                "returned in this run")
        return problems


class DraftSubmitter(_SavedFileSubmitter):
    """Accept the ``draft_result`` for the requested email."""

    definition = "draft_result"
    description = "Submit the draft result. This ends the task."
    id_field = "email_id"
    path_field = "draft_path"
    save_tool = "save_draft"


class BriefSubmitter(_SavedFileSubmitter):
    """Accept the ``brief_result`` for the requested event.

    ``missing_agenda`` is required because it is graded. Its value is
    not corrected here, so that grading stays meaningful.
    """

    definition = "brief_result"
    description = "Submit the brief result. This ends the task."
    id_field = "event_id"
    path_field = "brief_path"
    save_tool = "save_brief"
    extra_required = ("missing_agenda",)

    def __init__(self, contract, requested_id):
        """Also track which records the agent retrieved."""
        super().__init__(contract, requested_id)
        self._retrieved = set()

    def observe(self, tool, output):
        """Remember saved paths and the ids of retrieved records."""
        super().observe(tool, output)
        records = output if isinstance(output, list) else [output]
        self._retrieved.update(
            record["id"] for record in records
            if isinstance(record, dict) and "id" in record)

    def _problems(self, args):
        """Also reject sources that were never retrieved."""
        problems = super()._problems(args)
        if isinstance(args, dict) and isinstance(args.get("sources"), list):
            unknown = [
                str(source) for source in args["sources"]
                if str(source) not in self._retrieved]
            if unknown:
                problems.append(
                    "sources not retrieved in this run: "
                    + ", ".join(unknown))
        return problems
