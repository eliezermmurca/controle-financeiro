# 💜 Finanças — controle financeiro pessoal

Aplicativo web local, de um usuário só, que substitui o lançamento manual numa planilha de Excel.
Importa extratos dos principais bancos (OFX ou CSV), evita duplicatas, categoriza com regras que aprendem, acompanha
patrimônio, investimentos e bens (com tabela FIPE) e mostra relatórios, orçamento, metas e
simuladores de financiamento.

Também é um projeto de portfólio de engenharia de dados: camadas bruta → tratada → relatórios,
dinheiro em inteiros, migração reconciliada centavo a centavo e testes para toda a lógica de valores.

> As telas abaixo usam **dados fictícios** (`python -m financas.demo`). Versão **1.2.0**.

| Painel | Lançamentos |
|---|---|
| ![Painel](docs/img/painel.png) | ![Lançamentos](docs/img/lancamentos.png) |
| **Patrimônio** | **Simuladores** |
| ![Patrimônio](docs/img/patrimonio.png) | ![Simuladores](docs/img/simuladores.png) |

## O que ele faz

| Tela | Para quê |
|---|---|
| 📊 **Painel** | KPIs com ▲▼ e mini-gráficos, alertas com ação, 8 gráficos (receitas × gastos, categorias, ritmo × orçamento, calendário de gastos…). Mês calendário ou ciclo do salário. |
| 📋 **Lançamentos** | Busca e filtros, edição, **lançamento manual**, **alteração em massa**, exportação para Excel/CSV. |
| 🎯 **Orçamento** | Limites por categoria, orçado × realizado, assinaturas recorrentes, tendência de 12 meses. |
| 🏁 **Metas** | Metas próprias (valor, data, quanto guardar por mês), reserva de emergência, economia mensal e aposentadoria. |
| 🧮 **Simuladores** | Financiamento imobiliário (SAC/Price), veículo, pessoal, consignado e consórcio com IOF, seguros, tarifas e **CET**; impacto nas suas finanças; calculadoras (à vista × parcelado, CET de proposta, quitação antecipada, amortização extra, juntar × financiar). |
| 💰 **Patrimônio** | Investimentos, saldos do mês, rendimento × CDI e IPCA, renda passiva, vencimentos e **bens** (carro/moto com valor **FIPE**, imóveis). |
| 📥 **Importar** | Extratos de **Itaú, Bradesco, Santander, BB, Caixa, Inter, C6, Nubank** e outros (OFX ou CSV), ou **qualquer CSV** com data, descrição e valor (há um arquivo modelo). Revise, confirme ou desfaça o lote inteiro. |
| 🧹 **Qualidade dos dados** | Duplicatas, campos vazios e outras pendências, resolvidas na própria tela. |
| 🏷️ **Categorias** | Criar, renomear e juntar categorias, motivos e formas de pagamento. |
| ⚙️ **Dados** | Carregar dados de exemplo num banco vazio ou **apagar tudo e recomeçar** (com cópia de segurança antes). |
| 👁️ **Ocultar valores** | Borra todos os valores em R$ para tirar prints e mostrar a tela a outras pessoas. |

## Bancos que dá para importar

| Banco | Como exportar o extrato | Conta | Cartão |
|---|---|---|---|
| **Nubank** | App → extrato/fatura → exportar **CSV** (ou OFX) | ✅ | ✅ |
| **Itaú** | Extrato → *Salvar em outros formatos* → **OFX/Money 2000** | ✅ | OFX ou modelo¹ |
| **Bradesco** | Saldos e extratos → salvar como **OFX (Money 2000)** | ✅ | OFX ou modelo¹ |
| **Santander** | Conta corrente → extrato → exportar **Money 2000 (OFX)** | ✅ | OFX ou modelo¹ |
| **Banco do Brasil** | Conta corrente → extrato → exportar **Money 2000+ (OFX)** | ✅ | modelo¹ |
| **Caixa** | Extrato por período → arquivo para gerenciadores → **OFX** | ✅ | OFX ou modelo¹ |
| **Inter** | Conta digital → extrato → **Exportar OFX** | ✅ | OFX ou modelo¹ |
| **C6 Bank** | Conta → extrato → exportar **OFX** | ✅ | OFX ou modelo¹ |
| BTG, Original, PagBank, Mercado Pago, PicPay, Safra, Neon, Sicredi, Sicoob | exportar **OFX** | ✅ | OFX ou modelo¹ |
| **Qualquer outro** ou sua planilha | **CSV** com Data, Descrição e Valor (ou Débito/Crédito), ou o [arquivo modelo](exemplos/modelo_importacao.csv) | ✅ | ✅ |

