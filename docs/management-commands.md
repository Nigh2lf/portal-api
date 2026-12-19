# Management Commands

Comandos `manage.py` específicos do boilerplate.

## `seed_demo`

Cria usuários mínimos para um dev novo logar e testar a API em segundos. **Idempotente** — pode rodar quantas vezes quiser.

```bash
python manage.py seed_demo          # exige DEBUG=True
python manage.py seed_demo --force  # ignora a checagem (use por sua conta e risco)
```

Usuários criados:

| E-mail | Senha (humano) | Logar onde | Role | Observação |
|---|---|---|---|---|
| `admin@admin.com` | `admin` | `/admin/` (Django) | ADMIN | Superuser, senha em texto puro. |
| `admin@<projeto>.com`¹ | `admin` | API (`/api/v1/auth/login/`) | ADMIN | Front envia **MD5↑**. |
| `a@a.com` | `a` | API (`/api/v1/auth/login/`) | USER | Front envia **MD5↑**. |

¹ `<projeto>` é o slug de `PROJECT_NAME` em lowercase.

**Convenção de senha (Noclaf).** O front envia sempre `MD5(senha_humana).hex().upper()`; o backend trata esse hash como "senha bruta" e o Django aplica PBKDF2 por cima. Exemplos:

- `MD5("admin").upper()` → `21232F297A57A5A743894A0E4A801FC3`
- `MD5("a").upper()`     → `0CC175B9C0F1B6A831C399E269772661`

O superuser do Django Admin é exceção: o `/admin/` não passa pelo front Noclaf, então a senha fica em texto puro (`admin`).

> ⚠️ Não rode em produção. O comando aborta se `DEBUG=False` (a menos que use `--force`).

## `createuser`

Cria um usuário pela linha de comando. Útil para o **primeiro admin** e para seeders.

```bash
python manage.py createuser
# interativo, pergunta email, senha, role

python manage.py createuser \
  --email admin@meuapp.com \
  --password 'MinhaSenh@123' \
  --role ADMIN \
  --no-input
```

