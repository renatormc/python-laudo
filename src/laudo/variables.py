"""Typed variables of a laudo: the ``variaveis.json`` entry of the ``.lau`` file.

``{"cols": {"tipo": "inteiro", "valor": 2, "descricao": "..."}}``. The type is stored, not only
implied by the value, so that a number or a date left empty (``""``) keeps it. Plain values
(``{"cols": 2}``) are also read. ``context.txt`` (``name = value`` lines) is the older format.
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal

from .errors import LaudoError

type JsonValue = str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]

TEXT = "texto"
LONG_TEXT = "texto_longo"
INTEGER = "inteiro"
DECIMAL = "decimal"
BOOLEAN = "logico"
DATE = "data"
LIST = "lista"
JSON = "json"
KINDS = {
    TEXT: "Texto",
    LONG_TEXT: "Texto longo",
    INTEGER: "Número inteiro",
    DECIMAL: "Número decimal",
    BOOLEAN: "Sim/Não",
    DATE: "Data",
    LIST: "Lista",
    JSON: "JSON",
}
_THOUSANDS = re.compile(r"[+-]?\d{1,3}(\.\d{3})+")


@dataclass(frozen=True)
class Variable:
    kind: str = TEXT
    value: JsonValue = ""
    description: str = ""


def _is_date(text: str) -> bool:
    try:
        datetime.strptime(text, "%d/%m/%Y")
    except ValueError:
        return False
    return True


def _fits(kind: str, value: JsonValue) -> bool:
    if kind in (INTEGER, DECIMAL, DATE) and value == "":
        return True
    match kind:
        case "texto":
            return isinstance(value, str) and "\n" not in value
        case "texto_longo":
            return isinstance(value, str)
        case "inteiro":
            return isinstance(value, int) and not isinstance(value, bool)
        case "decimal":
            return isinstance(value, int | float) and not isinstance(value, bool)
        case "logico":
            return isinstance(value, bool)
        case "data":
            return isinstance(value, str) and _is_date(value)
        case "lista":
            return isinstance(value, list) and all(isinstance(v, str) and "\n" not in v for v in value)
    return kind == JSON


def make_variable(value: JsonValue, current: Variable | None = None) -> Variable:
    """``value`` with the type (and description) of ``current`` when it fits, else with its natural type."""
    if current is not None and _fits(current.kind, value):
        return replace(current, value=value)
    # TEXT first: "" also fits an empty number
    kind = next(k for k in (TEXT, LONG_TEXT, BOOLEAN, INTEGER, DECIMAL, LIST, JSON) if _fits(k, value))
    return Variable(kind, value, current.description if current is not None else "")


# ---------------------------------------------------------------- form text
def to_text(variable: Variable) -> str:
    """The value as typed in the form."""
    value = variable.value
    match variable.kind:
        case "decimal" if isinstance(value, int | float):
            return format(Decimal(repr(value)), "f").replace(".", ",")
        case "logico":
            return "Sim" if value else "Não"
        case "lista" if isinstance(value, list):
            return "\n".join(str(v) for v in value)
        case "json":
            return json.dumps(value, ensure_ascii=False)
    return str(value)


def from_text(kind: str, text: str) -> JsonValue:
    """The value of what was typed; raises ValueError (message for the user) when it is not of ``kind``."""
    if kind == LONG_TEXT:
        return text
    text = text.strip()
    match kind:
        case "logico":
            return text.lower() in ("sim", "s", "true", "1")
        case "lista":
            return [line.strip() for line in text.splitlines() if line.strip()]
        case "json":
            try:
                return json.loads(text)
            except json.JSONDecodeError as e:
                raise ValueError(f"JSON inválido: {e}.") from e
    if kind == TEXT or not text:
        return text
    if kind == INTEGER:
        digits = text.replace(".", "") if _THOUSANDS.fullmatch(text) else text
        if not re.fullmatch(r"[+-]?\d+", digits):
            raise ValueError(f"Não é um número inteiro: {text!r}.")
        return int(digits)
    if kind == DECIMAL:
        if _THOUSANDS.fullmatch(text):
            raise ValueError(f"Valor ambíguo: {text!r}. Use vírgula para os decimais e nenhum ponto de milhar.")
        number = text.replace(".", "").replace(",", ".") if "," in text else text
        if not re.fullmatch(r"[+-]?\d+(\.\d+)?", number):
            raise ValueError(f"Não é um número: {text!r}.")
        return float(number)
    if not _is_date(text):
        raise ValueError(f"Não é uma data: {text!r}. Use dd/mm/aaaa.")
    return text


# ---------------------------------------------------------------- variaveis.json
def parse_variables(text: str) -> dict[str, Variable]:
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise LaudoError(f"As variáveis (variaveis.json) não são um JSON válido: {e}") from e
    if not isinstance(data, dict):
        raise LaudoError('O variaveis.json deve ter a forma {"nome": valor, ...}.')
    result: dict[str, Variable] = {}
    for name, item in data.items():
        if isinstance(item, dict) and "valor" in item and str(item.get("tipo")) in KINDS:
            result[name] = make_variable(item["valor"], Variable(item["tipo"], "", str(item.get("descricao") or "")))
        else:
            result[name] = make_variable(item)
    return result


def render_variables(variables: Mapping[str, Variable]) -> str:
    data: dict[str, JsonValue] = {}
    for name, var in variables.items():
        data[name] = {"tipo": var.kind, "valor": var.value} | ({"descricao": var.description} if var.description else {})
    try:
        return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    except (TypeError, ValueError) as e:
        raise LaudoError(f"Valor de variável inválido (use texto, número, booleano, lista ou dicionário): {e}") from e


def plain_values(variables: Mapping[str, Variable]) -> dict[str, JsonValue]:
    return {name: var.value for name, var in variables.items()}


class _TextList(list[JsonValue]):
    """A list written directly in the document (``{{ pessoas }}``) reads "Ana, Rui", not "['Ana', 'Rui']"."""

    def __str__(self) -> str:
        return ", ".join(str(v) for v in self)


def template_values(variables: Mapping[str, Variable]) -> dict[str, JsonValue]:
    """What the template and the texts get."""
    return {
        name: _TextList(var.value) if var.kind == LIST and isinstance(var.value, list) else var.value
        for name, var in variables.items()
    }


# ---------------------------------------------------------------- context.txt
def parse_context_txt(text: str) -> dict[str, Variable]:
    """Variables of the older format: all texts (guessing types would drop zeros of codes such as
    ``007``). The comment right above a variable becomes its description."""
    result: dict[str, Variable] = {}
    comments: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#"):
            comments.append(line.lstrip("# ").strip())
            continue
        key, equals, value = line.partition("=")
        if equals and key.strip():
            result[key.strip()] = Variable(TEXT, value.strip(), " ".join(c for c in comments if c))
        comments = []
    return result
