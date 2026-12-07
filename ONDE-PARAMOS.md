# Painel Solar (usina GoodWe) — onde paramos

Atualizado em 07/12/2026.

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

## O que falta

1. Reescrever `check_goodwe.py` sobre o cliente novo. O alerta era por
   potência zerada por inversor; a API nova não expõe potência por unidade,
   então o critério passa a ser `status != 5` durante o dia.
2. Reescrever a camada de dados de `generate_dashboard.py` (preservar o HTML).
3. Publicar no repositório e confirmar que o Actions volta a passar.
4. HTTPS do domínio está quebrado: o Pages está com `https_certificate: null`
   e `https_enforced: false`. Só http funciona. Precisa reemitir o certificado.
5. Decidir onde roda: Actions (não depende do Mac) ou launchd no Mac.

## Armadilha conhecida

Isso é API privada, sem contrato. A GoodWe pode trocar a assinatura ou a
criptografia da senha em qualquer atualização do portal — foi exatamente
assim que o projeto quebrou em 10/11. Se parar de novo, o caminho é
recapturar as chamadas pelo navegador logado e comparar com este documento.
