import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from bot_wumtaaba.agreements_flow import flow_replies
from bot_wumtaaba.config import Settings
from bot_wumtaaba.conversation import Conversation
from bot_wumtaaba.domain import menu
from bot_wumtaaba.main import process_once


def settings():
    return Settings(_env_file=None, whatsapp_agreements_flow_id="12345")


def test_flow_data_matches_meta_definition_and_respects_limits():
    merchant = "22670000000"
    store = Mock()
    store.list_agreements.return_value = [
        {"id": f"{i:08x}", "client": "A" * 60, "product": "R" * 50, "paid": i, "total": 50} for i in range(21)
    ]
    new, flow = list(flow_replies(store, merchant, [menu()], settings()))
    store.list_agreements.assert_called_once_with(merchant, limit=21)
    assert [b["reply"]["id"] for b in new["interactive"]["action"]["buttons"]] == ["new"]
    params = flow["interactive"]["action"]["parameters"]
    assert params["flow_cta"] == "Mes accords" and params["mode"] == "draft"
    assert "tout le carnet" in flow["interactive"]["body"]["text"]
    listing, detail = json.loads((Path(__file__).parents[1] / "examples/mes-accords-flow.json").read_text())[
        "screens"
    ]
    data = params["flow_action_payload"]
    assert data["screen"] == listing["id"]
    rows = data["data"]["agreements"]
    assert len(rows) == 20 and len(rows[0]["main-content"]["title"]) == 30
    assert len(rows[0]["main-content"]["description"]) == 20
    action = rows[2]["on-click-action"]
    assert action["next"]["name"] == detail["id"]
    assert set(action["payload"]) == set(detail["data"])
    assert action["payload"]["balance"] == "48 F CFA"


def test_empty_carnet_preserves_menu():
    store = Mock()
    store.list_agreements.return_value = []
    assert list(flow_replies(store, "owner", [menu()], settings())) == [menu()]


async def test_close_keeps_the_current_draft():
    bot = Conversation(settings(), Mock(), Mock(), Mock())
    state = {"mode": "draft", "draft": {"client": "Awa"}}
    message = {
        "type": "interactive",
        "interactive": {"nfm_reply": {"response_json": json.dumps({"flow_token": "agreements:test"})}},
    }
    assert await bot.handle("owner", message, state) == (state, [], None)


async def test_menu_after_saving_includes_new_record_only_for_owner(store):
    store.enqueue("incoming", "owner", {"type": "text"})
    conversation, whatsapp = AsyncMock(), AsyncMock()
    whatsapp.send.return_value = "remote-1"
    agreement = {"id": "a123456712", "client": "Adama", "product": "Riz", "total": 50, "paid": 20}
    conversation.handle.return_value = ({}, [menu()], agreement)
    assert await process_once(store, conversation, whatsapp, settings=settings())
    queued = store.claim_outbox()
    params = queued["content"]["interactive"]["action"]["parameters"]
    (row,) = params["flow_action_payload"]["data"]["agreements"]
    assert row["id"] == agreement["id"] and row["on-click-action"]["payload"]["balance"] == "30 F CFA"
    assert list(flow_replies(store, "another-merchant", [menu()], settings())) == [menu()]
