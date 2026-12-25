from functools import cache

from .settings import settings


def is_on() -> bool:
    return bool(settings.langfuse_public_key and settings.langfuse_secret_key.get_secret_value())


@cache
def _langfuse():
    if not is_on():
        return None
    from langfuse import Langfuse

    return Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key.get_secret_value(),
        base_url=settings.langfuse_base_url,
    )


def start(row, instructions: str, text: str):
    if not (langfuse := _langfuse()):
        return None
    from langfuse import propagate_attributes

    said = [{"role": "system", "content": instructions}, {"role": "user", "content": text}]
    with propagate_attributes(session_id=row.meeting_id or "evals"):
        return langfuse.start_observation(name=row.job, as_type="generation", model=row.model, input=said)


def finish(trace, row, output: str | None) -> None:
    if not trace:
        return
    read, new = row.cached_tokens or 0, row.input_tokens or 0
    trace.update(
        output=output,
        usage_details={"input": new - read, "input_cached_tokens": read, "output": row.output_tokens or 0},
        cost_details={"total": row.usd or 0},
        level="ERROR" if row.error else "DEFAULT",
        status_message=row.error,
    )
    trace.end()
