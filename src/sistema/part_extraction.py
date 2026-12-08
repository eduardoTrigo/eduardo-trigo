"""Extracción local de lecturas claras a partir de una transcripción."""

import math
import re
import unicodedata
from bisect import bisect_right
from dataclasses import dataclass, field

from planta_contrato import FilaParte


_CORTOS = {
    palabra: valor for valor, palabra in enumerate(
        "cero uno dos tres cuatro cinco seis siete ocho nueve diez "
        "once doce trece catorce quince dieciseis diecisiete dieciocho "
        "diecinueve veinte veintiuno veintidos veintitres veinticuatro "
        "veinticinco veintiseis veintisiete veintiocho veintinueve".split()
    )
}
_CORTOS.update({"un": 1, "una": 1, "veintiun": 21, "veintiuna": 21})
_DECENAS = dict(zip(
    "treinta cuarenta cincuenta sesenta setenta ochenta noventa".split(),
    range(30, 100, 10),
))
_CENTENAS = {"cien": 100, "ciento": 100}
for _valor, _palabra in enumerate(
    "doscientos trescientos cuatrocientos quinientos seiscientos "
    "setecientos ochocientos novecientos".split(), start=2,
):
    _CENTENAS[_palabra] = _CENTENAS[_palabra[:-2] + "as"] = _valor * 100

_PALABRAS = "|".join(sorted(
    _CORTOS.keys() | _DECENAS.keys() | _CENTENAS.keys() | {"mil"}, key=len, reverse=True
))
_NUMERAL = rf"(?:[+-]?\d+(?:[.,]\d+)*|{_PALABRAS})\b"
_NUMEROS = re.compile(
    rf"(?<![\w-])(?:menos\s+)?{_NUMERAL}(?:\s+(?:(?:y|con|coma|punto)\s+)?{_NUMERAL})*"
    rf"(?:\s+y\s+medio\b)?"
)
_FRASES = re.compile(r"[!?;\n]+|(?<!\d)\.|\.(?!\d)")
_LIMITE_FOTO = r"(?:^|,|\b(?:y|e|o|u|ni|pero)\b)"
_ANTES_DE_TOMA = r"(?:(?:tambien|ademas)\s+)?"
_DUDA_FOTO = r"\b(?:no(?:\s+se\s+si)?|nunca|jamas|quizas|creo\s+que|tal\s+vez)\s+"
_VERBO_FOTO = r"\b(?:le\s+)?(?:saque|tome|adjunte|dejo|saco|tomo|adjunto)\s+"
_MENCION_FOTO = re.compile(
    rf"(?:(?P<limite>{_LIMITE_FOTO})\s*)?{_ANTES_DE_TOMA}(?P<duda>{_DUDA_FOTO})?"
    rf"(?P<toma>{_VERBO_FOTO})?\b"
    r"(?:(?P<cantidad>una|otra|la|las|unas|otras|dos|tres|varias|algunas|[1-9]\d*)\s+)?"
    r"(?P<nombre>foto(?:grafia)?s?)\b"
    rf"|{_LIMITE_FOTO}\s*{_ANTES_DE_TOMA}(?P<duda_elipsis>{_DUDA_FOTO})?(?:{_VERBO_FOTO})?"
    r"(?P<elipsis>otra)\b(?=\s+(?:de|del)\b|\s*(?:,|$))"
)
_DUDA = r"no\s+se\s+si|mas\s+o\s+menos|aproximadamente|alrededor\s+de|quizas|tal\s+vez|creo(?:\s+que)?"
_INCERTIDUMBRE = re.compile(rf"\b(?:no|entre|{_DUDA})\b")
_DUDA_CUALITATIVA = re.compile(rf"\b(?:{_DUDA})\b")
_LUGAR = (
    r"\b(?:(?:cerca|al\s+lado|detras|delante|debajo|encima|alrededor|enfrente|"
    r"en\s+las\s+inmediaciones)\s+del?|(?:junto|frente|proxim[oa])\s+al?|donde)\s+"
)
_LUGAR_RE = re.compile(_LUGAR)
_UBICACION_FOTO = re.compile(rf"{_LUGAR}[^,]*")
_COORDINACION_ESPACIAL = re.compile(r"\b(?:y|e|o|u|ni)\b")
_UNIDADES = {
    "kilo": "kg/cm2", "kilos": "kg/cm2", "kilogramos": "kg/cm2", "kg/cm2": "kg/cm2",
    "psi": "psi", "libras": "psi", "libra": "psi", "lb": "psi", "bar": "bar", "bares": "bar",
    "degc": "degC", "°c": "degC", "grados": "degC", "grados celsius": "degC",
    "m": "m", "metro": "m", "metros": "m", "m3/d": "m3/d",
    "gotas por minuto": "gotas/min", "gotas/min": "gotas/min",
}
_UNIDAD = re.compile(r"(?<!\w)(?:" + "|".join(
    re.escape(u) for u in sorted(_UNIDADES, key=len, reverse=True)
) + r")(?!\w)")
_CORREAS = r"correas\b"
_VISOR = r"(?:visor\s+de\s+aceite|aceite\s+en\s+el\s+visor)\b"
_PRESIONES = {"kg/cm2", "psi", "bar"}
_PRESION_EN_KG = {"kg/cm2": 1.0, "psi": 1 / 14.2233, "bar": 1 / 0.980665}
_CUANTITATIVAS = (
    ("presion_descarga_local", "bomba", "descarga", _PRESIONES),
    ("presion_succion", "bomba", "succion", _PRESIONES),
    ("presion_diferencial", "filtro", "diferencial", _PRESIONES),
    ("temperatura_rodamiento_ir", "bomba", "rodamiento", {"degC"}),
    ("temperatura_motor_ir", "bomba", "motor", {"degC"}),
    ("nivel", "tanque", "nivel", {"m"}),
    ("caudal", "caudalimetro", "caudal", {"m3/d"}),
)
_NOMBRES_TERMICOS = tuple(n for v, _, n, _ in _CUANTITATIVAS if v.startswith("temperatura_"))
_COMPONENTES_TERMICOS = "(?:" + "|".join(_NOMBRES_TERMICOS) + r")\b"
_VARIABLE_MEDIDA = "(?:" + "|".join(n for _, _, n, _ in _CUANTITATIVAS) + r")\b"
_PATRONES_MEDIDA = {n: re.compile(rf"\b{n}\b") for _, _, n, _ in _CUANTITATIVAS}
_PATRONES_MEDIDA["nivel"] = re.compile(r"\b(?:nivel|m|metros?)\b")
_PATRONES_MEDIDA["motor"] = re.compile(r"\b(?:temperatura del motor|motor)\b")
_SUFIJO_CANTIDAD = re.compile(rf"\s+(?:{_UNIDAD.pattern}\s+)?(?:del?\s+)?{_VARIABLE_MEDIDA}")
_GOTEO = re.compile(r"\b(?:gotea|goteando|goteo|pierde|chorrea)\b")
_ESTADO_EQUIPO = r"(?:parad[ao]|disparad[ao]|no\s+arranca)\b"
_RUIDO = r"(?:golpeteo|ruido|suena)\b"
_VIBRACION = r"(?:vibracion|vibra|vibrando)\b"
_CUALITATIVAS = (
    ("estado_correas", rf"\b{_CORREAS}"),
    ("nivel_aceite_visor", rf"\b{_VISOR}"),
    ("estado", rf"\b{_ESTADO_EQUIPO}"),
    ("goteo_empaquetadura", rf"^(?=.*\bempaquetadura\b).*{_GOTEO.pattern}"),
    ("ruido", rf"\b{_RUIDO}"),
    ("vibracion", rf"\b{_VIBRACION}"),
)
_ARTICULO = r"(?:(?:el|la|las)\s+)?"
_CONECTOR = r"(?:y|e|o|u|ni|pero)"
_SEPARADOR = re.compile(rf"(?:(?P<coma>(?<!\bmenos)(?:(?<!\d),|,(?!\d)))\s*|\s+)"
                       rf"(?:(?P<nexo>{_CONECTOR})\s+)?")
