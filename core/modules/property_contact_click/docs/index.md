# PropertyContactClick (cliques em "ver telefone" e WhatsApp)

`view_name`: `property_contact_click` · papéis: `ADMIN` · base: `/api/v1/property-contact-clicks/`

Somente listagem (`POST`/`PUT`/`PATCH`/`DELETE` → `405`). Os cliques são gravados
pelo site e contam como lead na estatística do anunciante.

Toda resposta usa o envelope `{success, status, message, data, error}`.

| Método | URL | Permissão |
|---|---|---|
| GET | `/api/v1/property-contact-clicks/` | `READ` |

## GET /api/v1/property-contact-clicks/

Query params: `search` (`property_reference_code`, `ip_address`), `advertiser`
(UUID), `portal` (UUID), `property` (UUID), `channel` (`PHONE` | `WHATSAPP`),
`is_mobile`, `created_at__gte`, `created_at__lte`, `ordering` (`created_at`,
`channel`), `page`, `page_size`.

`data.results[]`: `id`, `channel`, `property` (UUID ou `null`),
`property_reference_code`, `advertiser` (UUID), `advertiser_name`, `portal`
(UUID), `portal_name`, `ip_address`, `is_mobile`, `created_at`.
