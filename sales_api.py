import json
import logging
import os
import ssl
import sqlite3
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
from time import monotonic
from uuid import uuid4
from unicodedata import normalize, combining

import requests

from sales import CANCELAMENTOS, MAX_REPORT_ROWS, create_demo_database

URL = "https://apisistemas.scrweb.servcredi.lan:443/Sql/SqlQuery"

MAX_RESPONSE_BYTES = 8 * 1024 * 1024
REQUEST_BUDGET_SECONDS = 35
logger = logging.getLogger(__name__)

class ApiError(RuntimeError):
    def __init__(self, message, *, code="invalid_response", status_code=502):
        super().__init__(message)
        self.code = code
        self.status_code = status_code

class ReportLimitError(ApiError):
    def __init__(self, message, *, code):
        super().__init__(message, code=code, status_code=422)

class SystemTrustAdapter(requests.adapters.HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        kwargs["ssl_context"] = ssl.create_default_context()
        super().init_poolmanager(*args, **kwargs)

def response_rows(payload):
    response = payload.get("Resposta") if isinstance(payload, dict) else None
    if not isinstance(response, dict):
        raise ApiError("A API não retornou o objeto Resposta.")
    status = response.get("Status_resposta")
    if isinstance(status, dict):
        status = [status]
    if (not isinstance(status, list) or len(status) != 1
            or not isinstance(status[0], dict)
            or str(status[0].get("status", "")).strip().upper() not in {"OK", "SUCESSO", "SUCCESS"}):
        raise ApiError("A API informou que a execução da procedure não foi bem-sucedida.", code="procedure_error")
    rows = response.get("Table")
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise ApiError("A API retornou uma tabela inválida.")
    if len(rows) > MAX_REPORT_ROWS:
        raise ReportLimitError("O resultado tem registros demais. Reduza o período da busca.", code="row_limit")
    if any(not isinstance(row, dict) for row in rows):
        raise ApiError("A API retornou registros inválidos.")
    return rows


def key_name(key):
    plain = "".join(c for c in normalize("NFKD", key) if not combining(c))
    return "_".join("".join(c if c.isalnum() else " " for c in plain).lower().split())

ALIASES = {
    "data_venda": ("data",), "nr": ("nr_fechamento",), "bruto": ("vl_bruto",),
    "liquido": ("vl_troco",), "matricula": ("matrícula",), "banco": ("banco_ass",),
    "operacao": ("tipo_contrato",), "credor": ("comprado",), "parcelas": ("parcela", "qtd_parc"),
    "pmt_atual": ("vl_parc_antiga",), "vl_parcela": ("vl_parc",),
    "data_visita": ("data_envio_visita",), "cod_venda": ("nr_venda",),
    "digitacao": ("status_digitacao",), "adm": ("status_digitacao_adm",),
    "imagem": ("checklist_imagem",), "cancelamento": ("status_analise",),
}
MONEY = {"bruto", "liquido", "pmt_atual", "vl_parcela", "taxa"}
REQUIRED = {"nr", "data_venda", "convenio", "bruto"}

def normalized(record, columns):
    source = {key_name(k): v for k, v in record.items()}
    result = []
    for name in columns:
        options = (name, *ALIASES.get(name, ()))
        match = next((k for k in options if k in source), None)
        if match is None and name in REQUIRED:
            raise ApiError(f"A resposta da API não contém o campo necessário {name}.")
        value = source.get(match)
        if name in MONEY:
            value = int((Decimal(str(value or 0)) * 100).quantize(Decimal("1")))
        elif name == "parcelas":
            value = int(value or 0)
        elif name in ("data_venda", "data_visita"):
            if value:
                text = str(value)[:10]
                value = (datetime.strptime(text, "%d/%m/%Y").date() if "/" in text
                         else date.fromisoformat(text)).isoformat()
            else:
                value = None
        elif name == "via":
            value = str(value).strip().upper() if value is not None else ""
        elif name in ("digitacao", "adm", "imagem", "cancelamento", "convenio"):
            value = str(value).strip().upper() if value else None
            if name == "cancelamento" and value not in CANCELAMENTOS:
                value = None
        else:
            value = str(value) if value is not None else ""
        if name in ("nr", "data_venda", "bruto") and (value is None or value == "" or (name == "bruto" and source.get(match) is None)):
            raise ApiError(f"A resposta da API contém valor ausente em {name}.")
        result.append(value)
    return result

def read_response(response, started):
    if response.status_code != 200:
        raise ApiError(f"A API respondeu com HTTP {response.status_code}.", code=f"http_{response.status_code}")
    content = bytearray()
    for chunk in response.iter_content(chunk_size=64 * 1024):
        if monotonic() - started > REQUEST_BUDGET_SECONDS:
            raise ApiError("A consulta à API demorou demais. Reduza o período da busca.", code="deadline")
        if len(content) + len(chunk) > MAX_RESPONSE_BYTES:
            raise ReportLimitError("A resposta da API é grande demais. Reduza o período da busca.", code="byte_limit")
        content.extend(chunk)
    try:
        return response_rows(json.loads(content))
    except (ValueError, RecursionError):
        raise ApiError("A API retornou um JSON inválido.", code="invalid_json") from None

def execute_api(sql, filters):
    started = monotonic()
    try:
        return _execute_api(sql, filters, started)
    except ApiError as error:
        reference = uuid4().hex[:12]
        elapsed_ms = round((monotonic() - started) * 1000)
        logger.warning("SqlQuery falhou: referencia=%s status=%s duracao_ms=%d",
                       reference, error.code, elapsed_ms)
        raise ApiError(f"{error} Referência: {reference}.", status_code=error.status_code) from None

def _execute_api(sql, filters, started):
    token = (os.getenv("SQL_AUTH") or os.getenv("API_AUTH_TOKEN") or "").strip()
    if not token:
        raise ApiError("Configure SQL_AUTH no .env.")
    payload = {"servidor": os.getenv("SQL_SERVER", "Scrdb"), "banco_dados": os.getenv("SQL_DATABASE", "LOGISTICA"), "nome_procedure": "FECHAMENTO_VENDA",
               "parametro0": filters["inicio"], "parametro1": filters["fim"]}
    try:
        with requests.Session() as session:
            session.mount(URL, SystemTrustAdapter())
            with session.post(
                URL, json=payload, headers={"Authorization": token},
                verify=os.getenv("REQUESTS_CA_BUNDLE") or os.getenv("API_CA_BUNDLE") or True,
                timeout=(5, 10), allow_redirects=False, stream=True,
            ) as response:
                records = read_response(response, started)
    except requests.exceptions.SSLError:
        raise ApiError("Não foi possível validar o certificado da API. Configure API_CA_BUNDLE com a CA corporativa.", code="tls_error") from None
    except (requests.RequestException, OSError):
        raise ApiError("Falha ao consultar a API de vendas.", code="request_error") from None

    _, connection = create_demo_database(seed=False)
    with closing(connection):
        connection.row_factory = sqlite3.Row
        connection.execute("ALTER TABLE vendas ADD COLUMN status_analise TEXT")
        columns = [row["name"] for row in connection.execute("PRAGMA table_info(vendas)")]
        marks = ", ".join("?" for _ in columns)
        try:
            connection.executemany(f"INSERT INTO vendas VALUES ({marks})",
                                   (normalized(record, columns) for record in records))
        except (ValueError, ArithmeticError, TypeError):
            raise ApiError("A API retornou uma data ou um valor numérico inválido.") from None
        return connection.execute(sql, filters).fetchall()
