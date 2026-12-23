# AdvertiserStats (estatísticas por anunciante e relatório por e-mail)

`view_name`: `advertiser_stats` · papéis: `ADMIN` · base: `/api/v1/advertiser-stats/`

Legado: `Estatistica.php` (tabela por imobiliária) e `EstatisticaDispararRelatorio.php`
(envio). Os números de cada linha são os mesmos do relatório que o anunciante recebe
(`AdvertiserStatsService.period`, do app `advertiser`), calculados para todos de uma vez
em consultas agrupadas. A permissão nasce com o `manage.py seedpermissions`.

Toda resposta usa o envelope `{success, status, message, data, error}`.

| Método | URL | Permissão |
|---|---|---|
| GET | `/api/v1/advertiser-stats/` | `READ` |
| GET | `/api/v1/advertiser-stats/preview/` | `READ` |
| POST | `/api/v1/advertiser-stats/send/` | `CREATE` |

Período em todas as rotas: `start`, `end` (`YYYY-MM-DD`, inclusivos, dias no horário de
Brasília). Sem datas, o mês corrente (como o legado). No máximo 366 dias.

## GET /api/v1/advertiser-stats/

Query params: `start`, `end`, `portal` (UUID; inclui os anunciantes dos portais combinados
a ele, como o `getIdPortalCombinado()` do legado).

Entram os anunciantes publicados e não excluídos.

`data`:

- `start`, `end`, `period_label` ("Novembro/2026" para mês fechado; senão
  "01/12/2026 a 22/12/2026").
- `rows[]` (corretores e imobiliárias, mais oportunidades primeiro): `id`, `name`, `type`,
  `type_label`, `portal`, `portal_name`, `logo_url`, `email` (vazio quando o anunciante não
  tem e-mail real, ou seja, não pode receber), `notify_by_email`, `properties` (ativos hoje),
  `views`, `phone_clicks`, `whatsapp_clicks`, `inquiries`, `property_requests` (encomendas
  criadas no período que o admin repassou ao anunciante), `total_leads` (telefone + WhatsApp +
  mensagens + encomendas), `performance` (`total_leads / properties × 100`, 2 casas; `null`
  sem imóveis) e `suggested` (vem marcado para envio: tem e-mail, tem imóvel e teve telefone,
  WhatsApp ou mensagem no período; regra do legado, sem olhar `notify_by_email`).
- `owners`: proprietários (pessoa física) somados numa linha, como no legado: `count`,
  `properties`, `views`, `phone_clicks`, `whatsapp_clicks`, `inquiries`, `total_leads`.
- `totals`: soma de tudo (`rows` + `owners`), com `property_requests` contando cada
  encomenda uma vez e `performance` geral.

## GET /api/v1/advertiser-stats/preview/

Query params: `advertiser` (UUID, obrigatório), `start`, `end`.

O e-mail de relatório do anunciante, renderizado como ele vai receber, sem enviar nada.

`data`: `to_email` (vazio sem e-mail real), `to_name`, `subject`, `html` (documento
completo, para um `iframe` com `srcdoc`) e `can_send`.

Título e assunto: mês fechado usa "Relatório mensal" (assunto "Relatório Mensal", como no
legado); outro período usa "Relatório do período".

## POST /api/v1/advertiser-stats/send/

Body: `advertisers` (lista de UUID, 1 a 1000), `start`, `end`.

Coloca o envio na fila depois do commit (`core/services/background_tasks.py`) e responde
na hora. Anunciante sem e-mail real fica de fora. Cada e-mail vira uma linha em `Dispatch`
(`kind` `monthly_report`), visível em Disparos. Não marca o mês como enviado no
`ScheduledTaskRun` do `send_monthly_reports` (é envio avulso).

`data`: `queued` (quantos entraram na fila) e `skipped[]` (nomes dos que ficaram de fora
por não ter e-mail).
