"""Free science and research tools for Pracinha.

Sources (no API key): OpenAlex, PubMed, Open-Meteo, USGS, WhereTheISS,
NOAA SWPC. All tools are read-only (T0).
"""

from __future__ import annotations

import ast
import math
import operator
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

import httpx
import structlog
from pydantic import BaseModel, Field

from tools.registry import BaseTool

logger = structlog.get_logger("winny.tools.science")

_HEADERS = {"User-Agent": "Pracinha/1.0 (Windows desktop assistant)"}
_TIMEOUT = httpx.Timeout(8.0, connect=5.0)

_WMO_PT = {
    0: "céu limpo", 1: "predominantemente limpo", 2: "parcialmente nublado",
    3: "nublado", 45: "nevoeiro", 48: "nevoeiro com geada", 51: "garoa leve",
    53: "garoa moderada", 55: "garoa forte", 61: "chuva leve",
    63: "chuva moderada", 65: "chuva forte", 71: "neve leve",
    73: "neve moderada", 75: "neve forte", 80: "pancadas de chuva leves",
    81: "pancadas de chuva moderadas", 82: "pancadas de chuva violentas",
    95: "trovoada", 96: "trovoada com granizo", 99: "trovoada com granizo forte",
}


def _abstract_from_openalex(index: Optional[Dict[str, List[int]]]) -> str:
    if not index:
        return ""
    positions: Dict[int, str] = {}
    for word, places in index.items():
        for place in places:
            if isinstance(place, int):
                positions[place] = word
    return " ".join(positions[i] for i in sorted(positions))


class SearchPapersInput(BaseModel):
    query: str = Field(..., description="Topic, title, or author to search for.")
    limit: int = Field(5, ge=1, le=10, description="Number of papers to return.")
    source: Literal["auto", "openalex", "pubmed"] = Field(
        "auto", description="'auto' tries OpenAlex then PubMed."
    )


class SearchPapersTool(BaseTool):
    name = "search_papers"
    description = (
        "Search scientific papers with title, authors, year, citations, DOI/link and "
        "abstract. Uses OpenAlex and PubMed (free, no key). Use for 'artigos "
        "científicos sobre...', 'papers sobre...', literature reviews."
    )
    tier = "T0"
    input_model = SearchPapersInput

    async def _openalex(self, query: str, limit: int) -> List[Dict[str, Any]]:
        async with httpx.AsyncClient(timeout=_TIMEOUT, headers=_HEADERS) as client:
            resp = await client.get(
                "https://api.openalex.org/works",
                params={"search": query, "per-page": limit, "sort": "relevance_score:desc", "filter": "type:article"},
            )
            resp.raise_for_status()
            data = resp.json()

        papers = []
        for work in data.get("results", []):
            authors = [
                a.get("author", {}).get("display_name", "")
                for a in work.get("authorships", [])[:4]
            ]
            location = work.get("primary_location") or {}
            papers.append({
                "title": work.get("title") or "Sem título",
                "authors": [a for a in authors if a],
                "year": work.get("publication_year"),
                "citations": work.get("cited_by_count", 0),
                "doi": (work.get("doi") or "").replace("https://doi.org/", ""),
                "url": location.get("landing_page_url") or work.get("id"),
                "abstract": _abstract_from_openalex(work.get("abstract_inverted_index"))[:700],
            })
        return papers

    async def _pubmed(self, query: str, limit: int) -> List[Dict[str, Any]]:
        base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
        async with httpx.AsyncClient(timeout=_TIMEOUT, headers=_HEADERS) as client:
            search = await client.get(
                f"{base}/esearch.fcgi",
                params={"db": "pubmed", "term": query, "retmode": "json", "retmax": limit},
            )
            search.raise_for_status()
            ids = search.json().get("esearchresult", {}).get("idlist", [])
            if not ids:
                return []
            summary = await client.get(
                f"{base}/esummary.fcgi",
                params={"db": "pubmed", "id": ",".join(ids), "retmode": "json"},
            )
            summary.raise_for_status()
            result = summary.json().get("result", {})

        papers = []
        for uid in ids:
            item = result.get(uid, {})
            if not isinstance(item, dict):
                continue
            authors = [
                a.get("name", "") for a in item.get("authors", [])[:4] if isinstance(a, dict)
            ]
            doi = ""
            for identifier in item.get("articleids", []) or []:
                if isinstance(identifier, dict) and identifier.get("idtype") == "doi":
                    doi = identifier.get("value", "")
                    break
            papers.append({
                "title": (item.get("title") or "Sem título").rstrip("."),
                "authors": [a for a in authors if a],
                "year": (item.get("pubdate") or "")[:4],
                "citations": None,
                "doi": doi,
                "url": f"https://pubmed.ncbi.nlm.nih.gov/{uid}/",
                "abstract": "",
            })
        return papers

    async def run(
        self,
        query: str,
        limit: int = 5,
        source: Literal["auto", "openalex", "pubmed"] = "auto",
    ) -> Dict[str, Any]:
        query = query.strip()
        if not query:
            return {"ok": False, "data": None, "error": "Diga o tema dos artigos."}

        errors: List[str] = []
        if source in ("auto", "openalex"):
            try:
                papers = await self._openalex(query, limit)
                if papers:
                    return {"ok": True, "data": {"query": query, "source": "openalex", "results": papers}, "error": None}
            except Exception as e:
                errors.append(f"openalex: {e}")
                logger.warning("openalex_search_failed", error=str(e))

        if source in ("auto", "pubmed"):
            try:
                papers = await self._pubmed(query, limit)
                if papers:
                    return {"ok": True, "data": {"query": query, "source": "pubmed", "results": papers}, "error": None}
            except Exception as e:
                errors.append(f"pubmed: {e}")
                logger.warning("pubmed_search_failed", error=str(e))

        return {"ok": False, "data": None, "error": "Não achei artigos agora. " + " | ".join(errors)}