_TEMA_CUALITATIVO = re.compile(rf"{_ARTICULO}(?:{_CORREAS}|{_VISOR})")
_POSESION_SIN_ESTADO = re.compile(rf"(?:tiene|presenta)\s+{_TEMA_CUALITATIVO.pattern}")
_VISOR_BAJO = re.compile(rf"\s*(?:(?:tiene|presenta)\s+)?{_ARTICULO}{_VISOR}(?:\s+esta)?\s+bajo")
_ESTADO_NOMINAL = re.compile(r"\s+(?!(?:de|del|o|u|y|e|ni|pero)\b)\w")
_VERBO_ESTADO = re.compile(r"\s+(?:no\s+)?(?:estan?|estaban?|quedan?|quedaron|siguen?|se\s+ven?)\b")
_COMPONENTE = rf"(?:{_COMPONENTES_TERMICOS}|{_CORREAS}|{_VISOR})"
_DISYUNCIONES = {"o", "u", "ni"}
_LISTA_COMPONENTES = rf"{_ARTICULO}{_COMPONENTE}(?:(?:,\s*(?:{_CONECTOR}\s+)?|\s+{_CONECTOR}\s+){_ARTICULO}{_COMPONENTE})*"
_COMPLEMENTO_COMPONENTES = re.compile(rf"\b(?:en|del?|sobre|entre|por|con)\s+{_LISTA_COMPONENTES}")
_ENLACE = re.compile(r"\b(?:a|al|bajo|con|de|del|desde|el|en|entre|hacia|hasta|la|las|para|por|que|sin|sobre|tras|un|una)\s*$")
_INDICIO_CUALITATIVO = re.compile(
    "|".join(p for v, p in _CUALITATIVAS if v != "goteo_empaquetadura") + "|" + _GOTEO.pattern
)
_CABECERA_MEDIDA = re.compile(rf"{_ARTICULO}(?:(?:temperatura|presion)(?:\s+del?)?\s+)?"
                            rf"(?P<nombre>{_VARIABLE_MEDIDA})")
