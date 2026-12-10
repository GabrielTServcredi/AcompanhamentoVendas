import sqlite3
from contextlib import closing
from datetime import date, timedelta
from uuid import uuid4

MAX_REPORT_ROWS = 10_000

VIAS = ("MOTOBOY", "CORREIO", "LOCAL", "EMAIL", "EMAIL-CORREIO", "EMAIL-MOTOBOY", "LOJA", "DIGITAL")
CONVENIOS = ("INSS", "EXERCITO", "OUTROS")
CANCELAMENTOS = (
    "ADM OPERACAO - DESISTIU DO EMPRESTIMO ADM",
    "ADM OPERACAO – CANCELADO DECURSO PRAZO REG.",
)
ADM_OK = """(adm IS NULL OR adm IN (
    'OK', 'CLIENTE ACEITOU NOVOS VALORES',
    'DADOS BANCARIOS CONFIRMADOS', 'DOC. REGULARIZADO'
))"""
APROVADO = f"digitacao = 'APROVADO ANALISE BANCO' AND {ADM_OK}"
CATEGORIES = {
    "venda": ("Venda", "1", None),
    "nao-retornou": ("Não Retornou", "(imagem IS NULL OR imagem IN ('ENV', 'OUTR'))",
                    "(imagem IS NULL OR imagem = 'ENV')"),
    "assinados-ok": ("Assinados OK", "imagem = 'OK'", None),
    "assinados-pn": ("Assinados PN", "imagem = 'PEND'", None),
    "cancelado": ("Cancelado (contador)", "cancelamento IS NOT NULL", None),
    "digitacao": ("Enviado para Digitação", "digitacao IS NOT NULL", None),
    "auditoria": ("Em análise Ag. Auditoria", f"digitacao = 'DISPONIVEL' AND {ADM_OK}", None),
    "pendente-adm": ("Pendente Operação ADM", """adm IN (
        'DIFERENCA LIQUIDO (SUPERIOR 10%)', 'DADOS BANCARIOS DIVERGENTES',
        'PARCELA REDUZIDA NO CALCULO', 'CONFIRMAR NOVO VALOR PARCELA',
        'DOC. ILEGIVEL', 'OUTROS', 'PENDENTE INFORMACOES', 'PENDENTE ANALISE BANCO', 'PENDENTE ADM'
    )""", None),
    "cadastro": ("Ag. Cadastro da Proposta", f"digitacao IN ('ANALISE OK', 'AUDITORIA OK') AND {ADM_OK}", None),
    "analise": ("Cadastrado em Análise", f"digitacao IN ('PROPOSTA CADASTRADA', 'CADASTRADO BANCO') AND {ADM_OK}", None),
    "aprovado-pendente": ("Aprovado Ag. Imagem OK",
                          f"{APROVADO} AND (imagem IS NULL OR imagem IN ('ENV', 'PEND', 'OUTR'))",
                          f"{APROVADO} AND (imagem IS NULL OR imagem = 'ENV')"),
    "aprovado": ("Aprovado Imagem OK", f"{APROVADO} AND imagem = 'OK'", None),
    "pagamento": ("Ag. Pagamento", f"digitacao = 'AG. PAGAMENTO' AND {ADM_OK}", None),
    "integrados": ("Integrados", f"(adm = 'INTEGRADO' OR (digitacao = 'INTEGRADO' AND {ADM_OK}))", None),
    "reprovados": ("Reprovados", """(
        adm IN ('REPROVADO', 'QUEBRA', 'CLIENTE DESISTIU REFINANCIAMENTO')
        OR (digitacao IN ('REPROVADO (SEM MARGEM)', 'REPROVADO', 'REPROVADO ANALISE BANCO',
                          'QUEBRA', 'CLIENTE DESISTIU DO PROCESSO')
            AND adm IN ('OK', 'CLIENTE ACEITOU NOVOS VALORES', 'DADOS BANCARIOS CONFIRMADOS',
                        'DOC. REGULARIZADO', 'REPROVADO (SEM MARGEM)', 'REPROVADO'))
    )""", None),
}