- **OFX** é o formato padrão que os bancos brasileiros oferecem (também chamado "Money 2000").
  O app reconhece o banco pelo código do arquivo e cria a conta sozinho ("Itaú Conta",
  "Inter Cartão"…). Os menus mudam de tempos em tempos; procure por *exportar* no extrato.
- **CSV:** o app acha as colunas pelo nome, aceita `;` ou `,`, pula títulos acima da tabela e
  avisa as linhas de saldo/total que deixou de fora. Você escolhe a conta na hora do envio.
- ¹ Nem todo banco exporta a **fatura do cartão** em OFX (o Banco do Brasil, por exemplo, oferece TXT). Nesse caso, copie as linhas para o modelo CSV e marque *cartão* na hora de importar.
- Os bancos não publicam arquivos de exemplo; os testes usam extratos fictícios nesses formatos
  (pasta [`exemplos/`](exemplos/LEIA-ME.md)). Se o arquivo do seu banco não for reconhecido, a
  tela mostra o motivo e a linha.

## Instalação (Windows)

**Jeito fácil (recomendado):**

1. Baixe o `.zip` da versão e descompacte (botão direito → **Extrair tudo**).
2. Dê dois cliques em **`Instalar Financas.bat`**. Se o Windows avisar que o arquivo veio da
   internet, clique em **Mais informações → Executar assim mesmo**.
3. Pronto. O instalador:
   - instala o **Python** sozinho, se faltar (pelo `winget` do Windows; precisa de internet);
   - copia o app para `%LOCALAPPDATA%\Programs\Financas` (não precisa de administrador);
   - instala os componentes e cria o atalho **Finanças**, com ícone próprio, na área de
     trabalho e no menu Iniciar;
   - registra o app em **Configurações → Apps instalados**, de onde dá para desinstalar;
   - abre o app no navegador, já com **dados fictícios de exemplo**.

Depois, abra sempre pelo atalho **Finanças**: o app roda em segundo plano, sem janela preta. Para
fechar, use **⏻ Encerrar app** no menu. Para atualizar, rode o instalador da versão nova: seus
dados são mantidos. Ao desinstalar, ele pergunta se deve apagar os dados ou guardar uma cópia em
**Documentos**.

**Sem instalar (pasta portátil):** com o Python 3.12+ já instalado, dê dois cliques em
**`Abrir Financas.bat`** dentro da pasta descompactada. Ele cria o ambiente em
`%LOCALAPPDATA%\ControleFinanceiro\.venv` e o atalho na área de trabalho. Mensagens ficam em
`Aplicativo/data/financas.log`; para ver o console, use `Abrir Financas.bat --console`.

O app só escuta em `127.0.0.1` (não fica acessível na rede) e funciona sem internet. As únicas
chamadas externas são: CDI, IPCA e Selic no Banco Central (semanal) e valores de veículos na
tabela FIPE (mensal, só com os códigos do veículo). Sem conexão, ele usa os valores guardados.

### Instalação manual (PowerShell)

```powershell
cd Aplicativo
py -3 -m venv "$env:LOCALAPPDATA\ControleFinanceiro\.venv"
$py = "$env:LOCALAPPDATA\ControleFinanceiro\.venv\Scripts\python.exe"
& $py -m pip install -r requirements-dev.txt
& $py -m pytest -q          # testes
& $py -m financas.cli serve  # http://127.0.0.1:8000
```

Para ver o app com dados fictícios, sem tocar nos seus: `& $py -m financas.demo` (porta 8001).

## Primeiro uso

Na primeira abertura o app vem com **dados fictícios** (a "Ana": 14 meses de salário e gastos,
investimentos, um carro e duas metas) para você explorar todas as telas. Uma faixa no topo avisa
enquanto eles estiverem lá. Para testar a importação, use os extratos fictícios da pasta
[`exemplos/`](exemplos/LEIA-ME.md).