| Flag | Default | Descrição |
|---|---|---|
| `--email` | (pergunta) | E-mail (vira lowercase). |
| `--password` | (pergunta, oculto) | Senha. Validada pelas regras de [configuration.md#senha](configuration.md#senha) — exceto se passar `--no-validate`. |
| `--role` | `ADMIN` | `ADMIN` ou `USER`. |
| `--no-input` | — | Falha se faltar dado em vez de perguntar. |
| `--no-validate` | — | Pula validação de senha (use só para seed de dev). |

Quando `role=ADMIN`, o comando também marca `is_staff=True` para já dar acesso ao Django Admin.

## `createpermission`

Cria um `Menu` e suas 4 `Permission` (READ, CREATE, UPDATE, DELETE) de uma vez.

```bash
python manage.py createpermission --menu products --label "Produtos"
```

| Flag | Descrição |
|---|---|
| `--menu` | Nome técnico (ex: `products`). Casa com a action do ViewSet. |
| `--label` | Nome amigável exibido no admin. |

Idempotente: se já existir, atualiza o label.

## `seedpermissions`

Varre o `DefaultRouter` em [config/urls_v1.py](../config/urls_v1.py) e cria automaticamente um `Menu` + 5 `Permission` para cada `basename`. Use após registrar novos ViewSets:

```bash
python manage.py seedpermissions
# cria menus para users, profile, public-asset, etc. (idempotente)
```

Depois, associe `Permission`s a `Profile`s no Django Admin.

## `seed_advertiser_profile`

Cria `Menu` + 4 `Permission` (READ/CREATE/UPDATE/DELETE) para cada `view_name` do app
[advertiser](../advertiser/README.md) (`advertiser_me`, `advertiser_property`,
`advertiser_inquiry`, `advertiser_property_request`, `advertiser_stats`,
`advertiser_import`) e os vincula ao perfil `ANUNCIANTE`. Essas views têm router
próprio e não aparecem no `seedpermissions`.

```bash
python manage.py seed_advertiser_profile   # idempotente
```

## `seed_admin_profile`

Cria o perfil `ADMINISTRADOR` e vincula todas as `Permission` já cadastradas —
backfill de quem já existia antes do signal `core/signals_admin_profile.py`,
que a partir de agora vincula sozinho toda `Permission` nova. Rode uma vez em
cada ambiente (local e produção) depois do deploy desta mudança; depois disso
não precisa rodar de novo.

```bash
python manage.py seed_admin_profile   # idempotente
```

## Comandos nativos úteis

| Comando | Quando |
|---|---|
| `migrate` | Após pull / mudança em models. |
| `makemigrations core` | Após editar `core/models.py`. |
| `runserver` | Dev local. |
| `collectstatic --noinput` | Antes de deploy. |
| `shell` | REPL com Django carregado. |
| `dbshell` | Cliente do banco. |

## `import_legacy` — importar do portal PHP

Importa catálogos (UF, cidades, bairros, tipos, características, planos,
integradores), os **portais** e os **imóveis de um anunciante** do banco legado
para os models novos. Conecta direto no MySQL 5.7 do legado via MySQLdb (variáveis `DB_PORTAL_ANTIGO_*`; o Django 4.2 não aceita MySQL < 8 em `DATABASES`).
Idempotente: tudo é casado por `legacy_id`; rodar de novo atualiza em vez de
duplicar. Imóvel que a importação XML já criou para o anunciante (mesmo código, sem
`legacy_id`) fica como está e só recebe o `legacy_id`: o feed é mais recente que o legado.
Código repetido no legado para o mesmo anunciante: fica o primeiro.

```bash
python manage.py import_legacy --client-id 5
python manage.py import_legacy --client-id 5 --skip-photos   # sem baixar fotos
python manage.py import_legacy --client-id 5 --limit 10      # teste com 10 imóveis
python manage.py import_legacy --client-id 5 --password 'Senha@123'
python manage.py import_legacy --all --skip-properties      # todos os clientes, só o cadastro (sem imóveis)
```

O que faz para o anunciante:

- Cria o `Advertiser` (tipo, plano, contatos, CRECI, limites do plano, logo) e a
  `AdvertiserIntegration` (URL do XML, integrador).
- Cria o `User` de login com o e-mail do cliente, `role=USER`, senha informada em
  `--password` ou gerada (impressa no fim; gravada no padrão MD5-upper do front).
- Importa os imóveis com título e slug gerados, características (as do catálogo viram
  vínculo; nome sem par fica como texto no imóvel, D19), taxas (IPTU anual, demais mensais) e fotos baixadas
  das URLs do legado, com miniatura 480x320 e capa marcada.
- Preserva `updated_at` com a data de atualização do legado.
- No fim limpa o cache público inteiro e avisa o site; o resultado sai no resumo (`cache:`).
- Guarda a senha do legado em `Advertiser.legacy_password_md5`, aceita no primeiro
  login (`core/backends.py`). Rodar de novo (a carga final da virada) não devolve o md5
  a quem já entrou no portal novo.

## `import_legacy_content` — dicas e blog do legado

Dicas da tabela `dica` (banco do legado, `DB_PORTAL_ANTIGO_*`) e posts publicados do
WordPress `blogportal`, que tem servidor e usuário próprios (`DB_BLOG_ANTIGO_HOST`,
`_PORT`, `_USER`, `_PASSWORD`, `_NAME`; sem o host, o blog é pulado). Idempotente por
`legacy_id`. A imagem destacada do post é baixada de
`petropolisimoveis.com.br/blog/wp-content/uploads/` para o storage.

```bash
python manage.py import_legacy_content
python manage.py import_legacy_content --only tips
python manage.py import_legacy_content --only blog --blog-portal petropolis
```

## `fill_portal_settings` — dados públicos dos portais

Preenche telefone, endereço, SEO, redes sociais, GA4 e a chave pública do
reCAPTCHA com os valores dos `Global.php` do legado. Só mexe em campo vazio ou
genérico (igual ao nome do portal ou "Imóveis em <cidade>"). Sem `--apply` só
mostra o que mudaria.

```bash
python manage.py fill_portal_settings
python manage.py fill_portal_settings --apply
python manage.py fill_portal_settings --portal petropolis --apply
```

A chave do reCAPTCHA só funciona nos domínios cadastrados no Google (os do legado):
até a virada do DNS, deixe `RECAPTCHA_SECRET_KEY` vazia ou cadastre os domínios de
homologação na chave.

## `condense_statistics` — totais mensais

Grava por mês fechado e por anunciante visualizações, cliques em telefone e
WhatsApp e mensagens (`PropertyViewMonthly`), e por anúncio impressões e cliques
(`AdImpressionMonthly`). Idempotente. Com `--purge-views N`, depois apaga
`PropertyView` e `AdImpression` anteriores aos N últimos meses (N ≥ 3); o painel do
anunciante passa a ler esses meses do total mensal. No cron todo dia 1.

```bash
python manage.py condense_statistics                    # 2 últimos meses fechados
python manage.py condense_statistics --months 12
python manage.py condense_statistics --purge-views 13 --dry-run
```

## `send_monthly_reports` — relatório mensal aos anunciantes

E-mail com imóveis, visualizações, mensagens, telefonemas, WhatsApp, encomendas e
total de oportunidades do mês, para cada anunciante publicado com "notificar por
e-mail" (legado: `EstatisticaDispararRelatorio.php`). O mês enviado fica em
`ScheduledTaskRun` (`relatorio_mensal:AAAA-MM`) e não sai de novo sem `--force`.
Cerca de 600 anunciantes: confira o limite diário da Brevo e divida com
`--limit`/`--offset` se precisar (envio parcial não marca o mês).

```bash
python manage.py send_monthly_reports --dry-run
python manage.py send_monthly_reports --month 2026-11
python manage.py send_monthly_reports --advertiser 5 --advertiser 12 --force
python manage.py send_monthly_reports --limit 250 --offset 0
```

## prune_import_features

Devolve o catálogo de características ao que foi cadastrado de propósito (D19). Remove as
`Feature` sem `legacy_id` e sem `created_by`, isto é, as que a importação criava para cada nome
desconhecido do feed. Nos imóveis, o vínculo com uma removida vira texto livre
(`extra_features` / `extra_condominium_features`), ou vínculo com a característica mantida que
responde pelo mesmo nome (nome ou sinônimo). No fim refaz a lista de rejeitadas e limpa o
cache público.

```bash
python manage.py prune_import_features --dry-run   # só os totais
python manage.py prune_import_features              # grava; salva features-removidas-<data>.csv
python manage.py prune_import_features --backup /caminho/removidas.csv
```

Pode rodar de novo sem efeito: depois da primeira vez não sobra o que remover.
