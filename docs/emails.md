# E-mails transacionais

O envio é feito por uma **classe de serviço** em `core/services/email/`:

- `EmailService` (abstrato) — contrato `send(EmailMessage) -> bool`. Nunca levanta.
- `BrevoEmailService` — provedor atual, API `POST https://api.brevo.com/v3/smtp/email`
  (header `api-key`).
- `NullEmailService` — usado quando `BREVO_API_KEY` está vazia: só loga.
- `get_email_service()` — fábrica que lê `EMAIL_PROVIDER` / `BREVO_API_KEY`.

Ninguém fora desse pacote fala com a API da Brevo. Os templates e as funções
por tipo de e-mail ficam em `core/services/services_emails.py`:

```python
from core.services import send_email_welcome
from core.services.services_emails import send_template_email

send_email_welcome(user.email, user.name)
send_template_email(
    to_email="anunciante@x.com",
    to_name="Imobiliária X",
    subject="Nova mensagem sobre o imóvel 123",
    template="lead_property.html",
    context={"name": "...", "message": "..."},
    reply_to="visitante@y.com",
    tags=["lead"],
)
```

## E-mails dos portais

`core/services/portal_emails.py` tem uma função por fluxo do legado. Todas usam a
marca do portal (nome, logo, cor — `#204860`, a mesma do site, se não houver cor
cadastrada — e e-mail de atendimento) e o nome do portal como
remetente, com endereço no domínio principal do portal: `no-reply@<Portal.domain>`, com o
domínio limpo (sem protocolo, `www.`, porta ou caminho). Se a Brevo recusar o remetente porque o
domínio ainda não foi autenticado (SPF/DKIM), o e-mail é reenviado na hora com
`EMAIL_SENDER_ADDRESS` e o log registra o aviso; autenticar o domínio na Brevo acaba com o
reenvio. Os services chamam por
`core.services.dispatch_log.dispatch_after_commit`: o visitante não espera o provedor.

| Função | Destino | Legado |
|---|---|---|
| `send_contact_message_email` | portal, `Reply-To` visitante | `Contato.php` |
| `send_property_request_emails` | portal; na versão parceiro, cada anunciante que recebe encomendas | `ImovelEncomenda*.php` |
| `send_advertiser_lead_email` | portal | `landing2/index.php` |
| `send_property_inquiry_email` | anunciante, cópia ao portal | `Contactar.php` |
| `send_advertiser_welcome_emails` | anunciante + aviso ao portal | `Cadastro.php` |
| `send_password_changed_email` | anunciante | (novo) |
| `send_monthly_report_email` | anunciante | `EstatisticaDispararRelatorio.php` |
| `send_import_report_email` | anunciante, cópia para `XML_IMPORT_REPORT_EMAIL` | `Relatorio-Carga-Diaria.html` |
| `send_import_batch_started_email` / `send_import_batch_summary_email` | e-mail das Configurações gerais (admin) | (novo) |

Templates: `notification.html` (genérico: linhas de dados, mensagem, botão),
`property_inquiry.html` (interesse em imóvel: cartão do imóvel, contato e botões de
resposta; o de WhatsApp só aparece com telefone brasileiro válido),
`advertiser_welcome.html`, `monthly_report.html`, `import_report.html`,
`import_batch_summary.html` (fim do lote da importação, um bloco por anunciante).

## Auditoria dos envios (`Dispatch`)

Todo e-mail vira uma linha em `Dispatch`, visível no admin em **Disparos** e no
detalhe de cada lead (`core/services/dispatch_log.py`):

- `send_template_email` registra sozinho (destinatário, assunto, resultado e o
  `messageId` da Brevo). Os e-mails dos portais passam `track=False` porque
  `portal_emails._send` registra com mais contexto: portal, anunciante e o
  registro de origem.
- `dispatch_after_commit(fn, id)` roda a função duas vezes: na hora, só para gravar
  as linhas `PENDING` na transação do lead; depois do commit, para enviar e fechar
  cada linha (`SENT`/`FAILED`). Pendente antigo = envio perdido (processo caiu).
- O admin reenvia uma linha (`POST /dispatches/{id}/resend/`): a função do fluxo
  roda com `DispatchRun(only=<linha>)` e só aquele destinatário recebe de novo.
- O serviço de e-mail devolve `SendResult` (`ok`, `message_id`, `error`), que vale
  como booleano.
- Entrega, bounce e spam chegam pelo webhook da Brevo
  (`public/modules/webhook/docs/index.md`, `BREVO_WEBHOOK_SECRET`).

Função nova de e-mail de portal: receba `run: DispatchRun | None = None`, passe
`kind`, `run` e `source` ao `_send` e, se o admin deve poder reenviar, registre o
`kind` em `core/modules/dispatch/service/dispatch_service.py`.

## Configuração

| Variável | Descrição |
|---|---|
| `EMAIL_PROVIDER` | `brevo` (único hoje) |
| `BREVO_API_KEY` | Chave da API transacional da Brevo (obrigatória em produção: check `core.W003`) |
| `BREVO_API_URL` | Default `https://api.brevo.com/v3/smtp/email` |
| `EMAIL_API_TIMEOUT` | Timeout em segundos (default 10) |
| `BREVO_WEBHOOK_SECRET` | Segredo do webhook de entrega; vazio = desligado |
| `EMAIL_SENDER_NAME` / `EMAIL_SENDER_ADDRESS` | Remetente (precisa estar validado na Brevo) |
| `EMAIL_BRAND_NAME`, `EMAIL_PRIMARY_COLOR`, `EMAIL_SUPPORT_ADDRESS`, `EMAIL_LOGO_URL` | Branding dos templates |

## Templates

Ficam em `core/template_emails/` e herdam `_base.html` (logo, cor primária,
dark mode, Outlook). A logo vem de um `PublicAsset` ativo com `name="email_logo"`
ou, na falta dele, de `EMAIL_LOGO_URL`.

## Testes

`core/tests/test_emails.py` cobre a fábrica, o payload da Brevo e a falha
silenciosa. Em testes, deixe `BREVO_API_KEY` vazia para cair no
`NullEmailService`.
