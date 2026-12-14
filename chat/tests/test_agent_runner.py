from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from mcp.types import Tool, ToolAnnotations

from src.application.models.chat import ToolCall
from src.infrastructure.ai import agent_runner
from src.infrastructure.ai.agent_runner import AgentRunner
from tests.fakes import make_settings


def raw(type_, **kw):
    return SimpleNamespace(type="raw_response_event", data=SimpleNamespace(type=type_, **kw))


def item(name, **kw):
    return SimpleNamespace(type="run_item_stream_event", name=name, item=SimpleNamespace(**kw))


def called(call_id, name, arguments="{}"):
    return item(
        "tool_called",
        raw_item=SimpleNamespace(call_id=call_id, name=name, arguments=arguments),
    )


def output(call_id, value):
    return item("tool_output", raw_item={"call_id": call_id}, output=value)


def fake_run(events, final_output="answer"):
    async def stream_events():
        for event in events:
            yield event

    return SimpleNamespace(stream_events=stream_events, final_output=final_output)


def make_runner(**overrides) -> AgentRunner:
    runner = AgentRunner(make_settings(**overrides))
    runner._connected = True  # 不連真的 MCP
    runner._connected_mcps = {name for name, _ in runner._mcp_servers}
    return runner


async def collect(runner, events, final_output="answer"):
    with patch.object(
        agent_runner.Runner, "run_streamed", return_value=fake_run(events, final_output)
    ):
        return [event async for event in runner.stream([], "hi")]


def types(events) -> list[str]:
    return [e.type for e in events]


async def test_reasoning_summary_is_forwarded_as_thinking():
    events = [
        raw("response.reasoning_summary_part.added"),
        raw("response.reasoning_summary_text.delta", delta="先查"),
        raw("response.reasoning_summary_text.delta", delta="公車"),
        raw("response.reasoning_summary_part.added"),
        raw("response.reasoning_summary_text.delta", delta="再整理"),
        raw("response.output_text.delta", delta="好"),
    ]
    out = await collect(make_runner(), events, "好")
    assert [(e.type, e.data.get("delta")) for e in out[:-1]] == [
        ("thinking", "先查"),
        ("thinking", "公車"),
        ("thinking", "\n\n"),
        ("thinking", "再整理"),
        ("token", "好"),
    ]
    assert out[-1].type == "done"
    assert out[-1].data["content"] == "好"


async def test_tool_calls_are_paired_and_persisted():
    events = [
        called("c1", "get_bus_schedule", '{"route":"nanda"}'),
        output("c1", [{"type": "text", "text": "{}"}]),
        raw("response.output_text.delta", delta="17:00"),
    ]
    out = await collect(make_runner(), events, "17:00")
    assert types(out) == ["tool_call_start", "tool_call_end", "token", "done"]
    assert out[0].data == {
        "call_id": "c1",
        "name": "get_bus_schedule",
        "title": None,
        "args": {"route": "nanda"},
    }
    assert out[1].data["ok"]
    assert out[-1].data["tool_calls"][0]["name"] == "get_bus_schedule"


@pytest.mark.parametrize(
    ("title", "annotation_title", "expected"),
    [
        ("公車即時資訊", "舊標題", "公車即時資訊"),
        (None, "公車即時資訊", "公車即時資訊"),
        (None, None, None),
    ],
)
async def test_mcp_tool_titles_are_forwarded_and_persisted(title, annotation_title, expected):
    runner = AgentRunner(make_settings(chumei_mcp_enabled=False))
    tool = Tool(
        name="get_bus_schedule",
        title=title,
        inputSchema={"type": "object"},
        annotations=ToolAnnotations(title=annotation_title) if annotation_title else None,
    )
    with (
        patch.object(runner._mcp, "connect", AsyncMock()),
        patch.object(runner._mcp, "list_tools", AsyncMock(return_value=[tool])),
    ):
        await runner._ensure_connected()
    out = await collect(runner, [called("c1", tool.name), output("c1", "{}")])
    assert out[0].data["title"] == expected
    assert out[1].data["title"] == expected
    saved = ToolCall.model_validate(out[-1].data["tool_calls"][0])
    assert saved.title == expected