_CABECERA_GENERICA = re.compile(rf"{_ARTICULO}(?:temperatura|presion)\b")
_TEMAS_TERMICOS = re.compile(rf"{_ARTICULO}{_COMPONENTES_TERMICOS}"
                           rf"(?:\s+{_CONECTOR}\s+{_ARTICULO}{_COMPONENTES_TERMICOS})?")
_MARCA_MEDIDA = re.compile(rf"\s+(?:(?:a|en|no|entre|{_DUDA})\b|"
                          rf"(?:esta|estaba|midio|mide|me\s+dio|se\s+midio|medio|marca|marco|indico|indica|dio)\b"
                          rf"|(?:menos\s+)?{_NUMERAL})")
_VERBO_MAGNITUD_TERMICA = re.compile(
    r"\s+(?:no\s+)?(?:tiene|tenia|da|daba|registra|registro|alcanza|alcanzo|presenta|quedo|quedaba)\b"
    rf"(?:\s+(?:a|en|entre|{_DUDA})\b)*\s*"
)
_FIN_MAGNITUD_TERMICA = re.compile(rf"\s*(?:$|,|{_CONECTOR}\b)")
_INICIO_OBSERVACION = re.compile(
    rf"(?:no\s+)?(?:(?:(?:hace|hay|tiene|se\s+escucha)\s+(?:un\s+)?)?{_RUIDO}|{_VIBRACION}"
    rf"|{_ESTADO_EQUIPO}|(?:sigue\s+)?{_GOTEO.pattern}|(?:tiene|presenta)\s+{_TEMA_CUALITATIVO.pattern})"
)
_PREFIJO_LECTURA = re.compile(rf"(?:que\s+)?(?:(?:{_DUDA})\s+)?")
_INICIO_NUMERO = re.compile(rf"(?:(?:no|entre)\s+)?(?P<numero>(?:menos\s+)?{_NUMERAL})")
_PREDICADO_GENERAL = re.compile(r"(?:no\s+)?(?:esta|estaba|tiene|hace|arranca|me\s+dio|dio|medio|marco)\b")
_ESPACIOS = re.compile(r"\s*")


@dataclass(frozen=True)
class ResultadoExtraccion:
    filas: list[FilaParte]
    pendiente: bool
    dudas: list[dict] = field(default_factory=list)
    no_interpretada: bool = False
    segmentos_no_interpretados: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class MencionFoto:
    inicio: int
    fin: int
    delimita_clausula: bool
    dudosa: bool
    plural: bool


def normalizar_texto(texto: str) -> str:
    return "".join(
        letra for letra in unicodedata.normalize("NFKD", texto.casefold())
        if not unicodedata.combining(letra)
    )


def oraciones_con_fotos(texto: str):
    """Detecta las menciones antes de separar sus complementos."""
    antecedente = False
    for original in _FRASES.split(texto):
        normal = normalizar_texto(original)
        menciones = []
        for encontrada in _MENCION_FOTO.finditer(normal):
            elipsis = encontrada["elipsis"] is not None
            if elipsis and not antecedente:
                continue
            menciones.append(MencionFoto(
                inicio=encontrada.start(), fin=encontrada.end(),
                delimita_clausula=elipsis or encontrada["limite"] is not None or encontrada["toma"] is not None,
                dudosa=bool(encontrada["duda"] or encontrada["duda_elipsis"]),
                plural=(encontrada["nombre"] or "").endswith("s")
                or encontrada["cantidad"] not in {None, "una", "otra", "la", "1"},
            ))
            antecedente = True
        yield original, normal, menciones


def excluir_referencias_espaciales(texto: str, referencias: re.Pattern) -> str | None:
    """Excluye ubicaciones. Devuelve None cuando no se puede delimitar su alcance."""
    otro_lugar = re.compile(r"\s*(?:(?:de|del|a|al)\s+)?" + referencias.pattern + r"\s*")
    for lugar in _UBICACION_FOTO.finditer(texto):
        principal, *coordinados = _COORDINACION_ESPACIAL.split(lugar[0])
        if len(referencias.findall(principal)) > 1 or any(not otro_lugar.fullmatch(tramo) for tramo in coordinados):
            return None
    return _UBICACION_FOTO.sub(" ", texto)


def _entero(tokens: list[str]) -> int | None:
    if not tokens:
        return None
    if len(tokens) == 1 and tokens[0].lstrip("+-").isdigit():
        return int(tokens[0])
    if "mil" in tokens:
        antes = tokens.index("mil")
        miles = _entero(tokens[:antes]) if antes else 1
        resto = _entero(tokens[antes + 1:]) if tokens[antes + 1:] else 0
        if miles is not None and resto is not None and 0 < miles < 1000 and 0 <= resto < 1000:
            return miles * 1000 + resto
        return None
    if tokens[0] in _CENTENAS:
        resto = _entero(tokens[1:]) if len(tokens) > 1 else 0
        return _CENTENAS[tokens[0]] + resto if resto is not None and 0 <= resto < 100 else None
    if len(tokens) == 1:
        return _CORTOS.get(tokens[0], _DECENAS.get(tokens[0]))
    if len(tokens) == 3 and tokens[0] in _DECENAS and tokens[1] == "y":
        unidad = _CORTOS.get(tokens[2], 0)
        if 1 <= unidad <= 9:
            return _DECENAS[tokens[0]] + unidad
    return None


