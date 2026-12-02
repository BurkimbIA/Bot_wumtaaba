"""HTTP rapide + file persistante. Une instance et un worker pour ce pilote."""

import asyncio
import hashlib
import hmac
import json
import logging
import time
from contextlib import asynccontextmanager, suppress

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse, RedirectResponse

from .agreements_flow import flow_replies
from .admin import install_admin
from .burkimbia import BurkimbIA
from .clients import Intelligence, MediaError, WhatsApp
from .config import Settings
from .conversation import Conversation
from .domain import text
from .media import MediaStore
from .mobile import install_mobile
from .model_bridge import ModelBridge, install_bridge
from .portal import PortalConversation
from .reminders import can_send_outbox, client_link, queue_due_reminders
from .store import Store

logger = logging.getLogger("wuumtaaba")
MAX_WEBHOOK_BYTES = 1_000_000


def signature_valid(body: bytes, signature: str, secret: str) -> bool:
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return bool(secret) and hmac.compare_digest(expected, signature)


def incoming_values(payload: dict, phone_id: str):
    if payload.get("object") != "whatsapp_business_account":
        return
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            if change.get("field") != "messages":
                continue
            value = change.get("value", {})
            if value.get("metadata", {}).get("phone_number_id") != phone_id:
                continue
            yield value


def incoming_messages(payload: dict, phone_id: str):
    for value in incoming_values(payload, phone_id):
        for message in value.get("messages", []):
            # Conserver les contenus utiles, pas les URLs temporaires des médias.
            if not isinstance(message, dict):
                continue
            minimal = {
                key: message[key]
                for key in ("id", "from", "timestamp", "type", "text", "interactive", "button",
                            "context", "reaction", "location", "contacts", "errors")
                if key in message
            }
            for kind in ("audio", "image", "video", "document", "sticker"):
                media = message.get(kind)
                if isinstance(media, dict):
                    minimal[kind] = {k: media[k] for k in (
                        "id", "mime_type", "sha256", "voice", "caption", "filename"
                    ) if k in media}
            yield minimal


# WhatsApp ignores a second indicator during the active 25-second window.
TYPING_REFRESH_SECONDS = 25.25
TYPING_REQUEST_TIMEOUT_SECONDS = 4
TYPING_RETRY_SECONDS = 2


async def keep_typing(whatsapp, message_id):
    """Reactivate the dots after expiry. The audio job cancels this task in finally."""
    retry_delay = TYPING_RETRY_SECONDS
    while True:
        try:
            async with asyncio.timeout(TYPING_REQUEST_TIMEOUT_SECONDS):
                await whatsapp.typing(message_id)
        except Exception as exc:
            logger.warning("typing_refresh_failed kind=%s", type(exc).__name__)
            await asyncio.sleep(retry_delay)
            retry_delay = min(2 * retry_delay, TYPING_REFRESH_SECONDS)
        else:
            retry_delay = TYPING_RETRY_SECONDS
            await asyncio.sleep(TYPING_REFRESH_SECONDS)


