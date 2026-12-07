# Painel Solar (usina GoodWe) — onde paramos

Atualizado em 07/12/2026 (migracao para o SEMS+ concluida).

## O que é

Monitor + painel público da usina solar do Edval (5 microinversores GoodWe
GW2000-MIS). Duas funções: alertar por e-mail quando um microinversor para
de gerar, e publicar um painel em painelsolar.berluc.com.br.

- Código local: `~/.goodwe-monitor/` (o que roda em produção está em `ci/`)
- Repositório: `IbyangaEdi/UsinaSolar` (GitHub Actions a cada 30 min)
- Site: painelsolar.berluc.com.br (GitHub Pages)
- Conta SEMS: edval.santana@hotmail.com — servidor **Americas (us)**
- ID da usina: `33ce298a-1da6-44d1-8357-b4c1bb810deb` ("Edval Santana")

## O que quebrou (resolvido em 07/12/2026)

Em 10/11/2026 o painel congelou e os alertas pararam. Causa: a GoodWe migrou
a usina do portal antigo (semsportal.com) para o **SEMS+**
(semsplus.goodwe.com). A API velha continua respondendo "sucesso" mas com
dados vazios, e a consulta de listagem passou a levar 30s — acima do timeout
de 25s dos scripts. 84 execuções do Actions falharam em sequência.

A usina NUNCA parou de gerar. O histórico que mostra zero desde 28/10 é
cegueira do monitor, não falha do equipamento.

## A API nova (engenharia reversa concluída)

Cliente pronto e testado: `~/.goodwe-monitor/semsplus.py`

- Gateway: `https://us-gateway.semsportal.com/web/sems/`
- Login: `POST sems-user/api/v1/auth/cross-login`
  corpo `{account, pwd, agreement:1, isLocal:false, isChinese:false}`
  onde **pwd = base64(md5_hex(senha))**
- Toda requisição leva dois cabeçalhos:
  - `token`: JSON `{uid, timestamp, token, client:"semsPlusWeb", version,
    language, uuid}` — o **uuid é obrigatório dentro desse JSON**, sem ele a
    API devolve C0602 "account_login_abnormal"
  - `X-Signature`: `base64( sha256("<ts>@<uid>@<token>") + "@" + <ts> )`
- É obrigatório mandar `User-Agent` de navegador + `Origin`/`Referer` de
  https://semsplus.goodwe.com. Sem isso a API devolve 100004 parameter_error.

Endpoints que o projeto usa:

| O quê | Chamada |
|---|---|
| Potência agora | `GET sems-plant/api/stations/flow?stationId=` → `pAc` (kW), `status` |
| Energia e receita | `POST sems-plant/api/stations/production` com `{stationId, items:["profitProStats","proSystemTotalStats"], dimension:"day"\|"month"\|"year", startTime, endTime}` |
| Lista de inversores | `POST sems-plant/api/web/device/station/page` com `{stationId, current:1, size:50}` → sn, name, model, **status (5 = normal)** |
| Status agregado | `GET sems-plant/api/stations/device/all-status?stationId=` |
| Dados da usina | `POST sems-plant/api/portal/stations/basic/info?stationId=` |
| CO2/árvores | `GET sems-plant/api/stations/env/contribution?stationId=` |

`dimension:"total"` não existe (erro S0327). Use `year`.

## Leitura de validação (07/12/2026 16:12)

Portal e cliente batem: 1,367 kW agora, 61,20 kWh hoje, R$ 67,32,
454,0 kWh em dezembro, 15.300,2 kWh em 2026, 5 de 5 inversores status 5.

## Estado atual: funcionando

Migracao concluida em 07/12/2026.

- `scripts/semsplus.py` — cliente da API nova (no repo e em ~/.goodwe-monitor)
- `check_goodwe.py` — alerta por status do microinversor (5 = normal), limiar
  de 2 leituras seguidas, so dentro da janela de sol (7h-17h)
- `generate_dashboard.py` — so a camada de dados mudou; o HTML e o mesmo
- GitHub Actions voltou a passar (era 84 falhas seguidas)
- HTTPS do dominio reemitido e obrigatorio (estava sem certificado)
- Canal de e-mail testado de ponta a ponta em 07/12/2026

### Mudancas de comportamento em relacao ao que existia antes

1. O alerta era por **potencia zerada** por unidade. A API nova nao expoe
   potencia por microinversor, so **status**. O criterio virou `status != 5`.
2. O KPI "Total historico" virou "Neste ano": `dimension:"total"` nao existe
   na API nova (erro S0327).
3. O card do microinversor mostra status + modelo no lugar de kW e kWh.
4. O botao "Atualizar agora" so recarrega a pagina (ver abaixo).

### Pendencia de seguranca — ACAO DO EDVAL

O painel publicava um `github_pat` dentro do HTML, em base64, para o botao
"Atualizar agora" disparar o workflow pelo navegador. A pagina e publica:
o token esteve legivel por qualquer visitante desde agosto de 2026.

Ja foi removido da pagina em 07/12/2026, mas **continua no historico de
commits do repositorio**. O token precisa ser revogado no GitHub:
Settings > Developer settings > Personal access tokens. Depois de revogar,
remover tambem o secret `GH_DISPATCH_TOKEN` do repositorio (ninguem mais
usa) e a linha `GH_DISPATCH_TOKEN` do passo do workflow — o push dessa
alteracao precisa de um token com escopo `workflow`, que o gh local nao tem.

## Armadilha conhecida

Isso é API privada, sem contrato. A GoodWe pode trocar a assinatura ou a
criptografia da senha em qualquer atualização do portal — foi exatamente
assim que o projeto quebrou em 10/11. Se parar de novo, o caminho é
recapturar as chamadas pelo navegador logado e comparar com este documento.
