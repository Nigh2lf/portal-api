# AdvertiserLead (interessado em anunciar)

`view_name`: `advertiser_lead` · papéis: `ADMIN` · base: `/api/v1/advertiser-leads/`

Somente leitura e exclusão (`POST`/`PUT`/`PATCH` → `405`).

Toda resposta usa o envelope `{success, status, message, data, error}`.

| Método | URL | Permissão |
|---|---|---|
| GET | `/api/v1/advertiser-leads/` | `READ` |
| GET | `/api/v1/advertiser-leads/{id}/` | `READ` |
| DELETE | `/api/v1/advertiser-leads/{id}/` | `DELETE` |

## GET /api/v1/advertiser-leads/

Query params: `search` (`name`, `email`, `phone`, `company`, `message`),
`portal` (UUID), `created_at__gte`, `created_at__lte` (datetime ISO),
`ordering` (`name`, `email`, `company`, `created_at`), `page`, `page_size`.

`data.results[]`: `id`, `name`, `email`, `phone`, `company`, `portal` (UUID),
`portal_name`, `created_at`.

## GET /api/v1/advertiser-leads/{id}/

`data`: campos da listagem + `message`, `ip_address`, `referer`, `is_mobile`, `recaptcha_status` (`APPROVED` | `UNVERIFIED` = Google não respondeu | `DISABLED` | vazio nos antigos), `recaptcha_score` (ou `null`), `deleted_at`, `deleted_by_email` (ou `null`), `legacy_id`, `updated_at`.

## DELETE /api/v1/advertiser-leads/{id}/

Exclusão lógica: grava `deleted_at` e `deleted_by`; o registro sai das listagens
(do admin, do painel do anunciante e das estatísticas) e continua consultável por
`?deleted=true` e pelo detalhe. Resposta `204`; repetir a exclusão dá `404`.

Listagem: `?deleted=true` mostra só os excluídos. Os e-mails deste registro:
`GET /api/v1/dispatches/?source_type=advertiser_lead&source_id={id}`.
