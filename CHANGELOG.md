# Changelog

Todas as mudanças relevantes deste boilerplate são documentadas aqui.

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e
o versionamento segue [SemVer](https://semver.org/lang/pt-BR/) — `MAJOR.MINOR.PATCH`.

> A versão atual é exposta em código por `core.__version__` (ver
> [core/__init__.py](core/__init__.py)) e em [pyproject.toml](pyproject.toml).
> Mantenha as duas em sincronia ao bumpar a versão.

Para projetos derivados: registre no `README` ou em um `BOILERPLATE_VERSION`
de qual versão deste boilerplate vocês saíram.

## [Unreleased]

### Alterado
- **Django 5.2.20 (LTS).** Saiu do 4.2.5, que estava cerca de três anos atrás nas correções de
  segurança. Subiram junto, para ficar compatíveis: DRF 3.18.3, SimpleJWT 5.5.1, django-filter 26.1,
  django-cors-headers 4.9.0, django-storages 1.14.6, drf-spectacular 0.30.0, django-otp 1.8.1,
  mysqlclient 2.3.2, asgiref 3.12.1 e sqlparse 0.6.1. `DEFAULT_FILE_STORAGE` e `STATICFILES_STORAGE`
  (removidos no Django 5.1) viraram `STORAGES` no `settings.py`. No detalhe do imóvel do admin, o
  campo `views` trocou `default=None` por `allow_null=True`: o DRF novo recusa `default=None` em campo
  com nome de relação para-muitos; a resposta continua igual (`null` sem estatística). Sem migration
  nova. O driver exige `pkg-config` e `default-libmysqlclient-dev` no servidor para compilar.
- **Telefone gravado só com dígitos.** `PhoneField` (`core/classes/serializer_fields.py`) limpa a
  máscara e o 55 do país ("(24) 99999-9116" → "24999999116") em portal, anunciante (admin, painel e
  cadastro) e nos formulários de visitante. No admin, painel e cadastro exige DDD (10 ou 11 dígitos);
  nos leads só limpa. `core/services/phones.py` formata na exibição (e-mails), e admin e site formatam
  nas telas. A importação do legado também grava só dígitos. Para os registros antigos:
  `manage.py normalize_phones` (simula) e `manage.py normalize_phones --apply` (grava).
- **Encomenda de imóvel repassada pelo admin** (legado: `ImovelEncomenda.php` + `ImovelEncomenda2.php`).
  O formulário do site manda a encomenda só ao portal; `is_partner_broadcast` não é mais aceito no
  envio público. No admin, `GET /api/v1/property-requests/{id}/partners/` lista os anunciantes aptos
  (publicados, "recebe encomendas", e-mail real) agrupados pela cidade do portal, com o último envio
  de cada um, e `POST .../send-to-partners/` dispara aos escolhidos (`Dispatch`
  `property_request_partner`; reenvio permitido). `is_partner_broadcast` passa a significar "já
  repassada". O painel do anunciante e as estatísticas (do anunciante e do admin) contam só as
  encomendas que chegaram a ele. Usa a permissão `CREATE` de `property_request`, que já existe; sem
  migration.

### Adicionado
- **Estatísticas por anunciante no admin** (`/api/v1/advertiser-stats/`, `view_name` `advertiser_stats`;
  legado: `Estatistica.php`). Resumo do período por imobiliária (imóveis, visualizações, telefone,
  WhatsApp, mensagens, encomendas, total e %), pré-visualização do e-mail de relatório (`preview/`) e
  envio aos escolhidos em segundo plano (`send/`, um `Dispatch` por e-mail). O relatório ganhou
  `monthly_report_message` (mesmo conteúdo para envio e pré-visualização) e título "Relatório do
  período" fora de mês fechado. **Requer `manage.py seedpermissions`** para criar a permissão.
- **Portal sem cidade principal.** `Portal.main_city` passa a aceitar vazio (`null=True, blank=True`);
  nesse caso o site fala em "Região Serrana do RJ" (`core.models.NO_MAIN_CITY_REGION`), com "na"/"da"
  no lugar de "em"/"de", e o e-mail de boas-vindas usa a mesma região. **Requer migration nova do `core`.**
- **Catálogo de características curado (D19).** `Feature.import_aliases` (nomes do feed aceitos,
  editáveis no admin), `Property.extra_features` / `extra_condominium_features` (nomes do feed sem
  par no catálogo, mostrados só naquele anúncio) e `RejectedFeature` (resumo desses nomes, com a
  contagem de imóveis). Endpoints `/api/v1/rejected-features/` (lista), `.../{id}/link/` (aceita o
  nome como sinônimo de uma característica e troca o texto pelo vínculo nos imóveis) e
  `.../refresh/`; mesma permissão `feature`. Comando `prune_import_features` (`--dry-run`) remove
  do catálogo o que a importação criou. **Requer migration nova do `core`.**
- **Configurações gerais** (`GeneralSettings`, linha única) com tela no admin
  (`/api/v1/general-settings/`, `view_name` `general_settings`). Primeiro uso: liga/desliga e
  e-mail de destino dos avisos da importação XML.
- Importação XML: e-mail quando um lote **começa** (fila de anunciantes) e quando **termina**
  (totais + resumo de cada anunciante: novos, alterados, excluídos, ignorados, sem foto de capa,
  motivo da falha). Vale para o painel, o cron e o comando; vai para o e-mail das Configurações
  gerais. Requer migration nova do `core` e `seedpermissions`.

### Alterado
- Importação XML e `import_legacy` **não criam mais característica**: o nome do feed casa com o
  catálogo (nome ou sinônimo, mesmo escopo, só ativas) ou vira texto no imóvel. A API pública
  continua devolvendo `features` / `condominium_features`, agora catálogo + texto.
- O resumo do lote da importação deixou de ir para `XML_IMPORT_REPORT_EMAIL` (que segue só
  como cópia do relatório ao anunciante) e de sair só no cron/`--window`.
- Visualização de imóvel não reconta o mesmo IP: no detalhe (`PropertyView`), o mesmo IP só
  conta uma vez por imóvel a cada 30 min, então apertar F5 não enche mais o contador. A trava
  fica no cache (`cache.add`, atômico), em `public/modules/property/service/view_service.py`;
  com o Valkey compartilhado vale para a API inteira. Cache fora do ar conta a visualização
  (perder a trava por uns segundos é melhor que perder visualizações de verdade). IP vazio conta.
- Cache público no **ElastiCache Serverless (Valkey)** da AWS em produção: basta `REDIS_URL`
  (`rediss://`, TLS obrigatório, só responde dentro da VPC) para os dois aliases de `CACHES`
  saírem da memória do processo. O cache passa a ser um só para a API inteira — o mesmo dado
  não é montado por cada worker e uma invalidação alcança todos. O limite de requisições também
  passa a ser global (antes cada worker tinha a sua conta, e o limite real era o configurado
  vezes o número de workers): as classes de throttle agora são as de `core/classes/throttling.py`.
  Com o cache em outra máquina, nenhuma falha dele derruba a resposta: leitura e gravação do
  `public_cache` e a contagem do throttle liberam o caminho e seguem (dado montado do banco), e
  o aviso no log sai no máximo uma vez por minuto. A invalidação é a exceção útil: falhando, a
  automática só loga (salvar um imóvel não pode quebrar) e a manual, da tela do admin, avisa
  quem pediu. Script `ci-cd/valkey-cache.sh` (`--check`/`--apply`/`--off`) para o servidor.
- Robô não conta mais como visita no site: `PropertyView` (detalhe do imóvel), `SearchLog` (busca,
  que alimenta "mais procurados") e `PropertyContactClick` deixam de ser gravados quando o
  `User-Agent` do visitante é de robô — buscador, raspador de IA, prévia de link, biblioteca HTTP
  ou monitoramento (`public/services/bots.py`). O site **continua respondendo normalmente** a eles:
  barrar o Googlebot tiraria os imóveis das buscas; o que muda é só o que a API grava. `User-Agent`
  vazio conta como visita de propósito, para uma quebra no repasse de `X-Visitor-User-Agent`
  aparecer em vez de zerar calado. Nos User-Agents reais de 24 h de produção nenhum navegador foi
  marcado como robô.
- Relatório de acessos (`/property-view-stats/`): os imóveis mais vistos passam a ser agrupados só
  por `property_id` (incluir `property_reference_code` no `GROUP BY` obrigava o MySQL a ler as
  linhas); os imóveis apagados vêm somados numa linha só. Índice novo em `PropertyView`
  (`-created_at` + `property` + `advertiser` + `is_mobile`, migration `0013`): sem ele todas as
  consultas da tela varrem a tabela inteira, porque os índices existentes começam por anunciante
  ou por imóvel. Medido com 500 mil linhas: tela de 965 ms para 388 ms e lista do dia de 248 ms
  para 1 ms; o índice ocupa 64 MB a cada 500 mil linhas.

### Adicionado
- `manage.py check_cache`: testa os caches configurados (grava, lê, apaga, em uma chave e em
  lote) e mostra o tempo de ida e volta. Serve para saber, de dentro da VPC, se o Valkey
  responde antes de reiniciar a API.
- `GET /property-view-stats/` (`view_name` `property_view_stats`, módulo
  `core/modules/property_view_stats/`): visualizações dos imóveis por dia (horário de Brasília) com
  filtros de período (`start`/`end`, até 366 dias), anunciante e portal, totais e os 10 imóveis e
  anunciantes mais vistos. `GET /property-view-stats/views/?date=` lista cada visualização do dia,
  paginada. Tela "Acessos aos imóveis" (`/acessos`) no admin web: clicar num dia do gráfico abre os
  acessos daquele dia. A permissão nasce com `manage.py seedpermissions`.
- Admin de imóveis (`/properties/`): a listagem traz `views_count` (visualizações do detalhe no
  site, contadas numa consulta só para os ids da página) e o detalhe traz `views`
  (`total`, `last_30_days`, `last_viewed_at`). O admin web mostra a coluna "Visualizações" e o
  resumo acima do formulário do imóvel.
- Cron do EC2 versionado em `scripts/cron/portal-api.cron` e instalado pelo `scripts/deploy.sh`
  como `/etc/cron.d/portal-api`: às 01:00, 02:00 e 03:00 (relógio do servidor) chama
  `salvartodosxml.php`, `salvartodosxmllocal.php` e `importarxml.php` do petropolisimoveis.com
  por `scripts/cron/call-url.sh`, com limite de 20 minutos por chamada e log em
  `journalctl -t portal-cron`.
- Busca pública (`GET /public/portals/{slug}/properties/`): `property_type` aceita vários slugs
  separados por vírgula (resposta traz `applied.property_types`); `parking` aceita lista como
  `bedrooms` (1 a 3 igualdade, 4 = quatro ou mais, valores maiores viram 4); `area_min`/`area_max`
  filtram pela área total ou, quando o anúncio não a informa, pela construída.
- `GET /api/v1/{users,advertisers,properties}/summary/`: contadores de total e ativos para o
  painel inicial do admin (uma consulta agregada cada, permissão `READ` da própria tela).

### Mudou
- Desempenho das rotas que passavam de 800 ms no `LogRequest` de produção:
  `GET /api/v1/advertisers/` conta os imóveis por subconsulta em vez de `LEFT JOIN` +
  `GROUP BY` (380 ms → 1 ms no banco; a contagem da paginação deixa de fazer o join);
  os relacionados (`.../properties/{slug}/related/`) escolhem os 6 ids mais próximos em
  preço no banco e só eles carregam fotos e características (antes 200 imóveis e ~4.500
  fotos), agora entre todos os imóveis do mesmo tipo e cidade, não só os 200 mais recentes;
  `portal_ids`/`city_ids` usam as relações já pré-carregadas do portal em cache (duas
  consultas a menos por leitura pública fora do cache).
- Cards de imóvel (busca, relacionados, favoritos, destaques da home e listagem do admin)
  carregam só a foto de capa; a galeria inteira fica para o detalhe
  (`with_card_data(..., all_photos=True)`). Na busca de 30 imóveis eram 535 fotos lidas, agora 30.
  A home passa a usar `visible_properties`/`with_card_data` em vez de cópias das mesmas regras.
- `PropertyPhoto` (**exige migration**): sem índice em `legacy_id`, sem índice nem constraint em
  `created_by`/`updated_by` (as colunas ficam) e com índice novo
  `(property, is_cover, sort_order)`. Tira ~65 MB de índices que só existiam para serem
  mantidos na importação. `PropertyFee`, `PropertyView`, `PropertyContactClick` e `SearchLog`
  também perdem índice e constraint de autoria (`UnindexedAuditMixin`).
- Busca pública: contadores das abas, preço máximo e total saem de uma consulta agregada em
  vez de três. Totais por anunciante (diretório, hotsite e detalhe do imóvel) e
  `views_count` do painel deixam de usar `Count` com join + `distinct`.
- `public_cache.cached`: pedidos simultâneos da mesma chave no mesmo processo montam o valor
  uma vez só; os demais esperam e reaproveitam.

### Removido
- Campos de integração do anunciante que nenhum código lia, fora do serializer, do painel e do
  `import_legacy`: `xml_default_url` (apontava para os conversores PHP do legado,
  `xml/Padroes/*.php`, substituídos pelos leitores de `xml_import/formats/readers.py`),
  `api_token` (`TokenGaia`, sem uso nem no legado) e `vista_portal_key`/`vista_customer_code`
  (só alimentavam o `RetornoVista`, relatório de status ao Vista que não foi portado). Os campos
  saíram de `AdvertiserIntegration`: **requer migration nova do `core`** (os valores de 74 linhas
  estão em `backups/advertiserintegration-campos-removidos-*.csv`). `has_api_token` saiu da resposta e
  `has_vista_credentials` passou a olhar `vista_api_url` + `vista_customer_key`, que é o par que
  `services_vista` exige para mandar o lead.
- Agendador interno (APScheduler): pacote `core/cron/`, `RUN_CRON`,
  `LOG_REQUESTS_PURGE_SCHEDULE`, `MODEL_AUDIT_PURGE_SCHEDULE`, `docs/cron.md` e a dependência
  `APScheduler`. A importação noturna (`import_xml --window --origin cron`) e a limpeza de logs
  (novo comando `purge_logs`, que inclui `SearchLog` com `SEARCH_LOG_RETENTION_DAYS`) passam a
  depender de execução manual ou agendador externo.
- `import_legacy`: imóvel que a importação XML já criou (mesmo código, sem `legacy_id`)
  é mantido e só recebe o `legacy_id`, em vez de estourar a chave única
  `(advertiser, reference_code)`; código repetido no legado fica o primeiro. No fim o
  cache público é limpo inteiro e o site avisado (`invalidation_batch(everything=True,
  wait_site=True)`), já que gravações em lote não disparam os sinais de invalidação.
- Importação XML (`xml_import`) sem segurar memória no worker do gunicorn: painel e
  cron rodam `manage.py import_xml` num processo separado (`XML_IMPORT_SUBPROCESS`;
  novas opções `--batch` e `--origin`); o feed é baixado em blocos e lido em streaming
  (`iterparse`, um imóvel por vez) em vez de montar a árvore inteira; miniaturas de capa
  decodificam o JPEG já reduzido (`draft`) com 3 threads em vez de 6; log de memória por
  anunciante no lote. Start command do Railway com `MALLOC_ARENA_MAX=2` e
  `--max-requests 500`.

### Adicionado
- MFA opcional no Django Admin via `django-otp` (`ADMIN_MFA_ENABLED`). Apps
  `django_otp`, `otp_totp` e `otp_static` ficam sempre instalados; o
  `OTPAdminSite` é ativado apenas quando o flag está `True`. Detalhes em
  [docs/auth-permissions.md](docs/auth-permissions.md#mfa-no-django-admin).
- Paginação padrão `core.classes.pagination.StandardPagination` com `page_size`
  via query param e envelope amigável (`count`, `total_pages`, `page`,
  `page_size`, `next`, `previous`, `results`).
- Filtros padrão habilitados: `DjangoFilterBackend`, `SearchFilter`,
  `OrderingFilter`. Basta declarar `filterset_fields` / `search_fields` /
  `ordering_fields` no ViewSet.
- Versionamento explícito da API via `URLPathVersioning`. Default `v1`,
  versões permitidas configuráveis por env `API_ALLOWED_VERSIONS`.
- Comando `seed_demo` cria três usuários de demonstração (idempotente):
  - `admin@admin.com` / senha `admin` em **texto puro** — superuser do
    Django Admin (`is_staff=True`). Login direto em `/admin/`.
  - `admin@<projeto>.com` / senha `admin` (front envia MD5↑) — admin da
    API, role ADMIN. `<projeto>` derivado de `PROJECT_NAME`.
  - `a@a.com` / senha `a` (front envia MD5↑) — usuário comum da API.
  Usuários da API seguem a convenção Noclaf: o front envia a senha em
  MD5 uppercase e o Django aplica PBKDF2 por cima.

## [0.1.0] - 2026-05-05

### Adicionado
- Auditoria automática `created_by` / `updated_by` via `AbstractModel` +
  `BaseModelViewSet`.
- Log de requests HTTP (`LogRequest` + `RequestLoggerMiddleware`) com redação
  de PII e snapshot de usuário.
- Auditoria de mudanças em models (`LogModelChange` + `signals_audit` +
  `CurrentUserMiddleware`).
- Cron com schedules configuráveis (`LOG_REQUESTS_PURGE_SCHEDULE`,
  `MODEL_AUDIT_PURGE_SCHEDULE`).
- Bases abstratas e tabelas de infra concentradas em `core/models_base.py`.

### Mudou
- `models.py` reorganizado em 3 seções (Identidade, RBAC, Conteúdo público).
  Bases e tabelas de log saíram daqui.

### Removido
- Código morto: `SIB_API_KEY`, `permission_type_user.py`,
  `ChangePasswordSerializer`.

[Unreleased]: ../../compare/v0.1.0...HEAD
[0.1.0]: ../../releases/tag/v0.1.0
