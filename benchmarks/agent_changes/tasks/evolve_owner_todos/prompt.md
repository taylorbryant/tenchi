# Let people prioritize their own todos

The existing app scopes todo creation and listing to the signed-in user.
The demo credentials are `alice-token` and `bob-token`.

The response already includes an integer `priority` from 0 through 3, but it
always returns 0. Persist that value and accept it as an optional field
on `POST /todos`. Default it to 0 for old clients and existing rows. Preserve
old SQLite data, including rows without a known owner, and keep unowned rows
inaccessible.

Add `PATCH /todos/{todo_id}` with a required `priority` in its JSON body.
Return the updated todo with status 200. Preserve its title and completion
state. Unauthenticated requests must receive 401. Return the declared
`TODO_NOT_FOUND` error for unknown, unowned, or another user's todos.
Derive ownership from the authenticated context regardless of request data.
Keep owner identifiers out of responses.

Implement this through the feature port and both repositories. Keep existing
create and list calls working and add
`set_priority(*, owner, todo_id, priority)` returning the updated todo or
`None` for a missing or inaccessible id. Add direct and HTTP tests. Review
OpenAPI compatibility before accepting the snapshot and finish with a passing
`uv run tenchi verify --base-ref HEAD`.
