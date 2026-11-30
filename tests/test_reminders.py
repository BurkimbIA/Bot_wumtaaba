import json
from types import SimpleNamespace

import pytest

from bot_wumtaaba.migrations import contact
from bot_wumtaaba.reminders import can_send_outbox, queue_due_reminders

NOW = 2_000_000_000


@pytest.fixture
def setup(make_store):
    store = make_store()
    settings = SimpleNamespace(reminder_enabled=True, reminder_template_name="",
                               reminder_template_language="fr")
    with store.db:
        for phone in ("22670000001", "22670000002"):
            contact(store.db, phone, NOW - 60, inbound=True)
        store.db.execute(
            "INSERT INTO agreements(id,sender,data,created_at,reference,client_phone,"
            "total,paid,due_date) VALUES('abc','22670000001','{}',%s,'WT-ABC',"
            "'22670000002',30000,10000,'2033-05-18')", (NOW - 100,))
        store.db.execute(
            "INSERT INTO calendar_events(id,agreement_id,owner_sender,customer_phone,"
            "starts_at,timezone,status) VALUES('abc','abc','22670000001','22670000002',"
            "%s,'Africa/Ouagadougou','open')", (NOW,))
        store.db.execute(
            "INSERT INTO customer_consents(agreement_id,phone,granted,updated_at,source_message_id) "
            "VALUES('abc','22670000002',1,%s,'in:consent')", (NOW - 60,))
        for recipient, role in (("22670000001", "merchant"), ("22670000002", "customer")):
            store.db.execute(
                "INSERT INTO reminders(event_id,recipient,role,scheduled_at,status) "
                "VALUES('abc',%s,%s,%s,'pending')", (recipient, role, NOW))
    yield store, settings
    store.close()


def test_atomic_queue_no_duplicate_even_uncertain(setup):
    store, settings = setup
    assert queue_due_reminders(store, settings, NOW) == 2
    assert queue_due_reminders(store, settings, NOW) == 0
    row = store.claim_outbox()
    assert can_send_outbox(store, row, NOW)
    assert row["content"]["type"] == "text"
    assert "20000 F CFA" in row["content"]["text"]["body"]
    store.fail_outbox(row["id"], "timeout", status="uncertain")
    assert queue_due_reminders(store, settings, NOW + 30) == 0
    assert store.db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 2


def test_template_block_then_recheck_and_send(setup):
    store, settings = setup
    with store.db:
        store.db.execute("UPDATE conversations SET last_inbound_at=%s", (NOW - 24 * 3600,))
    assert queue_due_reminders(store, settings, NOW) == 0
    assert {r[0] for r in store.db.execute("SELECT status FROM reminders")} == {"blocked_template"}
    settings.reminder_template_name = "wuumtaaba_echeance_v1"
    assert queue_due_reminders(store, settings, NOW) == 2
    content = json.loads(store.db.execute("SELECT content FROM outbox LIMIT 1").fetchone()[0])
    assert content["template"]["language"]["code"] == "fr"
    assert [p["text"] for p in content["template"]["components"][0]["parameters"]] == [
        "WT-ABC", "20000", "2033-05-18"]


@pytest.mark.parametrize("mutation", [
    "UPDATE customer_consents SET granted=0",
    "DELETE FROM customer_consents",
    "UPDATE customer_consents SET phone='22679999999'",
    "UPDATE customer_consents SET source_message_id=NULL",
    "UPDATE agreements SET client_phone=NULL",
])
def test_both_need_exact_customer_consent(setup, mutation):
    store, settings = setup
    with store.db:
        store.db.execute(mutation)
    assert queue_due_reminders(store, settings, NOW) == 0
    assert {r[0] for r in store.db.execute("SELECT status FROM reminders")} == {"pending_consent"}


@pytest.mark.parametrize("mutation", [
    "UPDATE agreements SET paid=total",
    "UPDATE calendar_events SET status='cancelled'",
    "UPDATE contacts SET reminders_enabled=0",
])
def test_paid_cancelled_or_stop_prevent_send(setup, mutation):
    store, settings = setup
    with store.db:
        store.db.execute(mutation)
    assert queue_due_reminders(store, settings, NOW) == 0


def test_no_catchup_after_day(setup):
    store, settings = setup
    assert queue_due_reminders(store, settings, NOW + 86400) == 0
    assert {r[0] for r in store.db.execute("SELECT status FROM reminders")} == {"missed"}


@pytest.mark.parametrize("mutation", [
    "UPDATE customer_consents SET granted=0",
    "UPDATE contacts SET reminders_enabled=0",
    "UPDATE agreements SET paid=total",
    "UPDATE calendar_events SET status='cancelled'",
])
def test_dispatch_rechecks_authorization(setup, mutation):
    store, settings = setup
    queue_due_reminders(store, settings, NOW)
    outgoing = store.claim_outbox()
    with store.db:
        store.db.execute(mutation)
    assert not can_send_outbox(store, outgoing, NOW)
    assert queue_due_reminders(store, settings, NOW + 30) == 0


def test_dispatch_rechecks_actual_inbound_window(setup):
    store, settings = setup
    queue_due_reminders(store, settings, NOW)
    outgoing = store.claim_outbox()
    assert not can_send_outbox(store, outgoing, NOW + 23 * 3600)


def test_disabled_and_future_do_not_queue(setup):
    store, settings = setup
    assert queue_due_reminders(store, settings, NOW - 1) == 0
    settings.reminder_enabled = False
    assert queue_due_reminders(store, settings, NOW) == 0


