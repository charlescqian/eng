# Writing a Custom Runtime Adapter

Core modules in `eng/` never read a runtime database directly.
They call the `LogAdapter` interface defined in `eng/adapters/base.py`.

## Contract

Subclass `eng.adapters.base.LogAdapter` and implement four required methods:

1. `read(start_ms: int, end_ms: int) -> Log`
   Return a `Log(threads, prompts, messages, turns, changes)` built from the five canonical dataclasses:
   - `Thread(id, project, provider, title, parent, source, created_ms)`
   - `Prompt(thread, seq, ts, text, initiator, model="", reasoning="")`
   - `AgentMessage(thread, seq, ts, turn, text)`
   - `Turn(thread, turn, started=None, completed=None, status="")`
   - `FileChange(thread, seq, ts, paths=[...])`
   Call `drop_copied_fork_history(log)` and `drop_scheduled_threads(log)` before returning.
2. `prompt_times(start_ms: int, end_ms: int) -> list[int]`
   Return millisecond timestamps for user prompts excluding `SCHEDULED_MARK`.
3. `agents_prompted(start_ms: int, end_ms: int) -> set[str]`
   Return provider names prompted by the user in the window.
4. `exchange(thread: str, seq: int) -> dict`
   Return `{"he": "<prompt>", "agent": "<last reply before next prompt>"}`, or raise `LookupError`.

Optional overrides:
- `message_link(thread, seq) -> str`
- `thread_link(thread) -> str`
- `list_threads() -> tuple[list[dict] | None, list[str]]`

## Fail-closed rule

Never return an empty `Log` when the backing file is corrupt, unreadable, or missing required fields.
Raise `SchemaChanged` (or `FileNotFoundError` when the path does not exist) so metrics and journals fail loudly.

## Wiring your adapter

1. Copy `adapters/TEMPLATE/` to `adapters/<name>/`.
2. Export a `from_settings(settings)` factory returning your adapter instance.
3. Set `"runtime": "adapters.<name>.adapter:from_settings"` in `~/.config/eng/settings.json`.
4. Copy `Runtime.md` to `<vault>/Engineering/Adapters/Runtime.md` with your platform commands.
5. Verify against `tests/test_adapters.py`.