**Para usar os seus dados:** **⚙️ Dados → Apagar todos os dados** (digite `APAGAR`). Uma cópia
completa é salva antes em `Aplicativo/data/backups/` e o app volta vazio. Se quiser rever o
exemplo depois, o mesmo lugar tem **Carregar dados de exemplo** (só com o banco vazio).
Se a planilha antiga (abaixo) ou o arquivo de saldos estiverem na pasta, o exemplo não é carregado.

Depois, use o que fizer sentido para você:

| Passo | O que fazer |
|---|---|
| Seu nome e metas | **Metas** → preencha nome, meta da reserva e premissas da aposentadoria. |
| Extratos | **Importar** → cadastre seus nomes (para reconhecer Pix para você mesmo) → arraste os arquivos (OFX do seu banco, CSV do Nubank ou de outro banco, ou CSV no modelo) → revise → **Confirmar**. Veja os [bancos suportados](#bancos-que-dá-para-importar). |
| Lançar à mão | **Lançamentos → ➕ Novo lançamento** (dinheiro, outros bancos…). |
| Investimentos | **Patrimônio → ➕ Novo investimento** e, todo mês, **Atualizar saldos do mês** (valores brutos de IR). |
| Bens | **Patrimônio → 🚗 Bens → ➕ Carro/moto** e busque o valor na FIPE. |
| Orçamento | **Orçamento** → limite por categoria. |

**Opcional — migrar uma planilha antiga.** Coloque `PlanilhaMestre.xlsx` na pasta raiz com uma aba
`DADOS - GeG` contendo a tabela `Gastos6` (colunas `Data | Item | Categoria | Descrição | Motivo | Forma | Tipo | Parcela | Parcela paga | Valor | …`).
Feche o Excel e abra o app: o histórico é migrado uma vez, só lendo o arquivo (o hash é conferido
antes e depois). Confira em **Qualidade dos dados** e rode `& $py -m financas.cli reconcile` para ver
planilha × app mês a mês. Se a planilha mudar depois, use `migrate-history --replace` (só antes de
importar extratos). Regras antigas podem vir de `sistema/regras_categorizacao.csv`, e saldos iniciais
de `Aplicativo/data/seed_ativos.csv` (formato no topo de `financas/parsers/assets_seed.py`).

## Arquitetura

```mermaid
flowchart LR
    subgraph Fontes
        X[Planilha antiga<br/>somente leitura]
        C[Extratos OFX e CSV<br/>Nubank, Itaú, BB, Inter…]
        M[Digitação na tela]
        B[API SGS<br/>Banco Central]
        F[Tabela FIPE]
    end
    subgraph App["Aplicativo (Flask + Waitress, 127.0.0.1)"]
        P[parsers<br/>um por formato] --> S[services<br/>regras de negócio puras]
        S --> R[repositories<br/>SQL parametrizado]
        W[web<br/>rotas + templates Jinja2] --> S
    end
    subgraph SQLite["SQLite (financas.db)"]
        RAW[(raw_sheet_row<br/>raw_statement_row<br/>raw_manual_row<br/>imutáveis)]
        TR[(entry, asset, asset_snapshot,<br/>rule, budget, goal, setting)]
        VW[[views de relatório<br/>v_cashflow, v_monthly_totals]]
    end
    X --> P
    C --> P
    M --> W
    B --> S
    F --> S
    R --> RAW
    R --> TR
    RAW -. rastreável .-> TR
    TR --> VW
```

- **web** só cuida de HTTP; **services** têm as regras (a maioria sem SQL, testável); **repositories** têm todo o SQL; **db** aplica migrações numeradas em `financas/db/migrations/`.
- Sem Node e sem build: ECharts 5.5.1 e a fonte Inter ficam em `financas/web/static/vendor/`.

### Camadas de dados

| Camada | Tabelas | Regras |
|---|---|---|
| Bruta | `raw_sheet_row`, `raw_statement_row`, `raw_manual_row`, `source_file`, `import_batch` | Registro exatamente como lido ou digitado (JSON), com arquivo, linha e lote. Triggers impedem UPDATE e DELETE. |
| Tratada | `entry` (lançamentos), `asset`, `asset_snapshot`, `rule`, `budget`, `goal`, `value_mapping` | Normalizada e editável; cada lançamento aponta para **exatamente um** registro bruto. Chaves estrangeiras e CHECKs no banco. |
| Relatórios | `v_cashflow`, `v_entry_realized`, `v_monthly_totals` e `repositories/dashboard.py` | Só lançamentos confirmados e já ocorridos; transferências entre contas próprias nunca entram em receitas e gastos. |

Problemas da planilha viram **alertas de revisão**, nunca correções silenciosas: duplicatas,
campos vazios, variações de nome (`Pix`/`PIX`), valores com 3 casas decimais e parcelas inválidas.

## Decisões

- **Dinheiro em milésimos de real (inteiros).** Planilhas antigas podem ter valores com 3 casas (ex.: −49,825); guardar em centavos perderia informação. Conversões só por `Decimal`; a tela arredonda para 2 casas.
- **Reconciliação como critério de aceite.** Ganhos e gastos de cada mês batem com a planilha com diferença zero; o lado "planilha" é calculado da camada bruta.
- **Outros bancos.** Os bancos não publicam arquivos de exemplo, mas Itaú, Bradesco, Santander, Banco do Brasil, Caixa, Inter e C6 exportam **OFX** ("Money 2000"), que é padrão; por isso ele é o formato recomendado. Para CSV, o app acha as colunas pelo nome (Data, Descrição/Histórico/Lançamento, Valor ou Débito/Crédito, Identificador/Documento), aceita `;` ou `,`, UTF-8 ou Windows-1252, pula títulos acima do cabeçalho e **avisa** as linhas de saldo/total que deixou de fora.
- **Deduplicação.** Conta: `Identificador` do banco (ou `FITID` do OFX). Cartão: impressão digital (conta, data, valor, descrição normalizada e **número da ocorrência** no arquivo), então duas compras iguais no mesmo dia continuam valendo. Também procura o lançamento no histórico e marca como "já lançado".
- **Nada entra sem revisão.** O upload grava a camada bruta e um lote pendente; só "Confirmar" escreve lançamentos. Um lote inteiro pode ser desfeito. Backup automático antes de migração, importação e desfazer (mantém 30).
- **Transferências.** Aplicações, resgates e Pix para você mesmo são `transfer` e ficam ligados a um ativo; servem para o rendimento, não para receitas e gastos.
- **Rendimento.** `ganho = saldo final − saldo inicial − aportes + resgates`; taxa = ganho ÷ (saldo inicial + ½ fluxo líquido). Mês sem saldo: o ganho cobre o intervalo. Valores **brutos** de IR. Bens e conta corrente não contam como renda passiva.
- **Financiamentos.** SAC e Price com TR; IOF de pessoa física 0,38% + 0,0082% ao dia (até 365 dias), isento no habitacional; seguros MIP/DFI; CET pela taxa interna de retorno; quitação antecipada a valor presente (CDC, art. 52 §2º). As taxas padrão são exemplos editáveis.
- **Alertas.** Duplicata exige mesma data, item, descrição, valor e forma. Assinatura exige o mesmo item e descrição em 3+ meses seguidos com valor estável.
- **Mercado e FIPE.** Séries SGS conferidas: CDI 12, IPCA 433, Selic 11, sempre com datas, janelas de até 10 anos, timeout e cache. FIPE pelo espelho público `parallelum.com.br` (sem cadastro), com cache de 30 dias.
- **Privacidade.** O `.gitignore` cobre banco, backups, `*.xlsx`, `*.csv`, `*.pdf` e arquivos com dados reais. Nomes pessoais, saldos e metas ficam só no banco local; testes e telas do README usam dados sintéticos.

## Estrutura

```
Instalar Financas.bat       instalador (Python, atalhos, Apps instalados, desinstalar)
Abrir Financas.bat          uso portátil: prepara, cria o atalho e inicia em segundo plano
instalador/                 instalar.ps1 e desinstalar.ps1
exemplos/                   extratos fictícios (Nubank, OFX, outro banco) e o modelo de importação
Aplicativo/
  financas/
    parsers/                planilha, Nubank (cartão e conta), OFX, CSV genérico, arquivo de ativos
    services/               migração, importação, dados de exemplo, rendimento, períodos, financiamentos, metas, mercado, FIPE
    repositories/           SQL
    db/migrations/          001…008 numeradas
    web/                    rotas, templates, CSS, JS e bibliotecas locais
    cli.py · launcher.py · demo.py
  tests/                    pytest + fixtures sintéticas
  data/                     banco e backups (fora do Git)
docs/                       STATUS, PHASES, imagens e mockup
```

## Testes e qualidade

```powershell
cd Aplicativo
& $py -m pytest -q
& $py -m ruff check .
```
