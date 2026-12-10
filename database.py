import os
import re
from contextlib import closing
from pathlib import Path

from dotenv import load_dotenv

from sales_api import ReportLimitError, execute_api
from sales import MAX_REPORT_ROWS, create_demo_database, execute as execute_demo

load_dotenv(Path(__file__).with_name(".env"))
backend = os.getenv("SALES_DB_BACKEND", "demo").strip().lower()

if backend == "demo":
    uri, keeper = create_demo_database()
elif backend not in ("sqlserver", "api"):
    raise RuntimeError("SALES_DB_BACKEND deve ser demo, api ou sqlserver.")

def execute(sql, parameters=None):
    if backend == "demo":
        return execute_demo(uri, sql, parameters or {})

    if backend == 'api':
        return execute_api(sql, parameters)

    import pyodbc

    connection_string = os.getenv("SALES_SQLSERVER_CONNECTION_STRING", "").strip()
    if not connection_string:
        raise RuntimeError("Configure SALES_SQLSERVER_CONNECTION_STRING no .env.")

    # The queries come from the application. Bind every filter as a driver parameter.
    names = re.findall(r":([a-z_][a-z_0-9]*)", sql)
    query = re.sub(r":([a-z_][a-z_0-9]*)", "?", sql)
    query = re.sub(r"\bFROM vendas\b", "FROM dbo.vw_acompanhamento_vendas", query)
    arguments = [(parameters or {})[name] for name in names]
    try:
        with closing(pyodbc.connect(connection_string, timeout=5, autocommit=True)) as connection:
            connection.timeout = 30
            cursor = connection.cursor()
            cursor.execute(query, *arguments)
            columns = [column[0].lower() for column in cursor.description]
            rows = cursor.fetchmany(MAX_REPORT_ROWS + 1)
            if len(rows) > MAX_REPORT_ROWS:
                raise ReportLimitError("O resultado tem registros demais. Reduza o período da busca.", code="row_limit")
            return [dict(zip(columns, row)) for row in rows]
    except pyodbc.Error:
        raise RuntimeError("Falha na conexão ou na consulta do SQL Server.") from None