async def process_once(store, conversation, whatsapp, *, settings=None):
    """Les erreurs d'envoi ambiguës ne sont pas réessayées automatiquement."""
    job = store.claim_inbox()
    if job and time.time() - int(job["message"].get("timestamp", job["created_at"])) > 23 * 3600:
        store.fail_inbox(job["id"], "expired")
        job = None
    if job:
        typing = None
        if job["message"].get("type") == "audio" and job["message"].get("id"):
            typing = asyncio.create_task(keep_typing(whatsapp, job["message"]["id"]))
        try:
            try:
                state = store.get_session(job["sender"])
                state, replies, agreement = await conversation.handle(
                    job["sender"], job["message"], state
                )
                if settings and settings.whatsapp_agreements_flow_id:
                    replies = flow_replies(store, job["sender"], replies, settings)
                store.finish_inbox(job["id"], job["sender"], state, replies, agreement)
            except (MediaError, ValueError) as exc:
                # Pas de détail provider ni de message utilisateur dans les logs.
                logger.warning("message_rejected kind=%s", type(exc).__name__)
                store.finish_inbox(
                    job["id"],
                    job["sender"],
                    store.get_session(job["sender"]),
                    [
                        text(
                            "Je n’ai pas pu traiter ce message. Envoie un vocal plus court "
                            "ou écris les informations. Aucune nouvelle opération enregistrée. "
                            "Vérifie le solde avant de préparer un nouveau paiement."
                        )
                    ],
                )
            except Exception as exc:  # noqa: BLE001 — frontière worker, logs sans données
                logger.error("message_failed kind=%s", type(exc).__name__)
                if job["attempts"] >= 3:
                    state = store.get_session(job["sender"])
                    state.pop("confirmation", None)
                    store.finish_inbox(
                        job["id"],
                        job["sender"],
                        state,
                        [
                            text(
                                "Le service est momentanément indisponible. Réessaie dans quelques minutes. "
                                "Aucun nouvel accord n’a été enregistré pour ce message."
                            )
                        ],
                    )
                else:
                    store.retry_inbox(job["id"], type(exc).__name__)
        finally:
            if typing is not None:
                typing.cancel()
                with suppress(asyncio.CancelledError):
                    await typing
    outgoing = store.claim_outbox()
    if outgoing and outgoing.get("category") == "reminder" and (
            (settings is not None and not settings.reminder_enabled)
            or not can_send_outbox(store, outgoing)):
        store.fail_outbox(outgoing["id"], "reminder_not_authorized")
        outgoing = None
    if (outgoing and outgoing.get("category") != "reminder"
            and time.time() - outgoing["created_at"] > 23 * 3600):
        store.fail_outbox(outgoing["id"], "expired")
        outgoing = None
    if outgoing:
        try:
            remote_id = await whatsapp.send(outgoing["recipient"], outgoing["content"])
            store.sent_outbox(outgoing["id"], remote_id)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                store.retry_outbox(outgoing["id"], "rate_limited")
            else:
                store.fail_outbox(outgoing["id"], f"http_{exc.response.status_code}")
            logger.warning("send_rejected status=%s", exc.response.status_code)
        except Exception as exc:  # noqa: BLE001 — frontière worker, logs sans données
            # Une réponse perdue ne permet pas de savoir si Meta a déjà envoyé le message.
            store.fail_outbox(outgoing["id"], type(exc).__name__, status="uncertain")
            logger.error("send_uncertain kind=%s", type(exc).__name__)
    return bool(job or outgoing)


