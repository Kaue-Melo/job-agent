"""Prioridade das vagas na seleção do turno.

Não muda o score de compatibilidade: dá um bônus usado só para ordenar,
para que vagas do tipo que mais contrata brasileiros (empresas de talentos
LATAM, vagas abertas a LATAM, contractor/EOR, fuso das Américas) apareçam
primeiro. Grupos, padrões e bônus ficam em config.yaml -> priority.
"""
from dataclasses import dataclass

from .models import Job, compile_any


@dataclass
class PriorityResult:
    bonus: int
    tags: list[str]


class Prioritizer:
    def __init__(self, cfg: dict | None):
        cfg = cfg or {}
        self.max_bonus = cfg.get("max_bonus", 0)
        self.groups = [
            (g["label"], g["bonus"], g.get("where", ["text"]), compile_any(g["patterns"]))
            for g in cfg.get("groups", [])
        ]

    @staticmethod
    def _field(job: Job, where: str) -> str:
        if where == "company":
            return job.company or ""
        if where == "location":
            return job.location or ""
        return f"{job.title}\n{job.description}"

    def evaluate(self, job: Job) -> PriorityResult:
        tags, bonus = [], 0
        for label, points, where, rx in self.groups:
            if any(rx.search(self._field(job, w)) for w in where):
                tags.append(label)
                bonus += points
        return PriorityResult(min(bonus, self.max_bonus), tags)