def interpretar_numero(texto: str, decimal_implicito: bool = False) -> float | None:
    if texto.startswith("menos "):
        magnitud = texto[6:].lstrip()
        if magnitud.startswith(("+", "-", "menos ")):
            return None
        valor = interpretar_numero(magnitud, decimal_implicito)
        return -valor if valor is not None else None
    grupos = re.fullmatch(r"[+-]?\d{1,3}(?:(?:\.\d{3})+)(?:,\d+)?", texto)
    grupos_ingles = re.fullmatch(r"[+-]?\d{1,3}(?:(?:,\d{3})+)(?:\.\d+)?", texto)
    if grupos and ("," in texto or texto.count(".") > 1):
        texto = texto.replace(".", "")
    elif grupos_ingles and ("." in texto or texto.count(",") > 1):
        texto = texto.replace(",", "")
    elif re.fullmatch(r"[+-]?\d+[.,]\d{3}", texto):
        return None  # Un único separador puede ser decimal o de miles.
    if re.fullmatch(r"[+-]?\d+(?:[.,]\d+)?", texto):
        valor = float(texto.replace(",", "."))
        return valor if math.isfinite(valor) else None
    tokens = texto.split()
    if tokens[-2:] == ["y", "medio"]:
        entero = _entero(tokens[:-2])
        return entero + 0.5 if entero is not None else None
    for indice, token in enumerate(tokens):
        if token in {"con", "coma", "punto"}:
            entero = _entero(tokens[:indice])
            decimales = [_entero([t]) for t in tokens[indice + 1:]]
            if entero is not None and decimales and all(d is not None and 0 <= d < 10 for d in decimales):
                return float(f"{entero}.{''.join(str(d) for d in decimales)}")
            return None
    entero = _entero(tokens)
    if entero is not None:
        return float(entero)
    if decimal_implicito and len(tokens) == 2:
        primero, segundo = (_entero([t]) for t in tokens)
        if primero is not None and segundo is not None and 0 <= segundo < 10:
            return primero + (-segundo if tokens[0].startswith("-") else segundo) / 10
    return None


def _sensores(catalogo):
    return {(x["tag"], x["variable"]): x["unidad"] for x in catalogo.get("sensores", [])}


def _variables_cualitativas(clausula):
    variables = [variable for variable, patron in _CUALITATIVAS if re.search(patron, clausula)]
    if len(variables) < 2 or not {"ruido", "vibracion"}.intersection(variables):
        return variables
    # En una observación de ruido o vibración, el complemento localiza el síntoma.
    sin_componentes = _COMPLEMENTO_COMPONENTES.sub(" ", clausula)
    return [variable for variable, patron in _CUALITATIVAS
            if variable in variables and re.search(patron, sin_componentes)]


