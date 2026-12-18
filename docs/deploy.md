# Deploy

Checklist de produção. Pegue cada item, marque, suba.

## Variáveis obrigatórias

```bash
SECRET_KEY=<aleatório, 50+ chars, NUNCA reusar de dev>
DEBUG=False
ALLOWED_HOSTS=api.meuapp.com,meuapp.com
PROJECT_NAME=MeuApp
```

## Banco de dados (MySQL)

```bash
DB_ENGINE=django.db.backends.mysql
DB_NAME=meuapp
DB_USER=meuapp
DB_PASSWORD=<secret>
DB_HOST=db.internal
DB_PORT=3306
```

Rode `python manage.py migrate --noinput` no deploy.

## Storage S3

```bash
AWS_STORAGE_BUCKET_NAME=meuapp-media
AWS_S3_REGION_NAME=sa-east-1
AWS_ACCESS_KEY_ID=<secret>
AWS_SECRET_ACCESS_KEY=<secret>
AWS_QUERYSTRING_AUTH=True   # URLs assinadas para arquivos privados
```

Nenhuma ACL é enviada no upload: o bucket usa "Bucket owner enforced" (ACLs desabilitadas). O acesso público do `PublicAsset` (prefixo `public/`) é controlado por bucket policy (ver [public-assets.md](public-assets.md)).

## CORS / CSRF

```bash
CORS_ALLOW_ALL_ORIGINS=False
CORS_ALLOWED_ORIGINS=https://app.meuapp.com,https://admin.meuapp.com
CORS_ALLOW_CREDENTIALS=True
CSRF_TRUSTED_ORIGINS=https://app.meuapp.com,https://admin.meuapp.com
```

## CSP

Padrão é `'self'`. Se usa CDN, fontes externas, Google Analytics, etc., libere explicitamente:

```bash
CSP_SCRIPT_SRC=self,https://cdn.meuapp.com
CSP_STYLE_SRC=self,https://fonts.googleapis.com
CSP_IMG_SRC=self,data:,https://meuapp-media.s3.sa-east-1.amazonaws.com
CSP_FONT_SRC=self,https://fonts.gstatic.com
CSP_CONNECT_SRC=self,https://api.meuapp.com
CSP_FRAME_ANCESTORS=none
```

## JWT

```bash
JWT_ACCESS_MINUTES=60
JWT_REFRESH_MINUTES=1440
```

Aumente apenas se tiver bom motivo. Lembre que blacklist roda em DB.

## Throttle (ajuste pelo seu tráfego real)

```bash
THROTTLE_ANON=200/min
THROTTLE_USER=10000/hour
THROTTLE_LOGIN=20/min
THROTTLE_FORGOT=5/hour
THROTTLE_CEP=120/hour
```

## E-mail (Brevo) e CEP (ViaCEP)

```bash
BREVO_API_KEY=<chave da Brevo>
# Opcionais (defaults bons):
EMAIL_SENDER_ADDRESS=<remetente validado na Brevo>
CEP_CACHE_DAYS=365
```

## Branding de e-mail

```bash
EMAIL_SENDER_NAME=MeuApp
EMAIL_SENDER_ADDRESS=no-reply@meuapp.com
EMAIL_SUPPORT_ADDRESS=suporte@meuapp.com
EMAIL_BRAND_NAME=MeuApp
EMAIL_PRIMARY_COLOR=#4f46e5
# Logo: prefira cadastrar PublicAsset(name="email_logo") via /admin/
EMAIL_LOGO_URL=https://meuapp-media.s3.sa-east-1.amazonaws.com/public/logo.png
```

## Reset de senha

```bash
URL_FORGOT_PASSWORD=https://app.meuapp.com/reset-senha
```

## Verificação de e-mail (se for usar)

```bash
EMAIL_VERIFICATION_REQUIRED=True
EMAIL_VERIFICATION_CODE_TTL_MIN=30
```

## MFA no Django Admin (recomendado em prod)

```bash
ADMIN_MFA_ENABLED=True
```

