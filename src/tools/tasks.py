"""Task read tool."""

from src.tools.registry import ToolSpec, object_schema


def task_tools(store):
    """Return the ``list_tasks`` spec."""

    def list_tasks(args):
        return [
            task
            for task in store.tasks
            if all(task[key] == value for key, value in args.items())
        ]

    text = {"type": "string"}
    return [
        ToolSpec(
            name="list_tasks",
            description=(
                "List tasks. Optional exact-match filters: project, status."
            ),
            input_schema=object_schema({"project": text, "status": text}),
            handler=list_tasks,
        ),
    ]