def test_transaction_rolls_back_partial_enqueue(setup, monkeypatch):
    store, settings = setup
    original = store.queue_outbox
    count = 0

    def broken(*args, **kwargs):
        nonlocal count
        count += 1
        if count == 2:
            raise RuntimeError("simulated disk failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(store, "queue_outbox", broken)
    with pytest.raises(RuntimeError, match="disk failure"):
        queue_due_reminders(store, settings, NOW)
    assert store.db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0
    assert {r[0] for r in store.db.execute("SELECT status FROM reminders")} == {"pending"}


@pytest.mark.parametrize("body", ["STOP", " Refuser WT-ABCDEF12 ", "refuser abcdef12"])
@pytest.mark.parametrize("status", ["pending", "processing"])
def test_received_customer_optout_blocks_both_before_processing(setup, body, status):
    store, settings = setup
    with store.db:
        store.db.execute("UPDATE agreements SET reference='WT-ABCDEF12'")
    queue_due_reminders(store, settings, NOW)
    store.enqueue("optout", "22670000002", {"type": "text", "text": {"body": body},
                                               "timestamp": str(NOW)})
    with store.db:
        store.db.execute("UPDATE inbox SET status=%s WHERE id='optout'", (status,))
    for _ in range(2):
        outgoing = store.claim_outbox()
        assert not can_send_outbox(store, outgoing, NOW)
        store.fail_outbox(outgoing["id"], "optout")
    assert queue_due_reminders(store, settings, NOW) == 0


def test_pending_optout_does_not_queue_then_store_handles_it(setup):
    store, settings = setup
    store.enqueue("optout", "22670000002", {"type": "text", "text": {"body": "STOP"},
                                               "timestamp": str(NOW)})
    assert queue_due_reminders(store, settings, NOW) == 0
    assert store.db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0


def test_merchant_stop_only_blocks_own_reminder(setup):
    store, settings = setup
    store.enqueue("optout", "22670000001", {"type": "text", "text": {"body": "STOP"},
                                               "timestamp": str(NOW)})
    assert queue_due_reminders(store, settings, NOW) == 1
    assert store.claim_outbox()["recipient"] == "22670000002"


@pytest.mark.parametrize("sender,body", [
    ("22670000002", "REFUSER WT-FFFFFFFF"),
    ("22670000001", "REFUSER WT-ABCDEF12"),
    ("22679999999", "STOP"),
    ("22670000002", "Je dis STOP dans une phrase"),
])
def test_unrelated_pending_commands_do_not_block(setup, sender, body):
    store, settings = setup
    with store.db:
        store.db.execute("UPDATE agreements SET reference='WT-ABCDEF12'")
    store.enqueue("unrelated", sender, {"type": "text", "text": {"body": body},
                                        "timestamp": str(NOW)})
    assert queue_due_reminders(store, settings, NOW) == 2


PLAN = {"total": 30000, "paid": 10000, "installments": [
    {"due_date": "2033-05-18", "amount": 5000, "label": "2 sacs"},
    {"due_date": "2033-06-30", "amount": 15000, "label": "le reste"}]}


def test_installment_reminder_targets_that_installment_amount(setup):
    store, settings = setup
    with store.db:
        store.db.execute("UPDATE agreements SET data=%s WHERE id='abc'", (json.dumps(PLAN),))
    assert queue_due_reminders(store, settings, NOW) == 2
    body = store.db.execute("SELECT content FROM outbox WHERE category='reminder' LIMIT 1").fetchone()[0]
    assert "5000 F CFA à payer, échéance 2033-05-18" in json.loads(body)["text"]["body"]


def test_installment_already_covered_is_not_reminded(setup):
    store, settings = setup
    with store.db:
        # Avance de 10 000 à la signature, puis 5 000 versés : la première échéance est couverte.
        store.db.execute("UPDATE agreements SET data=%s,paid=15000 WHERE id='abc'", (json.dumps(PLAN),))
    assert queue_due_reminders(store, settings, NOW) == 0
    statuses = {row[0] for row in store.db.execute("SELECT status FROM reminders WHERE event_id='abc'")}
    assert statuses == {"paid"}


def test_each_installment_gets_its_own_reminders(make_store):
    from bot_wumtaaba.migrations import normalize_agreement

    store = make_store()
    data = {**PLAN, "client_phone": "22670000002", "due_date": "2033-06-30"}
    with store.db:
        store.db.execute("INSERT INTO agreements(id,sender,data,created_at) VALUES('plan','22670000001',%s,%s)",
                         (json.dumps(data), NOW - 86400 * 10))
        normalize_agreement(store.db, "plan", "22670000001", data, NOW - 86400 * 10, NOW - 86400 * 10)
    rows = store.db.execute("SELECT DISTINCT scheduled_at FROM reminders WHERE event_id='plan'").fetchall()
    # Veille et jour même de chacune des deux échéances.
    assert len(rows) == 4
    store.close()


def test_overlapping_installments_remind_the_next_unpaid_date():
    from datetime import datetime, timezone

    from bot_wumtaaba.reminders import target

    plan = {"installments": [
        {"due_date": "2033-05-18", "amount": 2000},
        {"due_date": "2033-05-18", "amount": 3000},
        {"due_date": "2033-05-19", "amount": 10000},
    ]}
    row = {"paid": 1000, "total": 15000, "agreement_data": json.dumps(plan),
           "scheduled_at": datetime(2033, 5, 18, 9, tzinfo=timezone.utc).timestamp()}
    assert target(row) == (4000, "2033-05-18")
    assert target(row, paid=5000) == (10000, "2033-05-19")
