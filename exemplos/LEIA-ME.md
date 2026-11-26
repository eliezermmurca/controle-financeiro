# Extratos de exemplo (fictícios)

Arquivos para testar **📥 Importar** sem usar dados reais.

| Arquivo | Formato |
|---|---|
| `Nubank_2026-12-05.csv` | Fatura do cartão Nubank (`date,title,amount`) |
| `NU_conta_2026-11.csv` | Extrato da conta Nubank (`Data,Valor,Identificador,Descrição`) |
| `extrato_exemplo.ofx` | OFX ("Money 2000"), o formato que os principais bancos exportam |
| `extrato_outro_banco.csv` | CSV de banco com título, colunas Débito/Crédito e linhas de saldo |
| `modelo_importacao.csv` | **Modelo** para copiar sua própria planilha (também em Importar → arquivo modelo) |

## Modelo de importação

```
Data;Descrição;Valor;Identificador
01/11/2026;Salário Empresa Exemplo;5200,00;
01/11/2026;Mercado Bom Preço;-287,35;
```

- **Data**: `dd/mm/aaaa` (ou `aaaa-mm-dd`).
- **Descrição**: o texto do lançamento; é com ele que as regras aprendem a categoria.
- **Valor**: negativo = saída de dinheiro, positivo = entrada. Aceita `1.234,56` ou `1234.56`.
  Em vez de Valor, podem ser duas colunas **Débito** e **Crédito**.
- **Identificador** (opcional): um código único do banco; evita duplicar se importar de novo.
- Separador `;` ou `,`. Outras colunas são guardadas mas não usadas.

Na tela Importar, abra **🏦 Conta dos arquivos CSV** para dizer de qual conta é o arquivo (ela é
criada na primeira vez). Para fatura de cartão em que as compras aparecem positivas, marque
**inverter sinais**.

## O que observar na revisão

A compra repetida na mesma cafeteria (duas iguais no mesmo dia continuam valendo), a parcela 2/5,
aplicações e resgates (viram transferência), o Pix para "Ana Exemplo" (cadastre esse nome como seu
para virar transferência), o pagamento da fatura (ignorado) e as linhas de saldo (avisadas e
deixadas de fora). Nada entra nos lançamentos antes de você clicar em **Confirmar**, e o lote pode
ser desfeito.
