#!/usr/bin/env python3
"""Lê as taxas de crédito imobiliário que os bancos publicam (Open Finance, dados abertos) e as médias do Banco Central.
Não usa dado de cliente. Grava taxas.json nesta pasta e mostra o que mudou desde a última leitura.
Uso: python3 ler_taxas.py"""
import json, os, ssl, datetime, urllib.request, urllib.parse
AQUI = os.path.dirname(os.path.abspath(__file__)) + '/'
# Caixa, Bradesco e Inter usam a raiz da ICP-Brasil. Impressão digital conferida com a lista de raízes confiáveis da Microsoft (agosto de 2020).
CTX = ssl.create_default_context(cafile=os.environ.get('SSL_CERT_FILE'))
CTX.load_verify_locations(AQUI + 'icp-brasil-raiz-v10.pem')
BANCOS = {'Caixa': 'https://api.openbanking.caixa.gov.br', 'Itaú': 'https://api.itau', 'Bradesco': 'https://api.bradesco.com/bradesco', 'Santander': 'https://openbanking.api.santander.com.br', 'Banco do Brasil': 'https://opendata.api.bb.com.br', 'Banco Inter': 'https://api.openbanking.bancointer.com.br', 'Sicredi': 'https://api.sicredi.com.br'}
BC = {'CAIXA ECONOMICA FEDERAL': 'Caixa', 'ITAÚ UNIBANCO S.A.': 'Itaú', 'BCO BRADESCO S.A.': 'Bradesco', 'BCO SANTANDER (BRASIL) S.A.': 'Santander', 'BCO DO BRASIL S.A.': 'Banco do Brasil', 'BANCO INTER': 'Banco Inter', 'BANCO COOPERATIVO SICREDI': 'Sicredi', 'BANCO SICOOB S.A.': 'Sicoob', 'APE POUPEX': 'Poupex'}
MIN_FATIA = .10   # ignora faixa com menos de 10% dos clientes
SUBSIDIADA = 9.5  # na linha regulada, abaixo disso é FGTS/Pró-Cotista, que nem todo cliente pode usar

def pega(u):
    r = urllib.request.Request(u, headers={'Accept': 'application/json', 'User-Agent': 'leitor-taxas/1.0'})
    with urllib.request.urlopen(r, timeout=60, context=CTX) as f:
        return json.load(f)

def ano(m):
    return round(((1 + float(m)) ** 12 - 1) * 100, 2)

def banco(base):
    itens, p = [], 1
    while True:
        j = pega(f'{base}/open-banking/opendata-financings/v1/personal-financings?page={p}&page-size=100')
        d = j.get('data') or []
        itens += d if isinstance(d, list) else [d]
        if p >= ((j.get('meta') or {}).get('totalPages') or 1) or p > 50:
            break
        p += 1
    out = {}
    for i in itens:
        li = {'SFH': 'sfh', 'SFI': 'livre'}.get(i.get('type', '')[-3:]) if 'IMOBILIARIO' in i.get('type', '') else None
        for r in i.get('interestRates') or [] if li else []:
            if r.get('referentialRateIndexer') != 'POS_FIXADO_TR_TBF':
                continue
            f = [(ano(a['indexer']['rate']), float(a['customers']['rate'])) for a in r['applications']]
            f = sorted(x for x in f if x[0] > 0 and x[1] >= MIN_FATIA and (li != 'sfh' or x[0] >= SUBSIDIADA))
            if f:
                out[li] = [f[0][0], f[-1][0]]
    return out

def medias():
    hoje = datetime.date.today().replace(day=1)
    q = 'https://olinda.bcb.gov.br/olinda/servico/taxaJuros/versao/v2/odata/TaxasJurosMensalPorMes?$top=2000&$format=json&$filter='
    for _ in range(4):
        hoje = (hoje - datetime.timedelta(days=1)).replace(day=1)
        mes = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez'][hoje.month - 1] + f'-{hoje.year}'
        v = pega(q + urllib.parse.quote(f"contains(Modalidade,'imobili') and Mes eq '{mes}'"))['value']
        o = {'sfh': {}, 'livre': {}}
        for x in v:
            if 'referenciado em TR' in x['Modalidade'] and x['InstituicaoFinanceira'] in BC:
                o['sfh' if 'reguladas' in x['Modalidade'] else 'livre'][BC[x['InstituicaoFinanceira']]] = x['TaxaJurosAoAno']
        if o['sfh']:
            return f'{hoje:%Y-%m}', o
    raise SystemExit('Banco Central sem dados recentes')

ant = json.load(open(AQUI + 'taxas.json')) if os.path.exists(AQUI + 'taxas.json') else {}
hoje, falhas, of = datetime.date.today().isoformat(), [], {}
for n, b in BANCOS.items():
    try:
        x = banco(b)
        if not x:
            raise ValueError('sem taxa imobiliária')
        of[n] = {**x, 'lido': hoje}
    except Exception as e:
        falhas.append(f'{n}: {e}')
        if n in ant.get('of', {}):
            of[n] = ant['of'][n]  # mantém a última leitura, com a data dela
try:
    ref, bc = medias()
except Exception as e:
    falhas.append(f'Banco Central: {e}')
    ref, bc = ant['ref'], ant['bc']
try:
    tr = 1.0
    for x in pega('https://api.bcb.gov.br/dados/serie/bcdata.sgs.7811/dados/ultimos/12?formato=json'):
        tr *= 1 + float(x['valor']) / 100
    tr = round((tr - 1) * 100, 2)
except Exception as e:
    falhas.append(f'TR: {e}')
    tr = ant.get('tr', 0)
novo = {'lido': hoje, 'ref': ref, 'tr': tr, 'of': of, 'bc': bc}
limpa = lambda t: {**{k: v for k, v in t.items() if k != 'lido'}, 'of': {b: {k: v for k, v in x.items() if k != 'lido'} for b, x in t.get('of', {}).items()}}
mudou = [f"{b} {l}: {ant.get('of', {}).get(b, {}).get(l)} -> {x[l]}" for b, x in of.items() for l in ('sfh', 'livre') if l in x and ant.get('of', {}).get(b, {}).get(l) != x[l]]
print('MUDOU' if limpa(ant) != limpa(novo) else 'IGUAL')
print('\n'.join(mudou))
print('FALHAS:', falhas or 'nenhuma')
json.dump(novo, open(AQUI + 'taxas.json', 'w'), ensure_ascii=False, indent=1)
print(json.dumps(novo, ensure_ascii=False))
