# Public Lead (fale conosco, encomenda de imóvel, quero anunciar)

App `public` · **sem login** (`AllowAny`, throttle `public` por IP) · base:
`/api/v1/public/portals/{portal_slug}/` (rotas em `public/urls.py`, basenames
`public-contact-message`, `public-property-request`, `public-advertiser-lead`)

Formulários do `portal-web`. Toda resposta usa o envelope
`{success, status, message, data, error}`. Só há `POST`.

| Método | URL | Grava | Descrição |
|---|---|---|---|
| POST | `.../portals/{portal_slug}/contact-messages/` | `ContactMessage` | Fale conosco |
| POST | `.../portals/{portal_slug}/property-requests/` | `PropertyRequest` | Encomende seu imóvel |
| POST | `.../portals/{portal_slug}/advertiser-leads/` | `AdvertiserLead` | Quero anunciar (lead comercial) |

## Regras comuns

- `portal_slug` inexistente ou inativo → `404`.
- Corpo inválido → `400` com `error.<campo>: [mensagens]`.
- **Antispam**: depois da validação, o `email` informado e o IP do cliente
  (`X-Forwarded-For` primeiro, senão `REMOTE_ADDR`) são conferidos em
  `BlockedSender` ativo; se algum casar → `403` `"Remetente bloqueado."` e
  nada é gravado. Chamadas do servidor do site trazem o IP do visitante em
  `X-Visitor-Ip`, aceito só com `X-Site-Proxy-Secret` = `SITE_PROXY_SECRET`
  (`core/middleware/visitor_ip.py`).
- Os três gravam a origem do visitante: `ip_address`, `referer` e `is_mobile`
  (do `Referer` e do `User-Agent`; nas chamadas do servidor do site vêm em
  `X-Visitor-Referer` e `X-Visitor-User-Agent`, aceitos com o mesmo segredo do IP),
  mais o resultado do reCAPTCHA (`recaptcha_status`, `recaptcha_score`).
- Envio barrado (remetente bloqueado ou reCAPTCHA) é gravado em
  `RejectedSubmission` (admin → Tentativas barradas).
- Cada e-mail disparado fica em `Dispatch` (admin → Disparos), pendente desde a
  gravação do lead até a resposta do provedor.
- **reCAPTCHA v3** (`public/services/recaptcha.py`): com `RECAPTCHA_SECRET_KEY`
  configurada, `recaptcha_token` é obrigatório e precisa de score ≥
  `RECAPTCHA_MIN_SCORE` (0,5) e da ação do formulário (`contato`, `encomenda`,
  `anunciar`); senão `400` em `error.recaptcha_token`. Sem a variável, não
  valida. Se o Google não responder, o envio passa e o lead fica com
  `recaptcha_status = UNVERIFIED`.
- **E-mails** (`core/services/portal_emails.py`, em thread depois do commit):
  - contato: ao e-mail do portal, `Reply-To` = visitante, assunto
    `[Contato Site] - <assunto>`;
  - encomenda: só ao portal, `Reply-To` = visitante. Os anunciantes parceiros
    não recebem na hora: o admin escolhe quem recebe e repassa
    (`POST /api/v1/property-requests/{id}/send-to-partners/`);
  - quero anunciar: ao portal, `Reply-To` = interessado.
- Sucesso: `201` com `data = {id}` (UUID do registro criado).

## POST .../contact-messages/

Body: `name` (obrig., ≤100), `email` (obrig., ≤120), `phone` (≤30, opcional),
`subject` (≤100, opcional), `message` (obrig., ≤4000), `recaptcha_token`
(obrigatório só com `RECAPTCHA_SECRET_KEY`).

## POST .../property-requests/

Body:

| Campo | Tipo | Obrig. | Observação |
|---|---|---|---|
| `name` | string ≤150 | sim | |
| `email` | e-mail ≤120 | sim | |
| `phone` | string ≤30 | não | |
| `purpose` | `SALE` \| `RENT` \| `SEASONAL` | sim | |
| `property_type` | UUID \| null | não | precisa existir e estar ativo → senão `400 error.property_type` |
| `city` | UUID \| null | não | idem → `400 error.city` |
| `neighborhood` | UUID \| null | não | idem → `400 error.neighborhood` |
| `min_price` | decimal ≥ 0 \| null | não | |
| `max_price` | decimal ≥ 0 \| null | não | deve ser ≥ `min_price` → senão `400 error.max_price` |
| `is_in_condominium` | bool \| null | não | |
| `funding` | `FINANCING` \| `CASH` \| `FGTS` \| `EXCHANGE` \| `""` | não | padrão `""` |
| `message` | string ≤4000 | não | |
| `recaptcha_token` | string | com `RECAPTCHA_SECRET_KEY` | ação `encomenda` |

`advertiser` fica sempre `null` (encomenda ao portal, não a um anunciante).
`is_partner_broadcast` não é mais aceito: se vier, é ignorado (até 2026-12-22 o
formulário "parceiro" mandava a encomenda a todos os parceiros na hora).

## POST .../advertiser-leads/

Body: `name` (obrig., ≤100), `email` (obrig., ≤120), `phone` (≤30, opcional),
`company` (≤120, opcional), `message` (≤4000, opcional), `recaptcha_token`
(obrigatório só com `RECAPTCHA_SECRET_KEY`; ação `anunciar`).