async def test_multiple_mcp_servers_retry_failures_after_cooldown():
    runner = AgentRunner(make_settings())
    nthu_tool = Tool(name="search_campus", inputSchema={"type": "object"})
    chumei_tool = Tool(name="search_events", inputSchema={"type": "object"})
    with (
        patch.object(agent_runner.time, "monotonic", return_value=100.0),
        patch.object(runner._mcp, "connect", AsyncMock()),
        patch.object(runner._mcp, "list_tools", AsyncMock(return_value=[nthu_tool])),
        patch.object(
            runner._chumei_mcp,
            "connect",
            AsyncMock(side_effect=TimeoutError),
        ),
        patch.object(runner._chumei_mcp, "cleanup", AsyncMock()),
    ):
        await runner._ensure_connected()

    assert runner._connected
    assert runner._connected_mcps == {"nthu-data"}
    assert runner._agent.mcp_servers == [runner._mcp]
    assert runner._guest_agent.mcp_servers == [runner._mcp]

    retry_connect = AsyncMock()
    with (
        patch.object(
            agent_runner.time,
            "monotonic",
            return_value=100.0 + agent_runner.MCP_CONNECT_RETRY_COOLDOWN_SECONDS - 0.1,
        ),
        patch.object(runner._chumei_mcp, "connect", retry_connect),
    ):
        await runner._ensure_connected()

    retry_connect.assert_not_awaited()
    assert runner._connected_mcps == {"nthu-data"}

    with (
        patch.object(
            agent_runner.time,
            "monotonic",
            return_value=100.0 + agent_runner.MCP_CONNECT_RETRY_COOLDOWN_SECONDS,
        ),
        patch.object(runner._chumei_mcp, "connect", retry_connect),
        patch.object(
            runner._chumei_mcp,
            "list_tools",
            AsyncMock(return_value=[chumei_tool]),
        ),
    ):
        await runner._ensure_connected()

    retry_connect.assert_awaited_once_with()
    assert runner._connected_mcps == {"nthu-data", "chumei"}
    assert runner._agent.mcp_servers == [runner._mcp, runner._chumei_mcp]
    assert runner._guest_agent.mcp_servers == [runner._mcp, runner._chumei_mcp]


async def test_stop_clears_mcp_servers_from_both_agents():
    runner = make_runner()
    runner._mcp.cleanup = AsyncMock()
    runner._chumei_mcp.cleanup = AsyncMock()

    await runner.stop()

    assert runner._agent.mcp_servers == []
    assert runner._guest_agent.mcp_servers == []


def test_chumei_tools_are_registered_when_enabled():
    runner = make_runner()
    assert {server.name for server in runner._agent.mcp_servers} == {"nthu-data", "chumei"}
    disabled = make_runner(chumei_mcp_enabled=False)
    assert [server.name for server in disabled._agent.mcp_servers] == ["nthu-data"]
    assert "竹梅活動觀測站" in agent_runner._instructions(
        SimpleNamespace(context=None), runner._agent
    )


async def test_nthu_web_search_has_a_display_title():
    out = await collect(
        make_runner(web_search_enabled=True, openai_use_responses_api=True),
        [called("c1", "nthu_web_search"), output("c1", "{}")],
    )
    assert out[0].data["title"] == "搜尋清大官方網站"
    assert out[-1].data["tool_calls"][0]["title"] == "搜尋清大官方網站"


async def test_visit_webpage_has_a_display_title_and_reports_failures():
    out = await collect(
        make_runner(),
        [
            called("c1", "visit_webpage", '{"url":"https://www.nthu.edu.tw/"}'),
            output("c1", "[TOOL_ERROR] ValueError: 找不到可讀取的網頁內文"),
        ],
    )
    assert out[0].data["title"] == "讀取清大網頁內文"
    assert out[1].data["title"] == "讀取清大網頁內文"
    assert not out[1].data["ok"]
    assert out[-1].data["tool_calls"][0]["title"] == "讀取清大網頁內文"
    assert not out[-1].data["tool_calls"][0]["ok"]


def test_legacy_tool_calls_without_titles_are_readable():
    assert ToolCall.model_validate({"name": "get_next_buses"}).title is None


async def test_text_before_tool_call_becomes_interim_not_answer():
    events = [
        raw("response.output_text.delta", delta="本汪查一下！"),
        called("c1", "get_bus_schedule"),
        output("c1", "{}"),
        raw("response.output_text.delta", delta="下一班 17:00"),
    ]
    out = await collect(make_runner(), events, "下一班 17:00")
    assert types(out) == ["token", "interim", "tool_call_start", "tool_call_end", "token", "done"]
    assert out[1].data == {"text": "本汪查一下！", "discard": False}
    assert out[-1].data["content"] == "下一班 17:00"


