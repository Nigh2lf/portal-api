# PropertyViewStats (acessos aos imóveis por dia)

`view_name`: `property_view_stats` · papéis: `ADMIN` · base: `/api/v1/property-view-stats/`

Relatório das visualizações do detalhe dos imóveis no site (`PropertyView`, gravadas
pela API pública a cada abertura do detalhe). Só leitura. A permissão nasce com o
`manage.py seedpermissions`.

Toda resposta usa o envelope `{success, status, message, data, error}`.

| Método | URL | Permissão |
|---|---|---|
| GET | `/api/v1/property-view-stats/` | `READ` |
| GET | `/api/v1/property-view-stats/views/` | `READ` |

## GET /api/v1/property-view-stats/

Query params (todos opcionais):

- `start`, `end` (`YYYY-MM-DD`, inclusivos, dias no horário de Brasília). Sem `end`,
  hoje; sem `start`, 30 dias terminando em `end`. No máximo 366 dias.
- `advertiser` (UUID): só os imóveis do anunciante.
- `portal` (UUID): só as visualizações feitas no portal.

`data`:

- `start`, `end` (`YYYY-MM-DD`): o período aplicado.
- `total` (int): visualizações no período.
- `mobile_views` (int): parte do `total` vinda de celular (user agent com "Mobile").
- `properties_viewed` (int): imóveis distintos vistos (os apagados não entram).
- `daily_average` (float, 1 casa): `total` / dias do período.
- `days[]`: um item por dia do período, inclusive os sem visualização:
  `date` (`YYYY-MM-DD`), `views`, `mobile_views`.
- `top_properties[]` (até 10, mais vistos primeiro): `property` (UUID), `reference_code`,
  `title`, `advertiser_name`, `views`. Agrupa só por imóvel: as visualizações de imóveis
  já apagados (FK `SET_NULL`) vêm somadas numa única linha com `property`, `reference_code`
  e `title` vazios, que o admin mostra como "Imóvel excluído".
- `top_advertisers[]` (até 10, mais vistos primeiro; `[]` quando há `advertiser`):
  `advertiser` (UUID), `name`, `views`.

Erros `400` em `start`: data inicial depois da final; período maior que 366 dias.

## GET /api/v1/property-view-stats/views/

Cada visualização de um dia, mais recente primeiro. Query params: `date`
(`YYYY-MM-DD`, obrigatório, dia no horário de Brasília), `advertiser` (UUID),
`portal` (UUID), `page`, `page_size` (até 100).

`data.{count,total_pages,page,page_size,results}`; `results[]`: `id`, `created_at`
(horário de Brasília, sem fuso), `property` (UUID ou `null` se o imóvel foi apagado),
`property_reference_code`, `property_title` (`null` se apagado), `advertiser`,
`advertiser_name`, `portal`, `portal_name`, `ip_address`, `is_mobile`, `referer`.

Erro `400` sem `date`. Só a tabela de visualizações é paginada; imóvel, anunciante e
portal são buscados depois, pelos ids da página.

As visualizações apagadas pelo `condense_statistics --purge-views` não entram: o
relatório só conta as linhas ainda guardadas.