class GetWeatherInput(BaseModel):
    city: str = Field("", description="City. Empty uses configured city or approximate location.")


class GetWeatherTool(BaseTool):
    name = "get_weather"
    description = (
        "Current weather and today's min/max for a city. Free Open-Meteo, no key. "
        "Use for 'clima em São Paulo', 'como tá o tempo', 'vai chover hoje?'."
    )
    tier = "T0"
    input_model = GetWeatherInput

    async def _locate(self, city: str) -> Dict[str, Any]:
        if city:
            async with httpx.AsyncClient(timeout=_TIMEOUT, headers=_HEADERS) as client:
                resp = await client.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={"name": city, "count": 1, "language": "pt", "format": "json"},
                )
                resp.raise_for_status()
                results = resp.json().get("results") or []
                if not results:
                    raise ValueError(f"Cidade não encontrada: {city}")
                item = results[0]
                return {
                    "name": item.get("name", city),
                    "country": item.get("country", ""),
                    "latitude": item["latitude"],
                    "longitude": item["longitude"],
                }

        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(4.0, connect=3.0), headers=_HEADERS) as client:
                geo = await client.get("https://ipapi.co/json/")
                if geo.status_code == 200:
                    data = geo.json()
                    return {
                        "name": data.get("city") or "sua região",
                        "country": data.get("country_name", ""),
                        "latitude": float(data["latitude"]),
                        "longitude": float(data["longitude"]),
                    }
        except Exception:
            pass

        return {"name": "São Paulo", "country": "Brasil", "latitude": -23.55, "longitude": -46.63}

    async def run(self, city: str = "") -> Dict[str, Any]:
        try:
            place = await self._locate(city.strip())
            async with httpx.AsyncClient(timeout=_TIMEOUT, headers=_HEADERS) as client:
                resp = await client.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": place["latitude"],
                        "longitude": place["longitude"],
                        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m",
                        "daily": "temperature_2m_max,temperature_2m_min",
                        "timezone": "auto",
                        "forecast_days": 1,
                    },
                )
                resp.raise_for_status()
                data = resp.json()

            current = data.get("current", {})
            daily = data.get("daily", {})
            code = current.get("weather_code", 0)
            return {
                "ok": True,
                "data": {
                    "city": place["name"],
                    "country": place["country"],
                    "temperature": current.get("temperature_2m"),
                    "feels_like": current.get("apparent_temperature"),
                    "humidity": current.get("relative_humidity_2m"),
                    "precipitation": current.get("precipitation"),
                    "wind": current.get("wind_speed_10m"),
                    "condition": _WMO_PT.get(code, "tempo indefinido"),
                    "max": (daily.get("temperature_2m_max") or [None])[0],
                    "min": (daily.get("temperature_2m_min") or [None])[0],
                },
                "error": None,
            }
        except Exception as e:
            logger.warning("weather_tool_failed", error=str(e))
            return {"ok": False, "data": None, "error": f"Não consegui ver o clima: {e}"}


