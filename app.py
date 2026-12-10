from io import BytesIO
from datetime import date
from decimal import Decimal
import re
from flask import Flask, request, render_template, send_file, abort
from openpyxl import Workbook
from sales import CATEGORIES, CANCELAMENTOS, filtered_sales
from database import backend, execute
from sales_api import ApiError


app = Flask(__name__)
app.config['TRUSTED_HOSTS'] = ['localhost', '127.0.0.1']
MAX_REPORT_DAYS = 365
groups = {'inss': 'INSS', 'exercito': 'Exército', 'outros': 'Outros'}

def sales_group(record):
    convenio = (record['convenio'] or '').strip().lower().replace('é', 'e')
    return convenio if convenio in ('inss', 'exercito') else 'outros'

def totals(records, group_by):
    result = {}
    for record in records:
        key = group_by(record)
        count, gross = result.get(key, (0, 0))
        result[key] = (count + 1, gross + record['bruto'])
    return result

@app.template_filter('reais')
def reais(cents):
    amount = Decimal(cents or 0) / 100
    return 'R$ ' + f'{amount:,.2f}'.translate(str.maketrans(',.', '.,'))

@app.template_filter('data_venda_br')
def data_venda_br(value):
    return date.fromisoformat(str(value)[:10]).strftime('%d/%m/%Y')

@app.after_request
def headers(response):
    response.headers.update({'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff',
        'Content-Security-Policy':"default-src 'self'; style-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"})
    return response

def filters(default=False):
    values = {key: request.args.get(key, '').strip() for key in ('inicio','fim','via','nr')}
    if default and not request.args and backend == 'api':
        today = date.today()
        values.update(inicio=today.replace(day=1).isoformat(), fim=today.isoformat())
    elif default and not request.args:
        bounds = execute('SELECT MIN(data_venda) AS inicio, MAX(data_venda) AS fim FROM vendas')[0]
        values.update(zip(('inicio','fim'), (str(bounds[key] or '') for key in ('inicio','fim'))))
    try:
        dates = [date.fromisoformat(values[key]) for key in ('inicio','fim')]
        if [day.isoformat() for day in dates] != [values['inicio'], values['fim']] or dates[0] > dates[1]:
            raise ValueError
    except ValueError:
        return values, 'Informe um intervalo de datas válido.'
    if (dates[1] - dates[0]).days >= MAX_REPORT_DAYS:
        return values, f'Informe um período de até {MAX_REPORT_DAYS} dias.'
    if len(values['via']) > 80:
        return values, 'Informe uma via de até 80 caracteres.'
    values['via'] = values['via'].upper()
    if values['nr']:
        numbers = [number.strip() for number in values['nr'].split(',')]
        if len(numbers) > 30 or any(not re.fullmatch(r'[0-9]{1,20}', number) for number in numbers):
            return values, 'Informe até 30 NRs de até 20 dígitos, separados por vírgula.'
        values['nr'] = ', '.join(dict.fromkeys(numbers))
    return values, None

@app.errorhandler(ApiError)
def api_error(error):
    values = {key: request.args.get(key, '') for key in ('inicio', 'fim', 'via', 'nr')}
    return render_template('index.html', f=values, error=str(error), groups=groups, rows=[]), error.status_code

@app.get('/')
def index():
    values, error = filters(default=True)
    selected = request.args.get('grupo', '')
    if selected and selected not in groups:
        error = 'Selecione um grupo de convênios válido.'
    searched = bool(request.args) and not error
    records = filtered_sales(execute, values, 'venda') if searched else []
    breakdown = totals(records, sales_group)
    by_group = {key: [] for key in groups}
    for record in records:
        by_group[sales_group(record)].append(record)
    composition = {
        key: sorted(totals(items, lambda record: record['convenio'] or 'Sem convênio').items())
        for key, items in by_group.items()
    }
    return render_template(
        'index.html', f=values, error=error, groups=groups,
        searched=searched, selected=selected, breakdown=breakdown,
        detail=records, sales_group=sales_group,
        composition=composition, total_count=len(records),
        total_gross=sum(record['bruto'] for record in records),
    ), 400 if error else 200

DETAIL = dict(zip(
    'DATA|NOME|CPF|MATRÍCULA|BANCO|CONVÊNIO|OPERAÇÃO|CREDOR|PARCELAS|PMT ATUAL|VL PARCELA|BRUTO|LÍQUIDO|DATA ENVIO (VISITA)|VIA|OBS|TABELA|TAXA|UF|CIDADE|TELS|VENDEDOR|STATUS ANÁLISE|COD VENDA|NR FECHAMENTO'.split('|'),
    'data_venda nome cpf matricula banco convenio operacao credor parcelas pmt_atual vl_parcela bruto liquido data_visita via obs tabela taxa uf cidade tels vendedor status cod_venda nr'.split()))

def append(sheet, values):
    sheet.append(list(values))
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = 's'

@app.get('/exportar/<kind>')
def export(kind):
    if backend == 'api' and kind in CATEGORIES and kind != 'venda':
        abort(422, 'A API não fornece os campos necessários para esta categoria.')
    if kind != 'resumo' and kind not in CATEGORIES:
        abort(404)
    values, error = filters()
    if error:
        abort(400, error)
    selected = request.args.get('grupo', '')
    if selected and (kind != 'venda' or selected not in groups):
        abort(400, 'Selecione um grupo de convênios válido.')
    book = Workbook()
    sheet = book.active
    sheet.title = 'Resumo' if kind == 'resumo' else 'Analítico'
    if kind == 'resumo':
        records = filtered_sales(execute, values, 'venda')
        breakdown = totals(records, sales_group)
        append(sheet, ['Convênio', 'Registros', 'Valor bruto'])
        for key, label in groups.items():
            count, gross = breakdown.get(key, (0, 0))
            append(sheet, [label, count, Decimal(gross) / 100])
        append(sheet, ['Total', len(records), Decimal(sum(row['bruto'] for row in records)) / 100])
        for cell in sheet['C'][1:]:
            cell.number_format = '"R$" #,##0.00'
    else:
        append(sheet, DETAIL)
        for record in filtered_sales(execute, values, kind):
            if selected and sales_group(record) != selected:
                continue
            item = dict(record)
            item['status'] = item['adm']
            if item['adm'] in ('OK','CLIENTE ACEITOU NOVOS VALORES','DADOS BANCARIOS CONFIRMADOS','DOC. REGULARIZADO'):
                item['status'] = item['digitacao']
                if item['digitacao'] == 'REPROVADO' and item['cancelamento'] == CANCELAMENTOS[0]:
                    item['status'] = 'DESISTIU DO EMPRESTIMO ADM'
            if backend == 'api':
                item['status'] = item['status_analise']
            for key in ('pmt_atual','vl_parcela','bruto','liquido','taxa'):
                item[key] /= 100
            append(sheet, (item[key] for key in DETAIL.values()))
    sheet.freeze_panes = 'B2'
    sheet.auto_filter.ref = sheet.dimensions
    meta = book.create_sheet('Filtros')
    for label, key in zip(('Data inicial','Data final','Via','NR'), values):
        append(meta, (label, values[key] or 'Todos'))
    if selected:
        append(meta, ('Convênio', groups[selected]))
    output = BytesIO()
    book.save(output)
    output.seek(0)
    return send_file(output, as_attachment=True, download_name=f'vendas-{kind}.xlsx')

if __name__ == '__main__':
    from waitress import serve
    print('http://127.0.0.1:8000', flush=True)
    serve(app, host='127.0.0.1', port=8000)
