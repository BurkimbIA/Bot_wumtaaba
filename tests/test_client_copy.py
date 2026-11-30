from datetime import date
from urllib.parse import parse_qs, urlparse

from bot_wumtaaba.client_copy import client_copy, send_to_client_button

PLAN = {"client": "Moussa Sanfo", "client_phone": "22670123456", "product": "20 téléphones",
        "total": 240000, "paid": 60000,
        "installments": [{"due_date": "2026-12-07", "amount": 120000, "label": "10 téléphones"},
                         {"due_date": "2027-01-30", "amount": None, "label": "le reste"}]}


def test_copy_lists_contractual_terms_and_omits_unknowns():
    copy = client_copy(PLAN, "WT-3F9A12BC", date(2026, 11, 30))
    for expected in ["Bonjour Moussa Sanfo,", "notre accord du 30/11/2026", "Objet : 20 téléphones",
                     "Prix total : 240 000 F CFA", "Déjà payé : 60 000 F CFA", "Reste à payer : 180 000 F CFA",
                     "07/12/2026 · 120 000 F CFA · 10 téléphones", "30/01/2027 · 60 000 F CFA · le reste",
                     "Référence : WT-3F9A12BC"]:
        assert expected in copy
    note = client_copy({"client": "Awa", "key_points": "Trois pagnes de côté."}, "WT-1", date(2026, 11, 30))
    assert "Trois pagnes de côté." in note and "Prix" not in note and "?" not in note


def test_button_opens_chat_with_client_and_prefilled_copy():
    message = send_to_client_button(PLAN, "WT-3F9A12BC", date(2026, 11, 30))
    params = message["interactive"]["action"]["parameters"]
    assert message["interactive"]["type"] == "cta_url" and len(params["display_text"]) <= 20
    url = urlparse(params["url"])
    assert (url.netloc, url.path) == ("wa.me", "/22670123456")
    assert "Reste à payer : 180 000 F CFA" in parse_qs(url.query)["text"][0]
    assert send_to_client_button({"client": "Awa"}, "WT-1", date(2026, 11, 30)) is None