SUGGEST_ARGS = '{"options": ["北校門口", "綜二館"]}'


async def test_question_before_suggest_replies_stays_the_answer():
    events = [
        raw("response.output_text.delta", delta="你在哪一站？"),
        called("s1", "suggest_replies", SUGGEST_ARGS),
        output("s1", "ok"),
    ]
    out = await collect(make_runner(), events, "你在哪一站？")
    assert types(out) == ["token", "suggestions", "done"]
    assert out[-1].data["content"] == "你在哪一站？"


async def test_question_repeated_after_suggest_replies_is_not_duplicated():
    events = [
        raw("response.output_text.delta", delta="你在哪一站？"),
        called("s1", "suggest_replies", SUGGEST_ARGS),
        output("s1", "ok"),
        raw("response.output_text.delta", delta="你目前在哪一站呢？"),
    ]
    out = await collect(make_runner(), events, "你目前在哪一站呢？")
    assert types(out) == ["token", "suggestions", "interim", "token", "done"]
    assert out[2].data == {"text": "你在哪一站？", "discard": True}
    assert out[-1].data["content"] == "你目前在哪一站呢？"


async def test_tool_call_without_final_text_falls_back_to_last_remark():
    events = [
        raw("response.output_text.delta", delta="本汪查一下！"),
        called("c1", "get_bus_schedule"),
        output("c1", "{}"),
    ]
    out = await collect(make_runner(), events, "")
    assert out[-1].data["content"] == "本汪查一下！"


async def test_suggest_replies_becomes_suggestions_not_a_tool_card():
    options = '{"options": [" 北校門 ", "綜二館", "北校門", "", "其他地點", "請輸入站名", "台積館", "南門", "多的"]}'
    events = [
        called("s1", "suggest_replies", options),
        output("s1", "ok"),
        raw("response.output_text.delta", delta="你在哪一站？"),
    ]
    out = await collect(make_runner(), events, "你在哪一站？")
    cleaned = ["北校門", "綜二館", "台積館", "南門"]
    assert types(out) == ["suggestions", "token", "done"]
    assert out[0].data["options"] == cleaned
    assert out[-1].data["tool_calls"] == [
        {
            "name": "suggest_replies",
            "title": None,
            "args": {"options": cleaned},
            "result_preview": None,
            "duration_ms": None,
            "ok": True,
        }
    ]


def test_suggest_replies_tool_is_registered():
    assert "suggest_replies" in [tool.name for tool in make_runner()._agent.tools]


def test_reasoning_summary_only_requested_for_responses_api():
    on = make_runner(openai_use_responses_api=True, reasoning_summary=True)
    assert on._agent.model_settings.reasoning.summary == "auto"
    for overrides in ({"reasoning_summary": True}, {"openai_use_responses_api": True}):
        assert make_runner(**overrides)._agent.model_settings.reasoning is None


@pytest.mark.parametrize("responses", [False, True])
@pytest.mark.parametrize("reasoning", [False, True])
def test_output_token_limit_applies_to_both_apis_with_reasoning(responses, reasoning):
    runner = make_runner(
        openai_use_responses_api=responses,
        reasoning_summary=reasoning,
        max_output_tokens=1234,
    )
    assert runner._agent.model_settings.max_tokens == 1234


LONG_TEXT = "這是很長的回答"


@pytest.mark.parametrize(
    "events",
    [
        [],
        [raw("response.output_text.delta", delta=LONG_TEXT)],
        [raw("response.output_text.delta", delta=LONG_TEXT), called("c1", "get_bus_schedule")],
        [
            raw("response.output_text.delta", delta=LONG_TEXT),
            called("s1", "suggest_replies", '{"options": ["北校門", "南門"]}'),
        ],
    ],
    ids=["final-output", "streamed", "interim", "pending-question"],
)
async def test_final_content_bound_includes_all_fallbacks(events):
    out = await collect(make_runner(max_output_chars=5), events, LONG_TEXT)
    assert out[-1].type == "done"
    assert out[-1].data["content"] == LONG_TEXT[:5]


async def test_short_content_is_unchanged():
    out = await collect(make_runner(max_output_chars=5), [], "短回答")
    assert out[-1].data["content"] == "短回答"
