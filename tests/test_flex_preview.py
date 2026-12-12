import json

from linebot.v3.messaging import FlexMessage, TextMessage

from scripts.build_flex_preview import OUTPUT, build_samples


async def test_committed_preview_matches_production_builders():
    content = OUTPUT.read_text(encoding="utf-8")
    nodes = json.loads(content.split("  const nodes = ", 1)[1].split(";\n", 1)[0])

    def expand(value):
        if isinstance(value, list):
            return [expand(item) for item in value]
        if isinstance(value, dict):
            if value.keys() == {"$ref"}:
                return expand(nodes[value["$ref"]])
            return {key: expand(item) for key, item in value.items()}
        return value

    payload = json.loads(content.split("  return expand(", 1)[1].split(");", 1)[0])
    samples = await build_samples()
    assert expand(payload) == samples
    for sample in samples:
        messages = sample["messages"]
        assert 1 <= len(messages) <= 5, sample["id"]
        assert not any(m.get("quickReply") for m in messages[:-1])
        for message in messages:
            if message["type"] == "text":
                assert TextMessage.from_dict(message).to_dict() == message
                continue
            assert FlexMessage.from_dict(message).to_dict() == message
            container = message["contents"]
            cards = container["contents"] if container["type"] == "carousel" else [container]
            assert 1 <= len(cards) <= 12
            assert len(json.dumps(container, ensure_ascii=False).encode("utf-8")) <= 50_000
            for card in cards:
                assert len(json.dumps(card, ensure_ascii=False).encode("utf-8")) <= 30_000


async def test_preview_includes_bilingual_result_flows_and_single_message_exceptions():
    samples = {s["id"]: s["messages"] for s in await build_samples()}
    for suffix in ("", "-en"):
        for name in (
            "jobs",
            "arts",
            "announcements",
            "bus",
            "transport-coach",
            "transport-city",
            "transport-bike",
            "library",
            "news-1",
            "news-2",
            "random",
            "building",
            "dining-sunday",
            "dining-saturday",
            "dining-today",
            "dining-weekday",
        ):
            intro, *cards = samples[name + suffix]
            assert intro["type"] == "text"
            assert ("本汪" in intro["text"]) == (suffix == "")
            assert cards and all(m["type"] == "flex" for m in cards)
        for name in (
            "empty",
            "transport-city-error",
            "ai",
        ):
            assert len(samples[name + suffix]) == 1
        for name in (
            "direction",
            "transport",
            "menu-dining",
            "menu-info",
            "city-stops",
            "timetable",
        ):
            intro, card = samples[name + suffix]
            assert intro["type"] == "text" and intro["text"]
            assert card["type"] == "flex" and card["contents"]["type"] == "bubble"
        for name in ("laundry", "sports"):
            intro, card = samples[name + suffix]
            assert intro["type"] == "text" and intro["text"]
            assert card["type"] == "flex" and card["contents"]["type"] == "carousel"
        title = samples["jobs" + suffix][1]["contents"]["contents"][0]["header"]["contents"][0]
        assert title["size"] == "sm" and title["wrap"] and title["text"].endswith("12 月 20 日）")
