# PropertyRequest (encomenda de imóvel)

`view_name`: `property_request` · papéis: `ADMIN` · base: `/api/v1/property-requests/`

Leitura, exclusão e repasse aos parceiros. A encomenda nasce no site; criar ou
editar por aqui dá `405` (`POST` na listagem, `PUT`, `PATCH`).
`purpose`: `SALE` | `RENT` | `SEASONAL`. `funding`: `FINANCING` | `CASH` |
`FGTS` | `EXCHANGE` | `""`.

Toda resposta usa o envelope `{success, status, message, data, error}`.

| Método | URL | Permissão |
|---|---|---|
| GET | `/api/v1/property-requests/` | `READ` |
| GET | `/api/v1/property-requests/{id}/` | `READ` |
| DELETE | `/api/v1/property-requests/{id}/` | `DELETE` |
| GET | `/api/v1/property-requests/{id}/partners/` | `READ` |
| POST | `/api/v1/property-requests/{id}/send-to-partners/` | `CREATE` |

## GET /api/v1/property-requests/

Query params: `search` (`name`, `email`, `phone`, `message`), `portal`,
`advertiser`, `property_type`, `city`, `neighborhood` (UUIDs), `purpose`,
`is_partner_broadcast`, `created_at__gte`, `created_at__lte` (datetime ISO),
`ordering` (`name`, `email`, `purpose`, `created_at`), `page`, `page_size`.

`data.results[]`: `id`, `name`, `email`, `phone`, `purpose`, `portal` (UUID),
`portal_name`, `advertiser` (UUID ou `null`), `advertiser_name` (ou `null`),
`property_type` (UUID ou `null`), `property_type_name`, `city` (UUID ou
`null`), `city_name`, `neighborhood` (UUID ou `null`), `neighborhood_name`,
`min_price`, `max_price`, `is_partner_broadcast` (`true` = já repassada a algum
parceiro pelo admin), `created_at`.

## GET /api/v1/property-requests/{id}/

`data`: campos da listagem + `funding`, `message`, `is_in_condominium`
(`true`/`false`/`null`), `ip_address`, `referer`, `is_mobile`, `recaptcha_status` (`APPROVED` | `UNVERIFIED` = Google não respondeu | `DISABLED` | vazio nos antigos), `recaptcha_score` (ou `null`), `deleted_at`, `deleted_by_email` (ou `null`), `legacy_id`, `updated_at`.

## Repasse aos parceiros

O formulário do site manda a encomenda só ao portal (legado: `ImovelEncomenda.php`).
Quem atende escolhe no admin os anunciantes que recebem (legado: `ImovelEncomenda2.php`).
Cada e-mail é um `Dispatch` de tipo `property_request_partner` com `source` = a
encomenda e `advertiser` = o parceiro (`core/services/property_requests.py`). Essas
linhas são o registro de quem recebeu: o painel do anunciante
(`/api/v1/advertiser/property-requests/`) e as estatísticas contam só as encomendas com
envio `SENT` para ele.

Apto a receber: anunciante não excluído, publicado, com `receives_property_requests` e
e-mail real (fora `@sem-email.local`), de qualquer portal.

### GET /api/v1/property-requests/{id}/partners/

`data.groups[]`, um por portal, na ordem: portal da encomenda, portais combinados a
ele, demais por cidade:

- `portal` (UUID), `portal_name`, `city_name` (cidade principal do portal; sem ela,
  "Região Serrana do RJ"), `is_request_portal` (portal da encomenda ou combinado);
- `advertisers[]`: `id`, `name`, `email`, `type_label`, `last_status` (`PENDING` |
  `SENT` | `FAILED` | `null` = nunca recebeu esta encomenda), `last_dispatch_at`
  (envio aceito, ou criação da linha se não foi aceito; `null` sem envio).

`data.sent_count`: anunciantes aptos que já receberam (`SENT`).

### POST /api/v1/property-requests/{id}/send-to-partners/

Body: `{"advertisers": ["<uuid>", ...]}` (1 a 1000). Quem não está apto fica de fora.
Reenviar a quem já recebeu é permitido (gera outra linha em Disparos). Os e-mails saem
em segundo plano depois do commit (`Reply-To` = visitante; assunto
`[Encomenda de imóveis] - <portal>`) e a encomenda passa a `is_partner_broadcast = true`.

`data`: `queued` (e-mails na fila), `skipped` (escolhidos que não estão aptos).
Encomenda excluída: `404`. Lista vazia: `400`.

## DELETE /api/v1/property-requests/{id}/

Exclusão lógica: grava `deleted_at` e `deleted_by`; o registro sai das listagens
(do admin, do painel do anunciante e das estatísticas) e continua consultável por
`?deleted=true` e pelo detalhe. Resposta `204`; repetir a exclusão dá `404`.

Listagem: `?deleted=true` mostra só os excluídos. Os e-mails deste registro:
`GET /api/v1/dispatches/?source_type=property_request&source_id={id}`.
