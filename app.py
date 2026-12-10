from io import BytesIO
from datetime import date
import re
from flask import Flask, request, render_template, send_file, abort
from openpyxl import Workbook
from sales import CATEGORIES, VIAS, CANCELAMENTOS, summary, filtered_sales
from database import backend, execute
from sales_api import ApiError


app = Flask(__name__)
app.config['TRUSTED_HOSTS'] = ['localhost', '127.0.0.1']
groups = ('INSS', 'Exército', 'Outros', 'Total')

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
    if values['via'] and values['via'] not in VIAS:
        return values, 'Selecione uma via válida.'
    if values['nr'] and not re.fullmatch('[0-9]{1,20}', values['nr']):
        return values, 'Informe um NR numérico de até 20 dígitos.'
    return values, None

@app.errorhandler(ApiError)
def api_error(error):
    values = {key: request.args.get(key, '') for key in ('inicio', 'fim', 'via', 'nr')}
    return render_template('index.html', f=values, error=str(error), vias=VIAS, groups=groups, rows=[]), 502

@app.get('/')
def index():
    values, error = filters(default=True)
    search_submitted = bool(request.args)
    return render_template('index.html', f=values, error=error, vias=VIAS, groups=groups,
        rows=summary(execute, values) if search_submitted and not error else [], api_limited=backend == "api"), 400 if error else 200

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
    book = Workbook()
    sheet = book.active
    sheet.title = 'Resumo' if kind == 'resumo' else 'Analítico'
    if kind == 'resumo':
        append(sheet, ['Categoria'] + [f'{g} {m}' for g in groups for m in ('Qtd','Valor','%')])
        for _, label, metrics in summary(execute, values):
            if backend == "api" and label != CATEGORIES["venda"][0]:
                append(sheet, [label, "Indisponível na API"])
                continue
            append(sheet, [label] + [v for count, amount, pct in metrics
                for v in (count, amount, None if pct is None else pct / 100)])
            for col in (4,7,10,13):
                sheet.cell(sheet.max_row, col).number_format = '0.00%'
    else:
        append(sheet, DETAIL)
        for record in filtered_sales(execute, values, kind):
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
    output = BytesIO()
    book.save(output)
    output.seek(0)
    return send_file(output, as_attachment=True, download_name=f'vendas-{kind}.xlsx')

if __name__ == '__main__':
    from waitress import serve
    print('http://127.0.0.1:8000', flush=True)
    serve(app, host='127.0.0.1', port=8000)