class GetEarthquakesInput(BaseModel):
    period: Literal["day", "week", "month"] = Field("day", description="Time window.")
    min_magnitude: float = Field(4.5, ge=0, le=10, description="Minimum magnitude.")
    limit: int = Field(8, ge=1, le=20, description="Maximum events.")


class GetEarthquakesTool(BaseTool):
    name = "get_earthquakes"
    description = (
        "Recent earthquakes from USGS (free, no key), with magnitude, place, time and link. "
        "Use for 'terremotos de hoje', 'últimos sismos', 'abalo sísmico'."
    )
    tier = "T0"
    input_model = GetEarthquakesInput

    _FEEDS = {"day": "4.5_day.geojson", "week": "2.5_week.geojson", "month": "2.5_month.geojson"}

    async def run(
        self,
        period: Literal["day", "week", "month"] = "day",
        min_magnitude: float = 4.5,
        limit: int = 8,
    ) -> Dict[str, Any]:
        feed = self._FEEDS.get(period, self._FEEDS["day"])
        url = f"https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/{feed}"
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT, headers=_HEADERS) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                features = resp.json().get("features", [])

            events = []
            for feature in features:
                props = feature.get("properties", {})
                mag = props.get("mag")
                if mag is None or mag < min_magnitude:
                    continue
                ts = props.get("time")
                events.append({
                    "magnitude": round(float(mag), 2),
                    "place": props.get("place") or "local não informado",
                    "time_utc": datetime.fromtimestamp(ts / 1000, tz=timezone.utc).isoformat() if ts else None,
                    "url": props.get("url"),
                })
            events.sort(key=lambda item: item["time_utc"] or "", reverse=True)
            events = events[:limit]
            return {
                "ok": True,
                "data": {"period": period, "min_magnitude": min_magnitude, "count": len(events), "events": events},
                "error": None,
            }
        except Exception as e:
            logger.warning("earthquakes_tool_failed", error=str(e))
            return {"ok": False, "data": None, "error": f"Não consegui consultar os sismos: {e}"}


class GetIssLocationInput(BaseModel):
    pass


class GetIssLocationTool(BaseTool):
    name = "get_iss_location"
    description = (
        "Live position, altitude and speed of the International Space Station. "
        "Use for 'onde tá a ISS', 'estação espacial', 'espaço agora'."
    )
    tier = "T0"
    input_model = GetIssLocationInput

    async def run(self) -> Dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT, headers=_HEADERS) as client:
                resp = await client.get("https://api.wheretheiss.at/v1/satellites/25544")
                resp.raise_for_status()
                data = resp.json()
            lat, lon = data.get("latitude"), data.get("longitude")
            return {
                "ok": True,
                "data": {
                    "latitude": round(lat, 4) if lat is not None else None,
                    "longitude": round(lon, 4) if lon is not None else None,
                    "altitude_km": round(data.get("altitude", 0), 1),
                    "velocity_kmh": round(data.get("velocity", 0), 1),
                    "visibility": data.get("visibility"),
                    "map_url": f"https://www.google.com/maps?q={lat},{lon}" if lat is not None else None,
                },
                "error": None,
            }
        except Exception as e:
            logger.warning("iss_tool_failed", error=str(e))
            return {"ok": False, "data": None, "error": f"Não consegui falar com a ISS: {e}"}


