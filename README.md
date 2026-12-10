# Acompanhamento de vendas

Protótipo local sem login, com SQLite em memória e 480 vendas fictícias geradas a cada início.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Abra http://127.0.0.1:8000. O Waitress escuta apenas nessa interface.

Filtre por datas inclusivas, via e NR (por exemplo, 000001). Baixar resumo inclui todas as categorias. Baixar analítico na linha Venda inclui todo o detalhe filtrado. Ambos geram XLSX com uma aba de filtros.

A base fictícia tem uma linha por venda. As diferenças de condições entre resumo e analítico para Não Retornou e Aprovado Ag. Imagem OK seguem o VB.NET. A granularidade do PIVOT e dos joins requer homologação antes de integrar uma base real.
## SQL Server

O arquivo .env mantém o modo demo por padrão. Para usar SQL Server, instale o Microsoft ODBC Driver 18 e preencha SALES_SQLSERVER_CONNECTION_STRING. Use o exemplo de autenticação do Windows ou forneça as credenciais na string de conexão. Mude SALES_DB_BACKEND para sqlserver e reinicie o Flask. Use uma conta com permissão SELECT na view. O arquivo .env está no .gitignore.

O adaptador consulta dbo.vw_acompanhamento_vendas. A view deve mapear as tabelas reais para os nomes de colunas definidos no CREATE TABLE de sales.py, com uma linha por venda. Use data_venda como DATE, NR como texto e valores monetários inteiros em centavos. A view deve expor apenas a base que a aplicação pode consultar. O ambiente demo continua disponível ao selecionar SALES_DB_BACKEND=demo. A criação e homologação da view dependem do esquema e das permissões do banco real.

## API de vendas

Selecione `SALES_DB_BACKEND=api` no .env. Informe `SQL_AUTH` exatamente como fornecido, `SQL_SERVER` e `SQL_DATABASE`. Como compatibilidade, `API_AUTH_TOKEN` é usado quando `SQL_AUTH` está vazio. O cliente envia o segredo diretamente no cabeçalho Authorization e chama FECHAMENTO_VENDA sem prefixo. O período segue para a procedure, e Via e NR são aplicados localmente. O cliente valida Resposta.Status_resposta antes de ler Resposta.Table. Se necessário, configure REQUESTS_CA_BUNDLE com a CA corporativa em PEM. Reinicie o Flask após alterar o .env.
## Limites de consulta

Os filtros aceitam até 365 dias corridos, contando as duas datas. A API aceita até 8 MiB de JSON descomprimido e até 10.000 registros retornados pela procedure. No modo SQL Server, o relatório aceita até 10.000 linhas da consulta. Quando o limite é atingido, reduza o período. O relatório e o Excel só são entregues quando a consulta completa cabe nos limites.

Em caso de falha da API, use a referência exibida na página para localizar o código de diagnóstico e a duração no console. O console não inclui a mensagem bruta da procedure. O acesso local segue sem login.
