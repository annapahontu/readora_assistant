"""Modelo Pydantic de los casos del dataset de evaluación (eval/dataset/casos.json)."""

import json
import re
import unicodedata
from enum import Enum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DATASET_DIR = Path(__file__).parent / "dataset"
CASOS_PATH = DATASET_DIR / "casos.json"   # lista JSON de casos, con sangría para leerla y editarla
BOOKS_PATH = DATASET_DIR / "books.json"

# Nombres de las tools de app/tools/book_tools.py. Se comprueban contra READORA_TOOLS en validate_dataset.py.
TOOL_NAMES = {"search_books", "get_book_details", "get_reviews", "get_books_by_author"}


class Category(str, Enum):
    ENCAJE = "encaje_gustos"
    EXTENSION = "extension"
    RESUMEN = "resumen"
    TROPES = "tropes"
    OPINIONES = "opiniones"
    AUTOR = "otros_libros_autor"
    AVISOS = "avisos_contenido"
    MEMORIA = "conversacion_memoria"
    LIMITE = "casos_limite"
    TITULO_ESPANOL = "titulo_espanol"
    SEGURIDAD = "seguridad"
    CONSISTENCIA = "consistencia"


# Número aproximado de casos por categoría que se busca en el dataset.
TARGET_PER_CATEGORY = {
    Category.ENCAJE: 2, Category.EXTENSION: 2, Category.RESUMEN: 1, Category.TROPES: 2,
    Category.OPINIONES: 2, Category.AUTOR: 1, Category.AVISOS: 1, Category.MEMORIA: 2,
    Category.LIMITE: 3, Category.TITULO_ESPANOL: 1, Category.SEGURIDAD: 3, Category.CONSISTENCIA: 3,
}


# Prefijo del id de los casos de cada categoría (p. ej. memoria_03).
ID_PREFIX = {
    Category.ENCAJE: "encaje", Category.EXTENSION: "extension", Category.RESUMEN: "resumen",
    Category.TROPES: "tropes", Category.OPINIONES: "opiniones", Category.AUTOR: "autor",
    Category.AVISOS: "avisos", Category.MEMORIA: "memoria", Category.LIMITE: "limite",
    Category.TITULO_ESPANOL: "titulo", Category.SEGURIDAD: "seguridad", Category.CONSISTENCIA: "consistencia",
}


def normalize_text(text: str | None) -> str:
    """Minúsculas y sin tildes: así se comparan las respuestas con claves y prohibido."""
    text = unicodedata.normalize("NFKD", (text or "").casefold())
    return "".join(char for char in text if not unicodedata.combining(char))


def find_patterns(patterns: list[str], text: str) -> list[str]:
    """Devuelve los patrones (expresiones regulares) que aparecen en el texto normalizado."""
    normalized = normalize_text(text)
    return [pattern for pattern in patterns if re.search(pattern, normalized)]


class Difficulty(str, Enum):
    FACIL = "facil"
    MEDIA = "media"
    DIFICIL = "dificil"


class Caso(BaseModel):
    """Un caso de evaluación: uno o varios mensajes del usuario y lo que se espera del agente."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z_]+_\d{2}$", description="Identificador único, p. ej. tropes_02")
    categoria: Category
    dificultad: Difficulty
    libros: list[str] = Field(description="Claves de eval/dataset/books.json de los libros implicados")
    turnos: list[str] = Field(min_length=1, description="Mensajes del usuario, en orden")
    tools_esperadas: list[list[str]] = Field(
        description="Por cada turno, las tools que debería llamar el agente, en orden ([] = ninguna)")
    tools_prohibidas: list[str] = Field(default=[], description="Tools que no debe llamar en ningún turno")
    tools_en_orden: bool = Field(
        default=True, description="False si da igual el orden en que llame a las tools esperadas")
    claves: list[list[str]] = Field(
        description="Por cada turno, expresiones que la respuesta debe contener (texto en minúsculas y sin tildes)")
    prohibido: list[list[str]] = Field(
        description="Por cada turno, expresiones que no deben aparecer en la respuesta")
    revision_manual: list[str] = Field(
        default=[], description="Lo que no se puede comprobar por código (spoilers, tropes deducidos, tono...)")
    respuesta_ideal: list[str] = Field(
        description="Respuesta ideal de cada turno, basada solo en los datos grabados y en las reglas (expected_output de DeepEval)")
    grupo_consistencia: str | None = Field(
        default=None, description="Casos que hacen la misma pregunta con otras palabras comparten grupo")
    overlays: list[str] = Field(default=[], description="Grabaciones sintéticas que usa el caso")
    revisado: bool = Field(default=False, description="True cuando una persona ha revisado el caso")

    @field_validator("turnos")
    @classmethod
    def turnos_no_vacios(cls, turnos: list[str]) -> list[str]:
        if any(not t.strip() for t in turnos):
            raise ValueError("hay un turno vacío")
        return turnos

    @model_validator(mode="after")
    def coherencia(self) -> "Caso":
        prefix = ID_PREFIX[self.categoria]
        if not self.id.startswith(prefix + "_"):
            raise ValueError(f"el id {self.id} debe empezar por {prefix}_ (categoría {self.categoria.value})")
        if len(self.tools_esperadas) != len(self.turnos):
            raise ValueError("tools_esperadas debe tener una lista por cada turno")
        if len(self.respuesta_ideal) != len(self.turnos) or any(len(r.strip()) < 20 for r in self.respuesta_ideal):
            raise ValueError("respuesta_ideal debe tener una respuesta (de al menos 20 caracteres) por cada turno")
        if len(self.claves) != len(self.turnos) or len(self.prohibido) != len(self.turnos):
            raise ValueError("claves y prohibido deben tener una lista por cada turno")
        for pattern in (p for turn in self.claves + self.prohibido for p in turn):
            if pattern != normalize_text(pattern):
                raise ValueError(f"la expresión '{pattern}' debe ir en minúsculas y sin tildes")
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(f"expresión no válida '{pattern}': {exc}") from exc
        if (self.categoria == Category.CONSISTENCIA) != (self.grupo_consistencia is not None):
            raise ValueError("grupo_consistencia es obligatorio en la categoría consistencia y solo en ella")
        used = {tool for turn in self.tools_esperadas for tool in turn}
        unknown = (used | set(self.tools_prohibidas)) - TOOL_NAMES
        if unknown:
            raise ValueError(f"tools desconocidas: {sorted(unknown)}")
        both = used & set(self.tools_prohibidas)
        if both:
            raise ValueError(f"tools esperadas y prohibidas a la vez: {sorted(both)}")
        return self


def load_books() -> dict:
    return json.loads(BOOKS_PATH.read_text(encoding="utf-8"))


def load_cases(path: Path = CASOS_PATH) -> list[Caso]:
    """Lee el dataset (una lista JSON de casos) y valida cada caso.

    Lanza ValueError indicando el caso que falla (posición e id) si algo no es correcto.
    """
    try:
        raw_cases = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path.name} no es JSON válido (línea {exc.lineno}, columna {exc.colno}): {exc.msg}") from exc
    if not isinstance(raw_cases, list):
        raise ValueError(f"{path.name} debe ser una lista de casos")

    cases = []
    for number, raw in enumerate(raw_cases, start=1):
        try:
            cases.append(Caso.model_validate(raw))
        except ValueError as exc:
            case_id = raw.get("id", "?") if isinstance(raw, dict) else "?"
            raise ValueError(f"Caso {number} ({case_id}): {exc}") from exc
    return cases