class GetSpaceWeatherInput(BaseModel):
    pass


class GetSpaceWeatherTool(BaseTool):
    name = "get_space_weather"
    description = (
        "Latest planetary Kp index from NOAA SWPC: geomagnetic activity and storm level. "
        "Use for 'clima espacial', 'tempestade solar', 'aurora', 'Kp index'."
    )
    tier = "T0"
    input_model = GetSpaceWeatherInput

    async def run(self) -> Dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT, headers=_HEADERS) as client:
                resp = await client.get("https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json")
                resp.raise_for_status()
                rows = resp.json()
            data_rows = []
            for row in rows:
                if isinstance(row, dict):
                    when, kp_value = row.get("time_tag"), row.get("Kp")
                elif isinstance(row, list) and len(row) >= 2:
                    when, kp_value = row[0], row[1]
                else:
                    continue
                if kp_value not in (None, "Kp"):
                    data_rows.append((when, kp_value))
            if not data_rows:
                raise ValueError("sem leitura do Kp")
            when, kp_value = data_rows[-1]
            kp = float(kp_value)
            if kp >= 8:
                level = "G4-G5 (tempestade severa/extrema)"
            elif kp >= 7:
                level = "G3 (tempestade forte)"
            elif kp >= 6:
                level = "G2 (tempestade moderada)"
            elif kp >= 5:
                level = "G1 (tempestade leve)"
            else:
                level = "sem tempestade geomagnética"
            return {"ok": True, "data": {"time_utc": when, "kp": kp, "level": level}, "error": None}
        except Exception as e:
            logger.warning("space_weather_tool_failed", error=str(e))
            return {"ok": False, "data": None, "error": f"Não consegui ler o clima espacial: {e}"}


class ConvertUnitsInput(BaseModel):
    value: float = Field(..., description="Numeric value to convert.")
    from_unit: str = Field(..., description="Source unit (km, mi, kg, lb, c, f, l, gal...).")
    to_unit: str = Field(..., description="Target unit.")