Antes de subir com o flag em `True`, garanta que pelo menos um superuser já
tem TOTPDevice **Confirmed** cadastrado (ver [auth-permissions.md](auth-permissions.md#mfa-no-django-admin)). Caso contrário, ninguém entra em `/admin/`.

## Tarefas agendadas

O serviço web não agenda nada (o APScheduler interno foi removido em 2026-10-09
para o processo ficar menor). O agendamento é o cron do próprio EC2, versionado em
[scripts/cron/portal-api.cron](../scripts/cron/portal-api.cron): o `scripts/deploy.sh`
instala esse arquivo como `/etc/cron.d/portal-api` a cada deploy (dono root, modo 0644,
o cron relê sozinho). Altere sempre o arquivo do repo, nunca o do servidor.

Jobs ativos (horário do relógio do servidor, ver `timedatectl`):

| Hora | Nome | O que chama |
|---|---|---|
| 03:00 (00:00 de Brasília; o servidor está em UTC) | importação XML da API | `python manage.py import_xml --window --origin cron` (roda até `XML_IMPORT_WINDOW_END`, sem corte de 20 minutos; saída em `journalctl -t portal-cron`) |
| 07:30 (04:30 de Brasília) | limpeza de logs | `python manage.py purge_logs` |
| dia 1, 08:00 (05:00 de Brasília) | totais mensais | `python manage.py condense_statistics` (para apagar visualizações antigas, `--purge-views 13`) |
| dia 2, 12:00 (comentado) | relatório mensal | `python manage.py send_monthly_reports` (cerca de 600 e-mails; confira o limite diário do plano da Brevo antes de ligar) |
| 01:00 | `salvar-todos-xml` | `https://petropolisimoveis.com/xml/salvartodosxml.php?ModoTeste=1` |
| 02:00 | `salvar-todos-xml-local` | `https://petropolisimoveis.com/xml/salvartodosxmllocal.php?ModoTeste=1` |
| 03:00 | `importar-xml` | `https://petropolisimoveis.com/xml/importarxml.php?t=123` |

Cada job roda [scripts/cron/call-url.sh](../scripts/cron/call-url.sh), que faz um GET
com `curl --max-time 1200`: a chamada é cortada em 20 minutos (o script PHP remoto pode
continuar rodando do lado de lá). Início e resultado (`OK HTTP 200 in 312s`, `TIMEOUT
after 1200s`, `FAILED HTTP 500`) vão para o journal:

```bash
journalctl -t portal-cron --since today        # resultado dos jobs
journalctl -u cron --since today               # o cron disparou?
bash scripts/cron/call-url.sh teste 'https://…' 60   # rodar um job à mão (como ubuntu)
```

Outros comandos rodam à mão (sempre como `ubuntu`, nunca root); a lista completa
está em [management-commands.md](management-commands.md).

## Comandos no deploy

```bash
python manage.py migrate --noinput
python manage.py collectstatic --noinput
python manage.py seedpermissions   # opcional, idempotente
```

## Formulários públicos

```bash
# Mesmo valor de API_PROXY_SECRET no portal-web: a API passa a ver o IP do visitante
# nas chamadas do site. Sem ele, o throttle de login (15/min) e de "esqueci minha
# senha" (5/hora) vale para o site inteiro, porque toda chamada sai do servidor do Next.
SITE_PROXY_SECRET=<valor aleatório longo>
# Segredo do reCAPTCHA v3. Preencha só quando o site estiver nos domínios cadastrados
# na chave do Google, senão todo envio de formulário é recusado.
RECAPTCHA_SECRET_KEY=
# Cópia dos relatórios da importação enviados aos anunciantes
# (início e fim de cada lote: admin → Configurações gerais)
XML_IMPORT_REPORT_EMAIL=
# Relatório da carga XML aos anunciantes: ligar na virada (o legado ainda envia)
XML_IMPORT_ADVERTISER_REPORTS=false
```

A Railway não é mais usada (produção no EC2 desde 2026-11-05); o `railway.json` saiu
do repositório.

## Servidor

Use **gunicorn** + **nginx** (ou ALB direto).

```bash
gunicorn config.wsgi:application \
  --workers 4 \
  --threads 2 \
  --timeout 60 \
  --bind 0.0.0.0:8000
```

## Pré-deploy: rodar os checks de segurança

```bash
DEBUG=False \
SECRET_KEY=<real> \
ALLOWED_HOSTS=api.meuapp.com \
BREVO_API_KEY=<real> \
python manage.py check --deploy --fail-level WARNING
```

Se passar, os checks do projeto (`core.E004`–`core.W004`) estão satisfeitos.
Detalhes em [auth-permissions.md](auth-permissions.md#checks-de-hardening-de-produção).

## Checagem rápida pós-deploy

```bash
curl -i https://api.meuapp.com/api/v1/health/
# 200 + envelope { "success": true, ... }
```

Acesse `/admin/`, logue, tente abrir `/api/v1/docs/swagger/` — deve abrir.

## Coisas que **NÃO** podem ir para prod

- `DEBUG=True`
- `CORS_ALLOW_ALL_ORIGINS=True`
- `SECRET_KEY` igual ao do dev
- `ALLOWED_HOSTS=*`
- `BREVO_API_KEY` vazio (e-mails não serão enviados)

## Logs

Tudo via `logging` padrão Django. Configure handler para CloudWatch / Datadog / etc. via `LOGGING` em [config/settings.py](../config/settings.py) se precisar.

Falhas em integrações (Brevo, ViaCEP) **logam mas não levantam**, então monitore o nível `WARNING`/`ERROR` do logger `core.services.*`.
