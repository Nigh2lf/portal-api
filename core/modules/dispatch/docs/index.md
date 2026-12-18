# Dispatch (disparos do sistema: e-mail e CRM)

`view_name`: `dispatch` · papéis: `ADMIN` · base: `/api/v1/dispatches/`

Uma linha por envio feito pelo sistema: cada e-mail (leads, boas-vindas, troca e
redefinição de senha, relatório mensal, relatórios da importação) e cada chamada ao
CRM Vista. Somente leitura, mais a action de reenvio. `PUT`/`PATCH`/`DELETE` → `405`;
`POST` na lista → `405`.

Toda resposta usa o envelope `{success, status, message, data, error}`.

| Método | URL | Permissão |
|---|---|---|
| GET | `/api/v1/dispatches/` | `READ` |
| GET | `/api/v1/dispatches/{id}/` | `READ` |
| POST | `/api/v1/dispatches/{id}/resend/` | `CREATE` |

Valores:

- `channel`: `EMAIL` | `CRM`.
- `status`: `PENDING` (gravado junto com o lead; pendente antigo é envio que se
  perdeu) | `SENT` (aceito pelo provedor/CRM) | `FAILED`.
- `kind`: `inquiry`, `vista_lead`, `contact`, `property_request`,
  `property_request_partner`, `advertiser_lead`, `welcome`, `new_advertiser`,
  `password_changed`, `forgot_password`, `verify_email`, `monthly_report`,
  `import_report`, `import_started`, `import_batch`.
- `source_type` + `source_id`: registro de origem, sem FK (`property_inquiry`,
  `contact_message`, `property_request`, `advertiser_lead`, `advertiser`, `user`,
  `xml_import_run`, `xml_import_batch`); vazio/`null` em e-mails sem origem.
- `delivery_event`: último evento recebido do webhook da Brevo (`delivered`,
  `opened`, `soft_bounce`, `hard_bounce`, `blocked`, `spam`...); vazio sem webhook.

## GET /api/v1/dispatches/

Query params: `search` (`recipient`, `recipient_name`, `subject`,
`provider_message_id`), `channel`, `kind`, `status`, `portal` (UUID), `advertiser`
(UUID), `source_type`, `source_id` (UUID), `delivery_event`, `created_at__gte`,
`created_at__lte` (datetime ISO), `ordering` (`created_at`, `sent_at`, `status`,
`kind`, `recipient`), `page`, `page_size`.

Os disparos de um lead: `?source_type=property_inquiry&source_id=<id>`.

`data.results[]`: `id`, `channel`, `kind`, `status`, `recipient` (e-mail ou URL do
CRM), `recipient_name`, `subject`, `portal` (UUID ou `null`), `portal_name`,
`advertiser` (UUID ou `null`), `advertiser_name`, `source_type`, `source_id`,
`attempts`, `sent_at`, `delivery_event`, `delivery_event_at`, `can_resend`,
`created_at`.

## GET /api/v1/dispatches/{id}/

`data`: campos da listagem + `cc` (lista), `reply_to`, `request_payload` (corpo
enviado ao CRM, sem a chave), `response` (resposta do provedor ou erro),
`provider_message_id`, `delivery_detail`, `updated_by_email` (quem reenviou, ou
`null`), `updated_at`.

## POST /api/v1/dispatches/{id}/resend/

Sem corpo. Refaz o envio daquela linha, montando o conteúdo de novo a partir do
registro de origem; a mesma linha é atualizada (`attempts` + 1). Só para
`can_resend = true`: `inquiry`, `vista_lead`, `contact`, `property_request`,
`property_request_partner`, `advertiser_lead`, `welcome`, `new_advertiser`.

- `200`: `data` = disparo atualizado; `status` pode ser `FAILED` se o provedor
  recusou de novo (`message` explica).
- `400` (`error.detail`): tipo sem reenvio, registro de origem excluído em
  definitivo ou destinatário que não faz mais parte do envio.