def _fila(clausula, equipo, sensores, candidatos=()):
    clausula = re.sub(r"(\b(?:me dio|medio)\s+0)-(\d)(?=\s+de diferencial\b)", r"\1.\2", clausula)
    numeros = list(_NUMEROS.finditer(clausula))
    cualitativas = _variables_cualitativas(clausula)
    if "goteo_empaquetadura" not in cualitativas and _GOTEO.search(clausula):
        return None, True
    if cualitativas:
        # Una cláusula indivisible con indicios de varias filas conserva la evidencia para revisión.
        if (len(cualitativas) > 1 or _DUDA_CUALITATIVA.search(clausula)
                or _TEMA_CUALITATIVO.fullmatch(clausula) or _POSESION_SIN_ESTADO.fullmatch(clausula)
                or any(n.group() not in {"un", "una"} for n in numeros)):
            return None, True
        if equipo is None:
            if len(candidatos) > 1:
                return None, {
                    "tipo": "equipo", "clausula": clausula, "opciones": [e["tag"] for e in candidatos],
                }
            return None, True
        return FilaParte(tag=equipo["tag"], variable=cualitativas[0], observacion=clausula), False
    detectadas = [medida for medida in _CUANTITATIVAS if _PATRONES_MEDIDA[medida[2]].search(clausula)]
    candidatas = [medida for medida in detectadas if equipo is None or equipo.get("tipo") == medida[1]]
    lectura_simple = re.fullmatch(r"(?:esta\s+)?en\s+.+", clausula)
    if (
        equipo is None and len(candidatos) > 1 and len(numeros) == 1
        and not _INCERTIDUMBRE.search(clausula) and (candidatas or lectura_simple)
    ):
        tipos = {tipo for _, tipo, _, _ in detectadas}
        opciones = [e["tag"] for e in candidatos if not tipos or e.get("tipo") in tipos]
        if len(opciones) > 1:
            return None, {"tipo": "equipo", "clausula": clausula, "opciones": opciones}
    if not candidatas:
        return None, bool(numeros or detectadas or _CABECERA_GENERICA.match(clausula))
    if equipo is None or len(candidatas) != 1 or len(numeros) != 1 or _INCERTIDUMBRE.search(clausula):
        return None, True

    variable, _, nombre, permitidas = candidatas[0]
    numero = numeros[0]
    if nombre in _NOMBRES_TERMICOS and (cabecera := _CABECERA_MEDIDA.match(clausula)):
        verbo = _VERBO_MAGNITUD_TERMICA.match(clausula, cabecera.end())
        if verbo and not _magnitud_termica(clausula, verbo.end()):
            return None, True
    if re.search(r"\bmenos\b", clausula[:numero.start()] + " " + clausula[numero.end():]):
        return None, True
    dicho = numero.group()
    valor = interpretar_numero(dicho, variable in {"presion_diferencial", "nivel"})
    if valor is None:
        return None, True

    explicitas = {_UNIDADES[m.group()] for m in _UNIDAD.finditer(clausula)}
    unidad = None
    if len(explicitas) == 1:
        unidad = next(iter(explicitas))
    elif not explicitas:
        sufijo = clausula[numeros[0].end():].strip()
        if not sufijo or re.match(r"(?:de\b|y\s+medio\b)", sufijo) or _PATRONES_MEDIDA[nombre].match(sufijo):
            if variable == "presion_descarga_local":
                unidad = equipo.get("manometro_local", {}).get("unidad")
            else:
                unidad = sensores.get((equipo["tag"], variable))
    lectura = {
        "tag": equipo["tag"], "variable": variable, "valor": valor,
        "unidad": unidad if unidad in permitidas else None, "clausula": clausula,
    }
    decimal_explicito = re.search(r"[.,]|\b(?:con|coma|punto)\b", dicho)
    if variable == "presion_diferencial" and valor >= 10 and valor.is_integer() and not decimal_explicito:
        if valor < 100:
            return None, lectura | {"tipo": "valor", "alternativas": [valor, valor / 10]}
        return None, True
    if lectura["unidad"] is None:
        return None, lectura | {"tipo": "unidad"}
    return FilaParte(tag=equipo["tag"], variable=variable, valor=valor, unidad=unidad), False


def lectura_del_equipo(clausula: str, equipo: dict, catalogo: dict):
    return _fila(clausula, equipo, _sensores(catalogo))


def unidad_de_variable(variable: str, unidad: str) -> bool:
    return any(codigo == variable and unidad in permitidas
               for codigo, _, _, permitidas in _CUANTITATIVAS)


def indexar_aliases(catalogo: dict) -> dict:
    """Agrupa los equipos por tag o alias. Conserva los alias compartidos."""
    alias = {}
    for equipo in catalogo["equipos"]:
        for nombre in [equipo["tag"], *equipo.get("nombres", [])]:
            alias.setdefault(normalizar_texto(nombre), {})[equipo["tag"]] = equipo
    return alias


def normalizar_unidad(texto: str) -> str | None:
    return _UNIDADES.get(normalizar_texto(texto.strip()))


def convertir_presion(valor: float, origen: str, destino: str) -> float | None:
    if origen in _PRESION_EN_KG and destino in _PRESION_EN_KG:
        return valor * _PRESION_EN_KG[origen] / _PRESION_EN_KG[destino]
    return None


def lecturas_equivalentes(primera: FilaParte, segunda: FilaParte) -> bool:
    if primera == segunda:
        return True
    if primera.valor is None or segunda.valor is None or primera.unidad == segunda.unidad:
        return False
    convertido = convertir_presion(segunda.valor, segunda.unidad, primera.unidad)
    return convertido is not None and math.isclose(primera.valor, convertido, rel_tol=1e-6)


def unidad_compatible(anterior: str | None, nueva: str) -> bool:
    return anterior == nueva or (anterior in _PRESIONES and nueva in _PRESIONES)


def interpretar_medicion(
    texto: str, variable: str, *, valor_explicito: bool = False
) -> tuple[float, str | None] | None:
    """Lee una medición completa de una corrección, con unidad opcional."""
    unidades = list(_UNIDAD.finditer(texto))
    if len(unidades) > 1 or (unidades and unidades[0].end() != len(texto)):
        return None
    unidad = None
    if unidades:
        unidad = _UNIDADES[unidades[0].group()]
        texto = texto[:unidades[0].start()].strip()
    valor = interpretar_numero(texto, variable in {"presion_diferencial", "nivel"})
    if valor is None or (not valor_explicito and variable == "presion_diferencial"
                         and valor >= 10 and valor.is_integer()):
        return None
    return valor, unidad


def _inicios_de_cantidad(texto, numeros):
    return {n.start() for n in numeros if _SUFIJO_CANTIDAD.match(texto, n.end())}


