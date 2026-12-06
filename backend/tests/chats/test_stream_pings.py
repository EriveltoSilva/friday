"""Long silences in an answer (a whole page written as one tool call) get pings, so no
proxy closes the stream; the browser leaving still stops the answer."""

import asyncio

from src.chats.routes import PING, sse, with_pings


async def test_pings_while_the_answer_is_silent():
    async def answer():
        yield {"type": "delta", "text": "Vou fazer a página."}
        await asyncio.sleep(0.25)  # the model writes index.html in a tool call
        yield {"type": "done"}

    got = [chunk async for chunk in with_pings(answer(), every=0.05)]
    assert got[0] == sse({"type": "delta", "text": "Vou fazer a página."})
    assert got[-1] == sse({"type": "done"})
    assert got.count(PING) >= 3 and set(got[1:-1]) == {PING}


async def test_the_browser_leaving_stops_the_answer():
    stopped = asyncio.Event()

    async def answer():
        try:
            yield {"type": "delta", "text": "a"}
            await asyncio.sleep(10)
            yield {"type": "done"}
        except asyncio.CancelledError:
            stopped.set()
            raise

    stream = with_pings(answer(), every=0.05)
    assert await anext(stream) == sse({"type": "delta", "text": "a"})
    assert await anext(stream) == PING
    await stream.aclose()  # what Starlette does when the client disconnects
    assert stopped.is_set()