_UNIT_TABLE = {
    "m": ("length", 1.0), "metro": ("length", 1.0), "metros": ("length", 1.0),
    "km": ("length", 1000.0), "quilometro": ("length", 1000.0), "quilometros": ("length", 1000.0),
    "cm": ("length", 0.01), "centimetro": ("length", 0.01), "centimetros": ("length", 0.01),
    "mm": ("length", 0.001), "milimetro": ("length", 0.001), "milimetros": ("length", 0.001),
    "mi": ("length", 1609.344), "milha": ("length", 1609.344), "milhas": ("length", 1609.344),
    "ft": ("length", 0.3048), "pe": ("length", 0.3048), "pes": ("length", 0.3048),
    "in": ("length", 0.0254), "polegada": ("length", 0.0254), "polegadas": ("length", 0.0254),
    "yd": ("length", 0.9144), "jarda": ("length", 0.9144), "jardas": ("length", 0.9144),
    "nmi": ("length", 1852.0), "milha nautica": ("length", 1852.0),
    "kg": ("mass", 1.0), "quilo": ("mass", 1.0), "quilos": ("mass", 1.0),
    "g": ("mass", 0.001), "grama": ("mass", 0.001), "gramas": ("mass", 0.001),
    "mg": ("mass", 1e-6), "miligrama": ("mass", 1e-6), "miligramas": ("mass", 1e-6),
    "lb": ("mass", 0.45359237), "libra": ("mass", 0.45359237), "libras": ("mass", 0.45359237),
    "oz": ("mass", 0.028349523125), "onca": ("mass", 0.028349523125), "oncas": ("mass", 0.028349523125),
    "t": ("mass", 1000.0), "tonelada": ("mass", 1000.0), "toneladas": ("mass", 1000.0),
    "m/s": ("speed", 1.0), "ms": ("speed", 1.0),
    "km/h": ("speed", 1 / 3.6), "kmh": ("speed", 1 / 3.6),
    "mph": ("speed", 0.44704), "milhas por hora": ("speed", 0.44704),
    "no": ("speed", 0.514444), "knot": ("speed", 0.514444), "nos": ("speed", 0.514444),
    "l": ("volume", 1.0), "litro": ("volume", 1.0), "litros": ("volume", 1.0),
    "ml": ("volume", 0.001), "mililitro": ("volume", 0.001), "mililitros": ("volume", 0.001),
    "m3": ("volume", 1000.0), "metro cubico": ("volume", 1000.0),
    "gal": ("volume", 3.785411784), "galao": ("volume", 3.785411784), "galoes": ("volume", 3.785411784),
    "j": ("energy", 1.0), "joule": ("energy", 1.0), "joules": ("energy", 1.0),
    "kj": ("energy", 1000.0), "quilojoule": ("energy", 1000.0),
    "cal": ("energy", 4.184), "caloria": ("energy", 4.184), "calorias": ("energy", 4.184),
    "kcal": ("energy", 4184.0), "quilocaloria": ("energy", 4184.0),
    "wh": ("energy", 3600.0), "kwh": ("energy", 3.6e6), "ev": ("energy", 1.602176634e-19),
    "pa": ("pressure", 1.0), "pascal": ("pressure", 1.0), "kpa": ("pressure", 1000.0),
    "bar": ("pressure", 100000.0), "atm": ("pressure", 101325.0),
    "psi": ("pressure", 6894.757293), "mmhg": ("pressure", 133.322387415),
    "b": ("data", 1.0), "byte": ("data", 1.0), "bytes": ("data", 1.0),
    "kb": ("data", 1024.0), "mb": ("data", 1024.0 ** 2), "gb": ("data", 1024.0 ** 3),
    "tb": ("data", 1024.0 ** 4),
    "deg": ("angle", math.pi / 180), "grau": ("angle", math.pi / 180), "graus": ("angle", math.pi / 180),
    "rad": ("angle", 1.0), "radiano": ("angle", 1.0), "radianos": ("angle", 1.0),
    "s": ("time", 1.0), "seg": ("time", 1.0), "segundo": ("time", 1.0), "segundos": ("time", 1.0),
    "min": ("time", 60.0), "minuto": ("time", 60.0), "minutos": ("time", 60.0),
    "h": ("time", 3600.0), "hora": ("time", 3600.0), "horas": ("time", 3600.0),
    "dia": ("time", 86400.0), "dias": ("time", 86400.0),
}

_TEMP_ALIASES = {
    "c": "c", "celsius": "c", "°c": "c", "grau celsius": "c",
    "f": "f", "fahrenheit": "f", "°f": "f", "grau fahrenheit": "f",
    "k": "k", "kelvin": "k",
}


