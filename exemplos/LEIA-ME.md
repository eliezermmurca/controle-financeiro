# Extratos de exemplo (fictícios)

Arquivos no formato do Nubank para testar **📥 Importar** sem usar dados reais.

| Arquivo | Formato |
|---|---|
| `Nubank_2026-12-05.csv` | Fatura do cartão (`date,title,amount`) |
| `NU_conta_2026-11.csv` | Extrato da conta (`Data,Valor,Identificador,Descrição`) |

O que observar na revisão: a compra repetida na mesma cafeteria (duas iguais no mesmo dia continuam
valendo), a parcela 2/5, a aplicação e o resgate (viram transferência), o Pix para "Ana Exemplo"
(cadastre esse nome como seu para virar transferência) e o pagamento da fatura.
Nada entra nos lançamentos antes de você clicar em **Confirmar**, e o lote pode ser desfeito.
