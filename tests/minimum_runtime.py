"""Exercise the installed wheel without installing the project or test dependencies."""

import asyncio
import sys
from pathlib import Path

from tenchi import create_app
from tenchi.testing import open_client


async def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/todos"))
    from app.features.todos.contracts import create_todo_contract, get_todo_contract
    from app.features.todos.schemas import CreateTodo, GetTodoParams
    from app.infra.memory_todo_repository import MemoryTodoRepository
    from app.server.context import AppContext
    from app.server.routes import routes

    todos = MemoryTodoRepository()
    app = create_app(routes=routes, context_factory=lambda: AppContext(todos=todos))
    async with open_client(app) as client:
        created = await client.call(
            create_todo_contract, request=CreateTodo(title="smoke")
        )
        fetched = await client.call(
            get_todo_contract, params=GetTodoParams(todo_id=created.id)
        )
        assert fetched == created


if __name__ == "__main__":
    asyncio.run(main())
