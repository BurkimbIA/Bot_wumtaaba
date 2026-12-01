"""Validation métier déterministe. Aucun solde n'est calculé par l'IA."""

import re
from datetime import date

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator


def _iso_date(value):
    if value is None or type(value) is date:
        return value
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("La date doit être au format YYYY-MM-DD")
    return value


class Installment(BaseModel):
    """Une échéance du plan de paiement : date, montant et ce qu’elle couvre."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    due_date: date | None = None
    amount: StrictInt | None = Field(default=None, ge=1, le=1_000_000_000)
    label: str | None = Field(default=None, max_length=100)

    @field_validator("due_date", mode="before")
    @classmethod
    def iso_date(cls, value):
        return _iso_date(value)


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    key_points: str | None = Field(default=None, max_length=500)
    client: str | None = Field(default=None, max_length=100)
    client_family_name: str | None = Field(default=None, max_length=60)
    client_phone: str | None = None
    product: str | None = Field(default=None, max_length=200)
    total: StrictInt | None = Field(default=None, ge=1, le=1_000_000_000)
    paid: StrictInt | None = Field(default=None, ge=0, le=1_000_000_000)
    # Reste annoncé par le commerçant (« il reste 15 000 ») quand prix ou payé ne sont pas connus.
    remaining: StrictInt | None = Field(default=None, ge=0, le=1_000_000_000)
    due_date: date | None = None
    installments: list[Installment] = Field(default_factory=list, max_length=24)

    @model_validator(mode="after")
    def complete_schedule(self):
        """Le code, pas le modèle, complète le montant du « reste » et la date finale."""
        items = self.installments
        missing = [item for item in items if item.amount is None]
        if self.total is not None and len(missing) == 1:
            remainder = self.total - (self.paid or 0) - sum(i.amount for i in items if i.amount is not None)
        elif self.total is None and self.remaining is not None and len(missing) == 1:
            remainder = self.remaining - sum(i.amount for i in items if i.amount is not None)
        else:
            remainder = 0
        if missing and len(missing) == 1:
            if remainder > 0:
                missing[0].amount = remainder
        dates = [item.due_date for item in items if item.due_date]
        if dates and self.due_date is None:
            self.due_date = max(dates)
        items.sort(key=lambda item: (item.due_date is None, item.due_date or date.max))
        return self

    def schedule_lines(self) -> list[str]:
        """Une ligne par échéance ; ce qui est inconnu est omis plutôt qu’affiché « ? »."""
        def line(item):
            parts = [item.due_date.strftime("%d/%m/%Y") if item.due_date else None,
                     f"{item.amount:,}".replace(",", " ") + " F" if item.amount is not None else None,
                     item.label]
            return "• " + " · ".join(p for p in parts if p)

        return [
            line(item)
            for item in self.installments
        ]

    @classmethod
    def of(cls, row: dict) -> "Draft":
        """Les champs métier d’un accord enregistré (ligne du carnet ou données JSON)."""
        return cls.model_validate({key: row[key] for key in cls.model_fields if key in row})

    @field_validator("client_phone", mode="before")
    @classmethod
    def international_phone(cls, value):
        if value is None:
            return None
        if not isinstance(value, str) or not re.fullmatch(r"\+?[1-9]\d{7,14}", value.strip()):
            raise ValueError("Numéro international requis, indicatif compris, sans espaces")
        return value.strip().lstrip("+")

    @field_validator("due_date", mode="before")
    @classmethod
    def iso_date(cls, value):
        if value is None or type(value) is date:
            return value
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("La date doit être au format YYYY-MM-DD")
        return value

    def question(self) -> str | None:
        if not any(value not in (None, "", []) for value in self.model_dump().values()):
            return "Je n’ai pas pu résumer ce message. Peux-tu préciser les éléments à retenir ?"
        if self.paid is not None and self.total is not None and self.paid > self.total:
            return "L’avance dépasse le prix total. Corrige le prix ou le montant déjà payé."
        return None

    @property
    def balance(self) -> int | None:
        """Calculé par le code si prix et payé sont connus ; sinon le reste annoncé."""
        if self.total is None or self.paid is None:
            return self.remaining
        return self.total - self.paid

    def summary(self) -> str:
        if self.question():
            raise ValueError("Accord incomplet")
        def money(n):
            if n is None:
                return "Non renseigné"
            return f"{n:,}".replace(",", " ") + " F CFA"

        return (
            (f"*Éléments clés à vérifier*\n{self.key_points}\n\n" if self.key_points else "*Accord à vérifier*\n")
            + f"Client : {self.client or 'Non renseigné'}\n"
            f"Produit : {self.product or 'Non renseigné'}\n"
            f"Téléphone client : {self.client_phone or 'non renseigné'}\n"
            f"Prix : {money(self.total)}\nDéjà payé : {money(self.paid)}\n"
            f"*Reste : {money(self.balance)}*\n"
            + (
                "*Échéances*\n" + "\n".join(self.schedule_lines())
                if self.installments
                else f"Date prévue : {self.due_date.strftime('%d/%m/%Y') if self.due_date else 'Non renseignée'}"
            )
        )


def display_name(client: str | None, family: str | None) -> str:
    """« Moussa Sanfo » + « Sanfo » -> « SANFO Moussa » ; sans nom de famille, le nom tel quel."""
    client = (client or "").strip()
    family = (family or "").strip()
    if not family:
        return client or "Client non renseigné"
    rest = re.sub(r"\s+", " ", re.sub(re.escape(family), " ", client, flags=re.IGNORECASE)).strip()
    return (family.upper() + " " + rest).strip()


def sort_key(client: str | None, family: str | None) -> str:
    return (family or client or "\uffff").strip().casefold()


def money_line(total, paid, balance) -> str | None:
    """« 💰 Prix … · payé … · reste … » avec les seuls montants connus ; None si aucun."""
    def fmt(n):
        return f"{n:,}".replace(",", " ") + " F"

    parts = [f"Prix {fmt(total)}" if total is not None else None,
             f"payé {fmt(paid)}" if paid is not None else None,
             f"*reste {fmt(balance)}*" if balance is not None else None]
    parts = [p for p in parts if p]
    return "💰 " + " · ".join(parts) if parts else None


def schedule_status(data: dict, paid: int | None, today: date) -> list[dict]:
    """Statut de chaque échéance : les paiements couvrent les échéances dans l’ordre des dates."""
    try:
        draft = Draft.model_validate({key: data.get(key) for key in Draft.model_fields if key in data})
    except ValueError:
        return []
    # L’avance versée à la signature n’est pas une échéance : seul ce qui dépasse
    # « total − somme des échéances » vient couvrir le plan, dans l’ordre des dates.
    planned = sum(item.amount or 0 for item in draft.installments)
    before_plan = max(0, draft.total - planned) if draft.total is not None else 0
    budget, rows = max(0, (paid or 0) - before_plan), []
    for item in draft.installments:
        amount = item.amount or 0
        covered = min(budget, amount)
        budget -= covered
        if amount and covered >= amount:
            status = "paid"
        elif item.due_date and item.due_date < today:
            status = "late"
        else:
            status = "due"
        rows.append({"due_date": item.due_date, "amount": item.amount, "label": item.label,
                     "covered": covered, "remaining": max(0, amount - covered), "status": status})
    return rows


def text(body: str) -> dict:
    return {"type": "text", "text": {"body": body[:4000], "preview_url": False}}


def chunks(body: str) -> list[dict]:
    return [text(body[i : i + 3500]) for i in range(0, len(body), 3500)]


def buttons(body: str, options: list[tuple[str, str]]) -> dict:
    if (
        not 1 <= len(options) <= 3
        or any(
            not label.strip() or len(label) > 20 or not key or len(key) > 256
            for key, label in options
        )
        or len({key for key, _ in options}) != len(options)
    ):
        raise ValueError("Limites des boutons WhatsApp")
    return {
        "type": "interactive",
        "interactive": {
            "type": "button",
            "body": {"text": body[:1024]},
            "action": {
                "buttons": [
                    {"type": "reply", "reply": {"id": key, "title": label}}
                    for key, label in options
                ]
            },
        },
    }


def menu(body: str = "*Wuumtaaba* 🌿\nTon carnet d’accords. Que souhaites-tu faire ?") -> dict:
    return buttons(body, [("new", "Nouvel accord"), ("list:0", "Mes accords")])