def _termina_en_medicion(texto, numero, fin):
    return numero == fin or bool(
        _UNIDAD.fullmatch(texto, _ESPACIOS.match(texto, numero, fin).end(), fin)
        or _SUFIJO_CANTIDAD.fullmatch(texto, numero, fin)
    )


def _magnitud_termica(texto, inicio):
    numero = _NUMEROS.match(texto, inicio)
    if numero is None:
        return False
    # Una cantidad sin unidad al final de la cláusula queda para aclaración.
    unidad = _UNIDAD.match(texto, _ESPACIOS.match(texto, numero.end()).end())
    return bool((unidad and _UNIDADES[unidad.group()] == "degC")
                or _FIN_MAGNITUD_TERMICA.match(texto, numero.end()))


def _inicio_lectura(texto, posicion, cantidades=None):
    """Clasifica un comienzo posible. El contexto decide si constituye un corte."""
    posicion = _PREFIJO_LECTURA.match(texto, posicion).end()
    if _INICIO_OBSERVACION.match(texto, posicion):
        return "observacion"
    tema = _TEMA_CUALITATIVO.match(texto, posicion)
    if tema:
        if _VERBO_ESTADO.match(texto, tema.end()):
            return "observacion"
        return "estado" if _ESTADO_NOMINAL.match(texto, tema.end()) else "tema"
    cabecera = _CABECERA_MEDIDA.match(texto, posicion)
    if cabecera:
        termicos = _TEMAS_TERMICOS.match(texto, posicion)
        fin = termicos.end() if termicos else cabecera.end()
        if cabecera["nombre"] in _NOMBRES_TERMICOS and (verbo := _VERBO_MAGNITUD_TERMICA.match(texto, fin)):
            return "medicion" if _magnitud_termica(texto, verbo.end()) else "tema"
        return "medicion" if _MARCA_MEDIDA.match(texto, fin) else "tema"
    if _CABECERA_GENERICA.match(texto, posicion):
        return "tema"
    magnitud = _INICIO_NUMERO.match(texto, posicion)
    if magnitud and (cantidades is None or magnitud.start("numero") in cantidades):
        return "magnitud"
    if _PREDICADO_GENERAL.match(texto, posicion):
        return "predicado"
    return None


def _inicio_despues_de_equipo(texto, posicion):
    espacio = _ESPACIOS.match(texto, posicion)
    return _inicio_lectura(texto, espacio.end())


def separar_complemento_foto(complemento, referencias, *, exigir_inicio_lectura=False):
    """Delimita el objetivo de una foto y la lectura que la sigue."""
    cantidades = _inicios_de_cantidad(complemento, _NUMEROS.finditer(complemento))
    limite = next((equipo.end() for equipo in referencias.finditer(complemento)
                   if _inicio_despues_de_equipo(complemento, equipo.end()) not in {None, "tema"}),
                  len(complemento))
    for corte in _SEPARADOR.finditer(complemento, 0, limite):
        if corte.end() == limite:
            break
        if (not (corte["coma"] or corte["nexo"]) or corte["nexo"] in _DISYUNCIONES
                or _LUGAR_RE.match(complemento, corte.end())):
            continue
        equipo = referencias.match(complemento, corte.end())
        if equipo:
            tipo = _inicio_despues_de_equipo(complemento, equipo.end())
        else:
            tipo = _inicio_lectura(complemento, corte.end(), None if corte["coma"] else cantidades)
        if tipo not in {None, "tema"} or (corte["coma"] and not exigir_inicio_lectura):
            return complemento[:corte.start()], complemento[corte.end():].strip()
    return complemento[:limite], complemento[limite:].strip()


def _fragmentos_de_oracion(oracion, referencias, menciones):
    """Devuelve texto de lectura y, tras una foto, sus referencias directas de equipo."""
    tomas = [m for m in menciones if m.delimita_clausula]
    if not tomas:
        yield oracion, None
        return
    yield oracion[:tomas[0].inicio].strip(), None
    alias = referencias.pattern
    sujeto_foto = re.compile(rf"\b(?:de|del|a)\s+(?P<sujeto>{alias}(?:\s+(?:y|e|o|u|/)\s+{alias})*)\s*$")
    sujetos = []
    for indice, toma in enumerate(tomas):
        fin = tomas[indice + 1].inicio if indice + 1 < len(tomas) else len(oracion)
        referencia, lectura = separar_complemento_foto(oracion[toma.fin:fin], referencias)
        directa = excluir_referencias_espaciales(referencia, referencias) if not toma.dudosa else None
        if directa and (sujeto := sujeto_foto.search(directa.rstrip(" ,"))):
            sujetos.extend(referencias.findall(sujeto["sujeto"]))
        if lectura:
            yield lectura, sujetos
            sujetos = []


