# Webhook da Brevo (eventos de entrega)

`POST /api/v1/public/webhooks/brevo/` · sem login · sem throttle

Recebe os eventos dos e-mails transacionais e grava o último em
`Dispatch.delivery_event` (admin → Disparos). Protegido por
`BREVO_WEBHOOK_SECRET`: mande o valor em `?token=<segredo>` ou em
`Authorization: Bearer <segredo>`. Sem a variável configurada responde `404`;
token errado, `403`.

Corpo: um evento ou uma lista de eventos no formato da Brevo. Campos lidos:
`event`, `email`, `message-id`, `ts_event` (ou `ts`) e `reason`. O disparo é
achado pelo `message-id` devolvido no envio; eventos de cópias (`cc`) são
ignorados.

Resposta `200`: `data.updated` = quantos disparos receberam o evento.

Configuração na Brevo: Transactional → Settings → Webhook, URL
`https://<api>/api/v1/public/webhooks/brevo/?token=<segredo>`, eventos
*delivered*, *soft bounce*, *hard bounce*, *blocked*, *invalid email*, *spam*,
*deferred*, *error* e, se quiser, *opened*.
