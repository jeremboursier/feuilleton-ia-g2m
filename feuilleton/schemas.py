"""Contrats JSON entre les agents (validés par Pydantic, jamais de parsing à la main)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- Auteur
class Segment(_Strict):
    voix: Literal["parent", "enfant"] = Field(description="parent = lu par l'adulte ; enfant = lu par l'enfant")
    personnage: str = Field(description="Nom du personnage qui parle, ou chaîne vide pour la narration")
    texte: str


class Scene(_Strict):
    n: int
    description: str = Field(description="Ce que montre l'illustration, sans texte dans l'image")
    personnages: list[str]


class Option(_Strict):
    id: int
    texte: str


class Draft(_Strict):
    accroche: str = Field(description="Phrase de la page 1, 12 mots maximum")
    segments: list[Segment]
    scenes_a_illustrer: list[Scene]
    options: list[Option]
    personnages_presents: list[str]
    fils_repris: list[str] = Field(description="Fils ouverts repris dans ce chapitre (texte exact)")
    enigme: str = Field(description="Petite énigme papier adaptée au niveau, liée à l'histoire")
    enigme_reponse: str
    resume: str = Field(description="Résumé du chapitre en 3 phrases maximum")

    def child_lines(self, hero: str | None = None) -> list[str]:
        return [s.texte for s in self.segments if s.voix == "enfant"]

    def full_text(self) -> str:
        return "\n".join(
            (f"{s.personnage} : {s.texte}" if s.personnage else s.texte) for s in self.segments
        )


# ---------------------------------------------------------------- Juge
class JudgeAnswer(_Strict):
    ok: bool
    raison: str


class Contradiction(_Strict):
    fait: int = Field(description="Numéro du fait contredit")
    phrase: str = Field(description="Phrase fautive, mot pour mot")


class CanonAnswer(_Strict):
    ok: bool = Field(description="true si AUCUNE contradiction")
    raison: str
    contradictions: list[Contradiction]


class JudgeVerdict(_Strict):
    envie: JudgeAnswer
    choix: JudgeAnswer
    canon: CanonAnswer
    caractere: JudgeAnswer
    options: JudgeAnswer
    age: JudgeAnswer
    fils: JudgeAnswer


# ---------------------------------------------------------------- Relecteur (sortie complète)
class Issue(BaseModel):
    critere: str
    agent_cible: str = "auteur"
    mesure: str = ""
    consigne: str


class MetricResult(BaseModel):
    nom: str
    ok: bool
    valeur: str
    cible: str
    consigne: str = ""


class Review(BaseModel):
    score: float
    score_code: float
    score_juge: float
    hard_fail: bool
    metrics: list[MetricResult]
    judge: JudgeVerdict
    issues: list[Issue]
    ok_criteria: list[str]


# ---------------------------------------------------------------- Contrôleur d'image
class TraitCheck(_Strict):
    trait: str
    ok: bool


class ImageCheck(_Strict):
    traits: list[TraitCheck]
    style_ok: bool
    texte_parasite: bool
    reconnaissable: bool
    remarque: str


# ---------------------------------------------------------------- Archiviste
class FactIn(_Strict):
    subject: str
    statement: str


class CharIn(_Strict):
    name: str
    role: str
    description: str
    voice: str
    visual_traits: list[str]


class WorldIn(_Strict):
    kind: Literal["lieu", "objet", "creature", "groupe", "autre"]
    name: str
    description: str


class ThreadIn(_Strict):
    description: str
    due_chapter: int


class RelIn(_Strict):
    a: str
    b: str
    delta: int = Field(description="-1 ou +1")
    raison: str


class CanonUpdate(_Strict):
    facts: list[FactIn]
    obsolete_fact_ids: list[int]
    new_characters: list[CharIn]
    new_world_elements: list[WorldIn]
    threads_opened: list[ThreadIn]
    threads_closed: list[str]
    relationship_changes: list[RelIn]


def strict_json_schema(model: type[BaseModel]) -> dict:
    """Schéma JSON sans $ref (inliné), additionalProperties:false partout, tout requis."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                return walk(dict(defs[name]))
            out = {k: walk(v) for k, v in node.items() if k not in ("title", "default")}
            if out.get("type") == "object" and "properties" in out:
                out["additionalProperties"] = False
                out["required"] = list(out["properties"].keys())
            return out
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(schema)