class ConvertUnitsTool(BaseTool):
    name = "convert_units"
    description = (
        "Convert scientific and everyday units (length, mass, temperature, speed, volume, "
        "energy, pressure, data, angle, time). Use for '10 km em milhas', '30 c em f'."
    )
    tier = "T0"
    input_model = ConvertUnitsInput

    @staticmethod
    def _norm_unit(unit: str) -> str:
        return re.sub(r"\s+", " ", unit.strip().lower().replace("º", "°"))

    async def run(self, value: float, from_unit: str, to_unit: str) -> Dict[str, Any]:
        source = self._norm_unit(from_unit)
        target = self._norm_unit(to_unit)

        if source in _TEMP_ALIASES and target in _TEMP_ALIASES:
            src, dst = _TEMP_ALIASES[source], _TEMP_ALIASES[target]
            celsius = value if src == "c" else (value - 32) * 5 / 9 if src == "f" else value - 273.15
            result = celsius if dst == "c" else celsius * 9 / 5 + 32 if dst == "f" else celsius + 273.15
            return {
                "ok": True,
                "data": {"value": value, "from": source, "to": target, "result": result,
                         "formatted": f"{result:.4g} {target}"},
                "error": None,
            }

        src = _UNIT_TABLE.get(source)
        dst = _UNIT_TABLE.get(target)
        if not src or not dst:
            return {"ok": False, "data": None, "error": f"Unidade desconhecida: {from_unit} ou {to_unit}."}
        if src[0] != dst[0]:
            return {
                "ok": False, "data": None,
                "error": f"Não dá para converter {from_unit} ({src[0]}) em {to_unit} ({dst[0]}).",
            }

        result = value * src[1] / dst[1]
        return {
            "ok": True,
            "data": {"value": value, "from": source, "to": target, "result": result,
                     "formatted": f"{result:.6g} {target}"},
            "error": None,
        }


class CalculateInput(BaseModel):
    expression: str = Field(..., description="Math expression, e.g. '2+2', 'sqrt(9)', 'sin(pi/2)'.")


_ALLOWED_BINOPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_ALLOWED_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_ALLOWED_FUNCS = {
    "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan,
    "log": math.log10, "ln": math.log, "log10": math.log10,
    "exp": math.exp, "abs": abs, "round": round, "floor": math.floor,
    "ceil": math.ceil, "factorial": math.factorial, "radians": math.radians,
    "degrees": math.degrees, "hypot": math.hypot,
}
_ALLOWED_NAMES = {"pi": math.pi, "e": math.e, "tau": math.tau}


def _eval_node(node: ast.AST) -> Any:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("expoente grande demais")
        return _ALLOWED_BINOPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
        return _ALLOWED_UNARY[type(node.op)](_eval_node(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        func = _ALLOWED_FUNCS.get(node.func.id)
        if func is None:
            raise ValueError(f"função não permitida: {node.func.id}")
        return func(*[_eval_node(arg) for arg in node.args])
    if isinstance(node, ast.Name) and node.id in _ALLOWED_NAMES:
        return _ALLOWED_NAMES[node.id]
    raise ValueError("expressão não permitida")


class CalculateTool(BaseTool):
    name = "calculate"
    description = (
        "Safely evaluate a math expression with sqrt, sin, cos, tan, log, ln, exp, "
        "factorial, pi, e. Use for 'quanto é 2+2', 'raiz de 9', 'sen(pi/2)'."
    )
    tier = "T0"
    input_model = CalculateInput

    async def run(self, expression: str) -> Dict[str, Any]:
        raw = expression.strip()
        if len(raw) > 200:
            return {"ok": False, "data": None, "error": "Expressão grande demais."}
        expr = (
            raw.lower().replace("^", "**").replace("×", "*").replace("÷", "/")
            .replace("π", "pi").replace("sen(", "sin(")
        )
        expr = re.sub(r"raiz\s+quadrada\s+de\s+(-?\d+(?:[.,]\d+)?)", r"sqrt(\1)", expr)
        expr = re.sub(r"raiz\s+de\s+(-?\d+(?:[.,]\d+)?)", r"sqrt(\1)", expr)
        expr = re.sub(r"(\d),(\d)", r"\1.\2", expr)
        try:
            tree = ast.parse(expr, mode="eval")
            result = _eval_node(tree)
            if isinstance(result, complex):
                return {"ok": False, "data": None, "error": "O resultado não é um número real."}
            if isinstance(result, float):
                result = round(result, 10)
            return {
                "ok": True,
                "data": {"expression": raw, "result": result, "formatted": f"{result:.10g}"},
                "error": None,
            }
        except Exception as e:
            return {"ok": False, "data": None, "error": f"Não consegui calcular: {e}"}
