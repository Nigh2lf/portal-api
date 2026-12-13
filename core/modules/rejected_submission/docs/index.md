# RejectedSubmission (envios de formulário barrados)

`view_name`: `rejected_submission` · papéis: `ADMIN` · base: `/api/v1/rejected-submissions/`

Tentativas dos formulários públicos que não viraram lead: remetente bloqueado
(`BlockedSender`) ou reCAPTCHA sem token/reprovado. Somente leitura
(`POST`/`PUT`/`PATCH`/`DELETE` → `405`); `purge_logs` apaga as com mais de
`REJECTED_SUBMISSIONS_RETENTION_DAYS` (180) dias.

Toda resposta usa o envelope `{success, status, message, data, error}`.

| Método | URL | Permissão |
|---|---|---|
| GET | `/api/v1/rejected-submissions/` | `READ` |
| GET | `/api/v1/rejected-submissions/{id}/` | `READ` |

`form`: `inquiry` | `contact` | `property_request` | `advertiser_lead`.
`reason`: `BLOCKED_SENDER` | `RECAPTCHA_MISSING` | `RECAPTCHA_FAILED`.

## GET /api/v1/rejected-submissions/

Query params: `search` (`name`, `email`, `phone`, `message`, `ip_address`),
`portal` (UUID), `form`, `reason`, `ip_address`, `created_at__gte`,
`created_at__lte`, `ordering` (`created_at`, `email`, `reason`, `form`), `page`,
`page_size`.

`data.results[]`: `id`, `form`, `reason`, `name`, `email`, `phone`, `portal`
(UUID ou `null`), `portal_name`, `ip_address`, `recaptcha_score` (ou `null`),
`created_at`.

## GET /api/v1/rejected-submissions/{id}/

`data`: campos da listagem + `message`, `property_reference_code`, `referer`,
`is_mobile`, `recaptcha_action`, `detail`.
