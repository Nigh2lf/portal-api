# RejectedFeature (característica rejeitada)

`view_name`: `feature` (a mesma do catálogo, com `view_read`: quem vê a tela opera) ·
papéis: `ADMIN` · base: `/api/v1/rejected-features/`

Nomes de característica que os feeds XML mandam e o catálogo (`Feature`) não reconhece.
É um resumo calculado a partir de `Property.extra_features` e
`Property.extra_condominium_features` (imóveis não excluídos), refeito no fim de cada
importação. Decisão D19 do ARQUITETURA.md.

| Método | URL | O que faz |
|---|---|---|
| GET | `/api/v1/rejected-features/` | Lista paginada |
| POST | `/api/v1/rejected-features/{id}/link/` | Aceita o nome como sinônimo de uma característica |
| POST | `/api/v1/rejected-features/refresh/` | Refaz a lista agora |

## GET /api/v1/rejected-features/

Query params: `search` (`name`), `scope`, `ordering` (`properties_count`, `name`,
`last_seen_at`, `created_at`; padrão `-properties_count`), `page`, `page_size`.

`data.results[]`: `id`, `scope`, `name`, `properties_count`, `last_seen_at`, `created_at`.

## POST /api/v1/rejected-features/{id}/link/

Body: `feature` (UUID de `Feature` do mesmo escopo).

Grava o nome em `Feature.import_aliases`, troca o texto pelo vínculo nos imóveis que têm o
nome hoje, tira o nome da lista e limpa o cache público.

`data`: `feature`, `feature_name`, `alias`, `properties_linked`.
Erros: `400` em `error.feature` (escopos diferentes; nome já aceito por outra
característica), `404`.

## POST /api/v1/rejected-features/refresh/

`data`: `total` (nomes na lista depois do recálculo).
