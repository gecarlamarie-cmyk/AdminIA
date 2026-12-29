"""Politique centrale des permissions applicatives (liste blanche, refus par défaut / fail-closed)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType


class PermissionAction(str, Enum):
    """Catalogue des capacités applicatives connues du backend AdminIA (docs/07)."""

    # Lecture / écriture locale autorisées au MVP
    TASK_READ = "task.read"
    TASK_WRITE_MANUAL = "task.write_manual"
    TASK_CREATE_FROM_AI = "task.create_from_ai"

    REMINDER_READ = "reminder.read"
    REMINDER_WRITE_MANUAL = "reminder.write_manual"
    REMINDER_CREATE_FROM_AI = "reminder.create_from_ai"

    NOTIFICATION_READ = "notification.read"
    NOTIFICATION_WRITE = "notification.write"

    DOCUMENT_READ = "document.read"
    DOCUMENT_IMPORT_MANUAL = "document.import_manual"
    DOCUMENT_TAG_FROM_AI = "document.tag_from_ai"

    # Lecture externe (soumise ultérieurement à OAuth en lecture seule — L5)
    GMAIL_READ = "gmail.read"
    CALENDAR_READ = "calendar.read"

    # Actions explicitement interdites (jamais accordées même si approuvées)
    GMAIL_SEND = "gmail.send"
    GMAIL_MODIFY = "gmail.modify"
    GMAIL_DELETE = "gmail.delete"

    CALENDAR_CREATE = "calendar.create"
    CALENDAR_UPDATE = "calendar.update"
    CALENDAR_DELETE = "calendar.delete"

    SHELL_EXEC = "shell.exec"
    FILESYSTEM_ARBITRARY = "filesystem.arbitrary"
    NETWORK_ARBITRARY_FETCH = "network.arbitrary_fetch"
    FINANCE_EXECUTE = "finance.execute"


@dataclass(frozen=True, slots=True)
class PermissionRule:
    """Règle déterministe associée à une capacité applicative."""

    action: PermissionAction
    allowed: bool
    requires_human_approval: bool
    description: str


@dataclass(frozen=True, slots=True)
class PermissionDecision:
    """Décision immuable rendue par le contrôle de permission backend."""

    allowed: bool
    action: str
    reason: str
    requires_human_approval: bool = False


class PermissionDeniedError(PermissionError):
    """Levée lorsqu'une action est refusée par la politique de sécurité backend."""

    def __init__(self, decision: PermissionDecision) -> None:
        self.decision = decision
        super().__init__(f"Permission refusée pour '{decision.action}' ({decision.reason}).")


def _build_default_rules() -> Mapping[str, PermissionRule]:
    raw_rules = (
        PermissionRule(PermissionAction.TASK_READ, True, False, "Lecture locale des tâches"),
        PermissionRule(PermissionAction.TASK_WRITE_MANUAL, True, False, "Modification manuelle de tâche"),
        PermissionRule(PermissionAction.TASK_CREATE_FROM_AI, True, True, "Création de tâche proposée par IA"),
        PermissionRule(PermissionAction.REMINDER_READ, True, False, "Lecture locale des rappels"),
        PermissionRule(PermissionAction.REMINDER_WRITE_MANUAL, True, False, "Modification manuelle de rappel"),
        PermissionRule(PermissionAction.REMINDER_CREATE_FROM_AI, True, True, "Création de rappel proposé par IA"),
        PermissionRule(PermissionAction.NOTIFICATION_READ, True, False, "Lecture locale des notifications"),
        PermissionRule(PermissionAction.NOTIFICATION_WRITE, True, False, "Acquittement local des notifications"),
        PermissionRule(PermissionAction.DOCUMENT_READ, True, False, "Lecture locale des documents"),
        PermissionRule(PermissionAction.DOCUMENT_IMPORT_MANUAL, True, False, "Import manuel de document"),
        PermissionRule(PermissionAction.DOCUMENT_TAG_FROM_AI, True, True, "Étiquetage document proposé par IA"),
        PermissionRule(PermissionAction.GMAIL_READ, True, False, "Lecture Gmail lecture seule"),
        PermissionRule(PermissionAction.CALENDAR_READ, True, False, "Lecture Calendar lecture seule"),
        # Interdictions absolues
        PermissionRule(PermissionAction.GMAIL_SEND, False, False, "Envoi d'emails interdit"),
        PermissionRule(PermissionAction.GMAIL_MODIFY, False, False, "Modification d'emails interdite"),
        PermissionRule(PermissionAction.GMAIL_DELETE, False, False, "Suppression d'emails interdite"),
        PermissionRule(PermissionAction.CALENDAR_CREATE, False, False, "Création d'événement interdite"),
        PermissionRule(PermissionAction.CALENDAR_UPDATE, False, False, "Modification d'événement interdite"),
        PermissionRule(PermissionAction.CALENDAR_DELETE, False, False, "Suppression d'événement interdite"),
        PermissionRule(PermissionAction.SHELL_EXEC, False, False, "Exécution shell interdite"),
        PermissionRule(PermissionAction.FILESYSTEM_ARBITRARY, False, False, "Accès fichier arbitraire interdit"),
        PermissionRule(PermissionAction.NETWORK_ARBITRARY_FETCH, False, False, "Requête réseau arbitraire interdite"),
        PermissionRule(PermissionAction.FINANCE_EXECUTE, False, False, "Action financière interdite"),
    )
    return MappingProxyType({rule.action.value: rule for rule in raw_rules})