def _clausulas_del_equipo(fragmento):
    numeros = list(_NUMEROS.finditer(fragmento))
    fines_numericos = [n.end() for n in numeros]
    cantidades = _inicios_de_cantidad(fragmento, numeros)
    indicios = [m.start() for m in _INDICIO_CUALITATIVO.finditer(fragmento)]
    complementos = list(_COMPLEMENTO_COMPONENTES.finditer(fragmento))
    fines_complementos = [m.end() for m in complementos]
    inicio = 0
    for corte in _SEPARADOR.finditer(fragmento):
        coma, nexo = corte["coma"], corte["nexo"]
        fin = corte.start()
        indice = bisect_right(fines_numericos, fin)
        if indice < len(numeros) and numeros[indice].start() < fin:
            continue  # El separador pertenece a un numeral hablado.
        tipo = _inicio_lectura(fragmento, corte.end(), cantidades)
        if not coma and (tipo is None or nexo in _DISYUNCIONES):
            continue
        complemento = bisect_right(fines_complementos, fin)
        continua_complemento = tipo == "tema" or (tipo == "estado" and not coma and not nexo)
        if continua_complemento and complemento < len(complementos):
            tramo = complementos[complemento]
            if tramo.start() >= inicio and tramo.start() < fin and tramo.end() > corte.end():
                continue
        if not coma and not _independiente(fragmento, inicio, fin, tipo, nexo,
                                           numeros[indice - 1] if indice else None, indicios):
            continue
        yield fragmento[inicio:fin].strip()
        inicio = corte.end()
    yield fragmento[inicio:].strip()


def _independiente(texto, inicio, fin, tipo, nexo, numero, indicios):
    if (fin <= inicio or _TEMAS_TERMICOS.fullmatch(texto, inicio, fin)
            or _TEMA_CUALITATIVO.fullmatch(texto, inicio, fin)):
        return False
    if _ENLACE.search(texto, max(inicio, fin - 8), fin) and not (
        nexo and _VISOR_BAJO.fullmatch(texto, inicio, fin)
    ):
        return False
    if tipo == "predicado" and not nexo:
        return False
    medicion = numero and numero.start() >= inicio and _termina_en_medicion(texto, numero.end(), fin)
    if tipo == "tema" and not nexo:
        return bool(medicion and numero.end() < fin and (
            _SUFIJO_CANTIDAD.fullmatch(texto, numero.end(), fin)
            or _CABECERA_MEDIDA.match(texto, _ESPACIOS.match(texto, inicio).end(), numero.start())
        ))
    indice = bisect_right(indicios, fin - 1)
    return medicion or (indice > 0 and indicios[indice - 1] >= inicio)


def _contexto_tras_foto(nombres, buscar, alias, equipo, candidatos):
    # Una foto puede aportar contexto inicial. Si ya había equipo, sus candidatos
    # siguen vigentes y otro objetivo explícito introduce duda en vez de sustituirlos.
    sugeridos = {e["tag"]: e for n in nombres for e in buscar(n) if candidatos is None or n in alias}
    if candidatos is None and sugeridos:
        opciones = list(sugeridos.values())
        return opciones[0] if len(opciones) == 1 else None, opciones
    if candidatos and sugeridos.keys() - {e["tag"] for e in candidatos}:
        return None, list({e["tag"]: e for e in [*candidatos, *sugeridos.values()]}.values())
    return equipo, candidatos