def create_app(settings: Settings | None = None, *, run_worker=True) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        settings.validate_live()
        store = Store(settings.database_url.get_secret_value(), settings.database_schema)
        store.recover()
        store.purge(settings.retention_days)
        app.state.store = store
        app.state.model_bridge = ModelBridge(
            store, settings.mac_bridge_api_key, settings.burkimbia_timeout_seconds
        )
        async with httpx.AsyncClient(timeout=30, follow_redirects=False) as http:
            whatsapp = WhatsApp(settings, http)
            app.state.media = media = MediaStore(settings, http)
            app.state.burkimbia = burkimbia = BurkimbIA(settings, http, app.state.model_bridge)
            # Partagée avec l’API mobile : même extraction que WhatsApp.
            app.state.intelligence = intelligence = Intelligence(settings, http)
            legacy = Conversation(settings, whatsapp, intelligence, store, media, burkimbia)
            conversation = PortalConversation(settings, whatsapp, burkimbia, store, legacy, media)

            async def worker():
                last_purge = time.monotonic()
                last_schedule = 0
                last_busy = time.monotonic()
                while True:
                    try:
                        if time.monotonic() - last_purge > 3600:
                            store.purge(settings.retention_days)
                            last_purge = time.monotonic()
                        if time.monotonic() - last_schedule > 30:
                            queue_due_reminders(store, settings)
                            last_schedule = time.monotonic()
                        busy = await process_once(store, conversation, whatsapp, settings=settings)
                        if busy:
                            last_busy = time.monotonic()
                            continue
                        idle = time.monotonic() - max(last_busy, app.state.last_request)
                        shutdown = getattr(app.state, "request_shutdown", None)
                        if (shutdown and settings.idle_shutdown_seconds and idle > settings.idle_shutdown_seconds
                                and not app.state.active_requests and not store.has_pending_work()):
                            # Exit 0 stops the Fly machine; the next webhook or wake-up starts it.
                            logger.warning("idle_shutdown idle_seconds=%d", idle)
                            shutdown()
                            return
                        await asyncio.sleep(0.5)
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:  # noqa: BLE001 — frontière worker, logs sans données
                        logger.error("worker_error kind=%s", type(exc).__name__)
                        await asyncio.sleep(2)

            app.state.last_request = time.monotonic()
            app.state.active_requests = 0
            task = asyncio.create_task(worker()) if run_worker else None
            app.state.worker = task
            try:
                yield
            finally:
                if task:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
                store.close()

    app = FastAPI(
        title="Wuumtaaba",
        version="0.8.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def track_activity(request, call_next):
        # Fly health checks must not keep an idle machine awake.
        if request.url.path == "/healthz":
            return await call_next(request)
        app.state.last_request = time.monotonic()
        app.state.active_requests += 1
        try:
            return await call_next(request)
        finally:
            app.state.active_requests -= 1
            app.state.last_request = time.monotonic()

    @app.get("/", include_in_schema=False)
    async def home():
        return RedirectResponse("/admin?view=models", status_code=303)

    @app.get("/healthz")
    async def health():
        task = app.state.worker
        if task and task.done():
            raise HTTPException(503, "worker unavailable")
        return {"status": "ok", "service": "wuumtaaba", "version": "0.7.0"}

    @app.get("/rappel/{token}")
    async def client_reminder_link(token: str):
        """Bouton du modèle « rappel commerçant » : ouvre la discussion avec le client, montant à jour."""
        link = client_link(app.state.store, settings, token[:80])
        if not link:
            return PlainTextResponse("Ce rappel n’est plus disponible : l’accord est soldé ou clôturé.", 404)
        return RedirectResponse(link, 302)

    @app.get("/webhook", response_class=PlainTextResponse)
    async def verify(request: Request):
        q = request.query_params
        if q.get("hub.mode") != "subscribe" or not hmac.compare_digest(
            q.get("hub.verify_token", ""), settings.webhook_verify_token.get_secret_value()
        ):
            raise HTTPException(403, "Verification refused")
        return q.get("hub.challenge", "")

    @app.post("/webhook")
    async def webhook(request: Request):
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > MAX_WEBHOOK_BYTES:
                raise HTTPException(413, "Payload too large")
        if not signature_valid(
            bytes(raw),
            request.headers.get("x-hub-signature-256", ""),
            settings.meta_app_secret.get_secret_value(),
        ):
            raise HTTPException(403, "Invalid signature")
        try:
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise TypeError()
            messages = list(incoming_messages(payload, settings.whatsapp_phone_number_id))
            statuses = [status for value in incoming_values(payload, settings.whatsapp_phone_number_id)
                        for status in value.get("statuses", []) if isinstance(status, dict)]
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(400, "Invalid payload") from None
        store = app.state.store
        for status in statuses:
            store.record_delivery_status(status)
        for message in messages:
            sender, message_id = message.get("from", ""), message.get("id", "")
            if (not isinstance(sender, str) or not sender.isdigit()
                    or not isinstance(message_id, str) or not message_id):
                continue
            if not settings.public_access and sender not in settings.senders and not store.is_known_customer(sender):
                store.archive_message(message, status="ignored", reason="not_registered")
                continue
            try:
                age = time.time() - int(message.get("timestamp", 0))
            except (ValueError, TypeError):
                store.archive_message(message, status="ignored", reason="invalid_timestamp")
                continue
            if not 0 <= age < 23 * 3600:
                store.archive_message(message, status="ignored", reason="expired")
                continue
            body = message.get("text", {}).get("body", "")
            command = body.strip().casefold() if isinstance(body, str) else ""
            opt_out = command == "stop" or command.startswith("refuser ")
            if not opt_out and store.count_recent(sender) >= settings.max_messages_per_hour:
                store.archive_message(message, status="ignored", reason="rate_limited")
                continue
            store.enqueue(message_id, sender, message)
        # Accuser réception seulement après écriture durable en base.
        return {"status": "accepted"}

    install_bridge(app, lambda: app.state.model_bridge)
    install_admin(app, settings)
    install_mobile(app)
    return app


app = create_app()