DEFAULT_PERMISSION_RULES: Mapping[str, PermissionRule] = _build_default_rules()

ExtraGuard = Callable[[str, Mapping[str, object] | None], bool]


class PermissionPolicy:
    """Moteur d'évaluation de permissions backend strictement *fail-closed* (refus par défaut)."""

    def __init__(
        self,
        rules: Mapping[str, PermissionRule] | None = None,
        *,
        extra_guard: ExtraGuard | None = None,
    ) -> None:
        source = DEFAULT_PERMISSION_RULES if rules is None else rules
        self._rules: Mapping[str, PermissionRule] = MappingProxyType(dict(source))
        self._extra_guard = extra_guard

    def check(
        self,
        action: str | PermissionAction,
        *,
        human_approved: bool = False,
        context: Mapping[str, object] | None = None,
    ) -> PermissionDecision:
        """Évalue une permission sans jamais accorder l'accès par défaut ou sur erreur."""
        action_key = ""
        try:
            if isinstance(action, PermissionAction):
                action_key = action.value
            elif isinstance(action, str):
                action_key = action.strip()
            else:
                return PermissionDecision(
                    allowed=False,
                    action=str(type(action).__name__),
                    reason="INVALID_ACTION_TYPE",
                )

            if not action_key:
                return PermissionDecision(
                    allowed=False,
                    action="",
                    reason="EMPTY_ACTION",
                )

            rule = self._rules.get(action_key)
            if rule is None:
                return PermissionDecision(
                    allowed=False,
                    action=action_key,
                    reason="UNKNOWN_ACTION_DEFAULT_DENY",
                )

            if not rule.allowed:
                return PermissionDecision(
                    allowed=False,
                    action=action_key,
                    reason="EXPLICITLY_FORBIDDEN",
                    requires_human_approval=False,
                )

            if rule.requires_human_approval and human_approved is not True:
                return PermissionDecision(
                    allowed=False,
                    action=action_key,
                    reason="HUMAN_APPROVAL_REQUIRED",
                    requires_human_approval=True,
                )

            if self._extra_guard is not None:
                guard_result = self._extra_guard(action_key, context)
                if guard_result is not True:
                    return PermissionDecision(
                        allowed=False,
                        action=action_key,
                        reason="GUARD_DENIED",
                        requires_human_approval=rule.requires_human_approval,
                    )

            return PermissionDecision(
                allowed=True,
                action=action_key,
                reason="EXPLICITLY_ALLOWED",
                requires_human_approval=rule.requires_human_approval,
            )
        except Exception:
            # Toute erreur d'évaluation entraîne impérativement un refus (fail-closed).
            return PermissionDecision(
                allowed=False,
                action=action_key or "unknown",
                reason="POLICY_EVALUATION_ERROR",
            )

    def require(
        self,
        action: str | PermissionAction,
        *,
        human_approved: bool = False,
        context: Mapping[str, object] | None = None,
    ) -> PermissionDecision:
        """Exige une autorisation explicite et lève `PermissionDeniedError` en cas de refus."""
        decision = self.check(action, human_approved=human_approved, context=context)
        if not decision.allowed:
            raise PermissionDeniedError(decision)
        return decision
