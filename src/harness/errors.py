"""Typed harness errors.

Class names end in ``Error`` as PEP 8 asks. The ``code`` string is what
is logged and shown to the model, and keeps the names from the M1 plan.
"""


class HarnessError(Exception):
    """Base error carrying a stable code and a readable message."""

    def __init__(self, code, message):
        """Store the error code and message."""
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class ConfigError(HarnessError):
    """Settings, pricing, contract or profile input is invalid."""

    def __init__(self, message):
        """Create a configuration error."""
        super().__init__("ConfigError", message)


class _CodedError(HarnessError):
    """Error whose code is fixed by its class."""

    error_code = ""

    def __init__(self, message):
        """Create the error with the class's code."""
        super().__init__(self.error_code, message)


class ToolError(_CodedError):
    """Error returned to the model as a failed tool result."""


class ToolNotFoundError(ToolError):
    """The model called a tool that does not exist."""

    error_code = "ToolNotFound"


class ToolArgumentError(ToolError):
    """The tool arguments are invalid."""

    error_code = "ToolArgumentError"


class ToolExecutionError(ToolError):
    """The tool handler failed."""

    error_code = "ToolExecutionError"


class PermissionDeniedError(ToolError):
    """The permission gate rejected the call."""

    error_code = "PermissionDenied"


class ResultValidationError(ToolError):
    """A submitted result failed validation.

    It is returned to the model until the retries are used up, after
    which the loop raises it and the run ends.
    """

    error_code = "ResultValidationError"


class RunError(_CodedError):
    """Error that ends the run."""


class StepLimitExceededError(RunError):
    """The step cap was reached."""

    error_code = "StepLimitExceeded"


class BudgetExceededError(RunError):
    """The token or cost budget was reached."""

    error_code = "BudgetExceeded"


class OutputTruncatedError(RunError):
    """The model hit the per-call output cap."""

    error_code = "OutputTruncated"


class NoResultSubmittedError(RunError):
    """The model ended its turn without submitting a result."""

    error_code = "NoResultSubmitted"


class ModelCallError(RunError):
    """The model request failed or returned something unusable."""

    error_code = "ModelCallError"


class ModelRefusalError(RunError):
    """A safety classifier declined the request."""

    error_code = "ModelRefusal"
