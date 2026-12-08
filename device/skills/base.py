"""P5 - ISkill y SkillRouter.

Agregar una habilidad = crear una clase que implemente ISkill y registrarla
en main.py. El router no se modifica (principio abierto/cerrado).
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod

from device.contracts import Action, SkillResult
from device.dialogue.session_context import SessionContext

log = logging.getLogger("skills.router")

NO_SKILL_REPLY = "No sé hacer eso todavía. Puedo darte la hora, crear recordatorios o responder preguntas."


class ISkill(ABC):
    @abstractmethod
    def can_handle(self, intent: str) -> bool: ...

    @abstractmethod
    def handle(self, action: Action, ctx: SessionContext) -> SkillResult: ...


class SkillRouter:
    def __init__(self) -> None:
        self.__registered_skills: list[ISkill] = []

    def register(self, skill: ISkill) -> None:
        if not isinstance(skill, ISkill):
            raise TypeError("solo se pueden registrar objetos ISkill")
        self.__registered_skills.append(skill)
        log.info("habilidad registrada: %s", type(skill).__name__)

    def route(self, action: Action, ctx: SessionContext) -> SkillResult:
        for skill in self.__registered_skills:
            if skill.can_handle(action.intent):
                try:
                    return skill.handle(action, ctx)
                except Exception as exc:
                    # Regla: se registra, se responde y no se guardan cambios parciales
                    log.exception("la habilidad %s fallo: %r", type(skill).__name__, exc)
                    return SkillResult(success=False, speech="No pude completar eso.",
                                       data={"error": repr(exc), "skill": type(skill).__name__})
        return SkillResult(success=False, speech=NO_SKILL_REPLY, data={"intent": action.intent})