def create_demo_database(seed=True):
    uri = f"file:vendas-{uuid4().hex}?mode=memory&cache=shared"
    keeper = sqlite3.connect(uri, uri=True)
    keeper.executescript("""
        CREATE TABLE vendas (
            nr TEXT NOT NULL, data_venda TEXT NOT NULL, nome TEXT NOT NULL, cpf TEXT NOT NULL,
            matricula TEXT NOT NULL, banco TEXT NOT NULL, convenio TEXT NOT NULL, operacao TEXT NOT NULL,
            credor TEXT NOT NULL, parcelas INTEGER NOT NULL, pmt_atual INTEGER NOT NULL,
            vl_parcela INTEGER NOT NULL, bruto INTEGER NOT NULL, liquido INTEGER NOT NULL,
            data_visita TEXT, via TEXT NOT NULL, obs TEXT NOT NULL, tabela TEXT NOT NULL,
            taxa INTEGER NOT NULL, uf TEXT NOT NULL, cidade TEXT NOT NULL, tels TEXT NOT NULL,
            vendedor TEXT NOT NULL, digitacao TEXT, adm TEXT, imagem TEXT, cancelamento TEXT,
            cod_venda TEXT NOT NULL
        );
        CREATE INDEX vendas_data ON vendas(data_venda);
    """)
    if not seed:
        return uri, keeper
    scenarios = (
        (None, None, None, None), (None, None, "OUTR", None),
        (None, None, "ENV", CANCELAMENTOS[0]),
        (None, None, "PEND", CANCELAMENTOS[1]),
        ("DISPONIVEL", None, "OK", None),
        ("DISPONIVEL", "PENDENTE ADM", "PEND", None),
        ("ANALISE OK", "OK", "OK", None),
        ("CADASTRADO BANCO", "OK", "OK", None),
        ("APROVADO ANALISE BANCO", "OK", "ENV", None),
        ("APROVADO ANALISE BANCO", "OK", "OUTR", None),
        ("APROVADO ANALISE BANCO", "OK", "PEND", None),
        ("APROVADO ANALISE BANCO", "OK", "OK", None),
        ("AG. PAGAMENTO", "OK", "OK", None),
        ("INTEGRADO", "OK", "OK", None),
        ("REPROVADO", "OK", "OK", None),
        ("DISPONIVEL", "QUEBRA", "OK", None),
    )
    records = []
    for day in range(30):
        sold = (date.today() - timedelta(days=day)).isoformat()
        for index, (digitacao, adm, imagem, cancelamento) in enumerate(scenarios):
            number = day * len(scenarios) + index + 1
            via = VIAS[(day + index) % len(VIAS)]
            gross = 150000 + number * 831
            records.append((
                f"{number:06d}", sold, f"Cliente fictício {number:03d}", f"CPF-FICT-{number:04d}",
                f"{number:08d}", "Banco Exemplo", CONVENIOS[(day + index) % 3], "Refinanciamento",
                "Credor Exemplo", 48, 15000, 13500, gross, gross - 95000,
                sold if via == "MOTOBOY" else None, via, "Registro de demonstração",
                "Demo", 185, "SP", "Cidade Exemplo", "00 00000-0000",
                f"Operador fictício {index % 4 + 1}", digitacao, adm, imagem, cancelamento,
                f"VD-{number:06d}",
            ))
    placeholders = ", ".join("?" for _ in records[0])
    keeper.executemany(f"INSERT INTO vendas VALUES ({placeholders})", records)
    keeper.commit()
    keeper.execute("PRAGMA query_only = ON")
    return uri, keeper

def execute(uri, sql, parameters=()):
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only = ON")
        return connection.execute(sql, parameters).fetchall()

def nr_condition(filters):
    numbers = filters['nr'].split(', ') if filters['nr'] else []
    bindings = {f'nr_{index}': number for index, number in enumerate(numbers)}
    placeholders = ', '.join(f':{key}' for key in bindings)
    return (f'nr IN ({placeholders})' if bindings else '1 = 1'), {**filters, **bindings}

def filtered_sales(query, filters, category=None):
    nr_clause, parameters = nr_condition(filters)
    # Predicates come exclusively from the fixed category table.
    predicate = "1"
    if category is not None:
        _, summary_rule, detail_rule = CATEGORIES[category]
        predicate = detail_rule or summary_rule
    return query(f"""
        SELECT * FROM vendas
        WHERE data_venda BETWEEN :inicio AND :fim
          AND (:via = '' OR UPPER(TRIM(via)) = :via)
          AND ({nr_clause})
          AND ({predicate})
        ORDER BY data_venda DESC, nr
    """, parameters)

def summary(query, filters):
    nr_clause, parameters = nr_condition(filters)
    from decimal import Decimal

    selections = ", ".join(
        f"CASE WHEN ({rule}) THEN 1 ELSE 0 END AS bucket_{index}"
        for index, (_, rule, _) in enumerate(CATEGORIES.values())
    )
    records = query(f"""
        SELECT convenio, bruto, {selections} FROM vendas
        WHERE data_venda BETWEEN :inicio AND :fim
          AND (:via = '' OR UPPER(TRIM(via)) = :via) AND ({nr_clause})
    """, parameters)
    result = []
    denominators = [0] * 4
    for index, (key, (label, _, _)) in enumerate(CATEGORIES.items()):
        counts = [0] * 4
        cents = [0] * 4
        for record in records:
            if record[f"bucket_{index}"]:
                convenio = (record["convenio"] or "").strip().upper().replace("É", "E")
                group = CONVENIOS.index(convenio) if convenio in CONVENIOS else CONVENIOS.index("OUTROS")
                counts[group] += 1
                cents[group] += record["bruto"]
        counts[3] = sum(counts[:3])
        cents[3] = sum(cents[:3])
        baseline = key in ("venda", "digitacao")
        if baseline:
            denominators = cents
        metrics = []
        for count, value, denominator in zip(counts, cents, denominators):
            percent = None
            if not baseline:
                percent = round(Decimal(value) * 100 / denominator, 2) if denominator else Decimal(0)
            metrics.append((count, Decimal(value) / 100, percent))
        result.append((key, label, metrics))
    return result

