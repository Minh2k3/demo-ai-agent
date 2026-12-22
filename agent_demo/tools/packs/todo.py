"""Tool pack for TodoWorld (SQLite todos + markdown summary export)."""
from ...world.todo import TodoWorld


def register_todo_tools(registry, world: TodoWorld) -> None:
    """Đăng ký 5 tool thao tác với TodoWorld vào ToolRegistry."""

    def add_todo(title: str, due: str = "") -> str:
        """Add a new task to the TODO list.

        Args:
            title: task title
            due: optional due date in YYYY-MM-DD format
        """
        return world.add_todo(title, due)

    def list_todos(filter: str = "all") -> str:
        """List existing TODO tasks.

        Args:
            filter: one of 'all', 'open', 'done', or 'overdue'
        """
        return world.list_todos(filter)

    def update_todo(todo_id: int, title: str = "", due: str = "", status: str = "") -> str:
        """Update the title, due date, or status of a task by ID.

        Args:
            todo_id: numeric ID of the task to update
            title: new title (leave empty to keep current)
            due: new due date in YYYY-MM-DD format (leave empty to keep current)
            status: new status 'open' or 'done' (leave empty to keep current)
        """
        return world.update_todo(todo_id, title, due, status)

    def delete_todo(todo_id: int) -> str:
        """Delete a TODO task by ID.

        Args:
            todo_id: numeric ID of the task to delete
        """
        return world.delete_todo(todo_id)

    def export_summary(filename: str, content: str) -> str:
        """Export markdown summary content to a .md file inside ./out/.

        Args:
            filename: simple filename, e.g. 'summary.md' (no directory path)
            content: markdown content to write
        """
        return world.export_summary(filename, content)

    for fn in (add_todo, list_todos, update_todo, delete_todo, export_summary):
        registry.register(fn, tier=1, category="todo")