def _clausulas_del_parte(texto, catalogo):
    alias = indexar_aliases(catalogo)
    patrones = [re.escape(a) for a in sorted(alias, key=len, reverse=True)]
    genericos = {"la bomba": "bomba", "el filtro": "filtro", "bomba": "bomba", "filtro": "filtro"}
    patrones.extend([r"[a-z]{1,3}-\d{2,4}[a-z]?", "la bomba", "el filtro",
                     r"(?:bomba|filtro)(?=\s+(?:esta|estar|tiene|medio|me dio|gotea|vibra)\b)"])
    referencias = re.compile(r"(?<![\w-])(" + "|".join(patrones) + r")(?![\w-])")
    coordinado = rf"\s+(?:y|e|o|u|ni)\s+(?:(?:de|del|a|al)\s+)?{referencias.pattern}"
    lugar_equipo = re.compile(rf"(?P<lugar>{_LUGAR}{referencias.pattern})(?:{coordinado})*")
    equipos_coordinados = re.compile(coordinado)

    def quitar_lugar(lugar):
        for equipo in equipos_coordinados.finditer(lugar.string, lugar.end("lugar"), lugar.end()):
            if _inicio_despues_de_equipo(lugar.string, equipo.end()) not in {None, "tema"}:
                return " " + lugar.string[equipo.start():lugar.end()]
        return " "

    def buscar(nombre):
        if nombre in alias:
            return list(alias[nombre].values())
        tipo = genericos.get(nombre)
        return [e for e in catalogo["equipos"] if e["tipo"] == tipo] if tipo else []

    bombas_mencionadas = {}
    bomba_sin_identificar = False
    equipo_anterior = None
    for _, oracion, menciones in oraciones_con_fotos(texto):
        equipo = None
        candidatos = None
        ultimo_equipo = None
        # Whisper puede separar el ruido en una oración nueva. Solo se conserva
        # el antecedente inmediato cuando identifica una única bomba sin dudas.
        if (equipo_anterior is not None and equipo_anterior["tipo"] == "bomba"
                and len(bombas_mencionadas) == 1 and not bomba_sin_identificar
                and not menciones and not referencias.search(oracion)
                and re.match(r"\s*(?:no\s+)?(?:(?:hace|tiene|hay|se\s+escucha)\s+(?:un\s+)?)?"
                             r"(?:golpeteo|ruido|suena)\b", oracion)):
            equipo = equipo_anterior
            candidatos = [equipo]
        for frase, sujetos_foto in _fragmentos_de_oracion(oracion, referencias, menciones):
            frase = lugar_equipo.sub(quitar_lugar, frase).strip()
            if sujetos_foto and not referencias.match(frase):
                equipo, candidatos = _contexto_tras_foto(sujetos_foto, buscar, alias, equipo, candidatos)
            fragmentos = referencias.split(frase)
            for indice, fragmento in enumerate(fragmentos):
                if indice % 2:
                    equipos = buscar(fragmento)
                    if indice > 1 and re.fullmatch(r"\s*(?:y|e|o|u|/)\s*", fragmentos[indice - 1]):
                        equipos = list({e["tag"]: e for e in (*candidatos, *equipos)}.values())
                    candidatos = equipos
                    equipo = equipos[0] if len(equipos) == 1 and fragmento in alias else None
                    if equipo and equipo["tipo"] == "bomba":
                        bombas_mencionadas[equipo["tag"]] = equipo
                    elif genericos.get(fragmento) == "bomba" or fragmento.startswith("b-") or any(
                        candidato["tipo"] == "bomba" for candidato in candidatos
                    ):
                        bomba_sin_identificar = True
                    continue
                if indice + 1 < len(fragmentos):
                    fragmento = re.sub(rf"\b{_CONECTOR}\s*$", "", fragmento)
                for clausula in _clausulas_del_equipo(fragmento):
                    opciones = candidatos or []
                    equipo_clausula = equipo
                    if candidatos is None and re.search(r"\bdiferencial\b", clausula):
                        opciones = [e for e in catalogo["equipos"] if e.get("tipo") == "filtro"]
                    if (candidatos is None and sujetos_foto is None and len(bombas_mencionadas) == 1
                            and not bomba_sin_identificar and re.match(r"(?:el\s+)?rodamiento\b", clausula)):
                        equipo_clausula = next(iter(bombas_mencionadas.values()))
                    if clausula:
                        ultimo_equipo = equipo_clausula
                    yield clausula, equipo_clausula, opciones
        equipo_anterior = ultimo_equipo if not menciones else None


def extraer_parte(texto: str, catalogo: dict) -> ResultadoExtraccion:
    """Devuelve filas inequívocas y señala lecturas que requieren revisión."""
    sensores = _sensores(catalogo)
    filas = {}
    conflictos = {}
    dudas = []
    segmentos = []
    texto = re.sub(r"\bmenos\s+,", "menos,", normalizar_texto(texto))
    # La coma de «parada, en reserva» pertenece a la misma observación de estado.
    texto = re.sub(r"\b(parad[ao]),\s*(en reserva)\b", r"\1 \2", texto)
    for clausula, equipo, candidatos in _clausulas_del_parte(texto, catalogo):
        fila, duda = _fila(clausula, equipo, sensores, candidatos)
        if isinstance(duda, dict):
            if duda not in dudas:
                dudas.append(duda)
        elif duda:
            segmentos.append({"texto": clausula, "motivo": "lectura_no_resuelta"})
        if fila is None:
            continue
        clave = (fila.tag, fila.variable)
        if clave not in filas and clave not in conflictos:
            filas[clave] = fila
            continue
        anteriores = conflictos.get(clave) or [filas[clave]]
        if fila.variable == "estado" and clave in filas:
            previa = filas[clave].observacion or ""
            observaciones = {normalizar_texto(o) for o in (previa, fila.observacion or "")}
            if "no arranca" in observaciones and any(
                re.fullmatch(r"(?:esta )?disparad[ao]", o) for o in observaciones
            ):
                filas[clave] = fila.model_copy(update={"observacion": f"{previa}, {fila.observacion}"})
                continue
        if not any(lecturas_equivalentes(anterior, fila) for anterior in anteriores):
            filas.pop(clave, None)
            conflictos[clave] = [*anteriores, fila]

    for (tag, variable), alternativas in conflictos.items():
        if all(f.valor is not None for f in alternativas):
            dudas.append(duda_por_conflicto(alternativas))
        else:
            segmentos.extend({"texto": f.observacion or "", "motivo": "observaciones_en_conflicto",
                              "tag": tag, "variable": variable} for f in alternativas)
    return ResultadoExtraccion(list(filas.values()), bool(dudas or segmentos), dudas, bool(segmentos), segmentos)


def duda_por_conflicto(alternativas: list[FilaParte]) -> dict:
    fila = alternativas[0]
    return {"tipo": "conflicto", "tag": fila.tag, "variable": fila.variable,
            "alternativas": [f.model_dump() for f in alternativas]}
