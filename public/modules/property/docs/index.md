# Public Property (busca, detalhe, favoritos, eventos)

App `public` · **sem login** (`AllowAny`, throttle `public`) · base:
`/api/v1/public/portals/{portal_slug}/properties/`

Todos os endpoints respeitam o escopo de visibilidade do portal (ver
`public/services/scope.py`): imóveis publicados e ativos de anunciantes
publicados no portal (ou combinados), nas cidades cobertas.

| Método | URL | Descrição |
|---|---|---|
| GET | `.../properties/` | Busca com filtros e paginação |
| GET | `.../properties/{slug}/` | Detalhe (aceita o `reference_code` no lugar do slug) |
| GET | `.../properties/by-ids/?ids=a,b,c` | Cards dos ids informados (favoritos), até 100 |
| GET | `.../properties/{slug}/photos/` | Fotos do imóvel, capa primeiro (passar fotos no card) |
| POST | `.../properties/inquiries/` | Mensagem ao anunciante do imóvel |
| POST | `.../properties/contact-clicks/` | Clique em telefone/WhatsApp |

## GET .../properties/

Query params: `purpose` (`SALE` padrão, `RENT`, `SEASONAL`), `property_type`,
`city`, `neighborhood`, `advertiser` (slugs), `condominium` (`inside` |
`outside`), `bedrooms` (`1,2,3,4`; 4 = quatro ou mais), `parking` (1–5
exato; 6 = seis ou mais), `price_min`, `price_max` (no preço do objetivo),
`code` (contém), `ordering` (`recent` padrão, `price_asc`, `price_desc`),
`page`, `page_size` (padrão `results_per_page` do portal, máx. 60),
`track=0` para não registrar a busca em `SearchLog`.
Robô também não entra no `SearchLog` (ver *Robôs*).

Ordenação sempre começa por destaque e por ter foto, como no legado.

`data`: `results[]` (card de imóvel, ver `public/modules/portal/docs`),
`count`, `page`, `page_size`, `total_pages`, `counters` (`{sale, rent,
seasonal}` ignorando o objetivo e o preço), `max_price` (maior preço do
objetivo no conjunto filtrado, para o slider), `applied` (`{property_type,
city, neighborhood}` resolvidos, ou `null`).

Erros `400` em `purpose`, `condominium`, `ordering`, `page`, `page_size`,
`parking`, `price_min`, `price_max`.

## GET .../properties/{slug}/

Registra `PropertyView` (salvo `?track=0` ou se for robô, ver *Robôs*). O mesmo IP só conta
uma vez por imóvel a cada 30 min (apertar F5 não aumenta o contador); a trava fica no cache
(`public/modules/property/service/view_service.py`).

`data.property`: `id`, `reference_code`, `slug`, `title`, `ad_type` (`NORMAL` | `FEATURED` | `SUPER_FEATURED`; superdestaque vem antes de destaque na ordenação),
`property_type` (`{id, name, slug}`), `city` (`{id, name, slug, state_code}`),
`neighborhood` (`{id, name, slug}` ou `null`), `neighborhood_name`,
`state_code`, `is_in_condominium`, `bedrooms`, `suites`, `bathrooms`,
`parking_spaces`, `built_area`, `total_area`, `description` (HTML),
`features[]`, `condominium_features[]`, `fees[]` (`{description, amount,
period, notes}`), `sale_price`, `rent_price`, `seasonal_rent_price`,
`photos[]` (`{id, url, thumbnail_url, sort_order, is_cover}`), `advertiser`
(`{id, slug, type, name, creci, logo_url, phone, phone_secondary, whatsapp,
email, website, address, has_hotsite, hotsite_slug, total_properties,
total_sale, total_rent, total_seasonal}`), `published_at`, `created_at`,
`updated_at`.

`data.related[]`: até 6 cards do mesmo tipo e cidade, preço mais próximo.
`data.related_links[]`: `{purpose, property_type, city, neighborhood|null}`.

## GET .../properties/{slug}/photos/

Fotos do imóvel para o card da listagem passar as fotos: a busca só traz a capa,
e o site chama este endpoint quando o visitante pede a próxima foto de um card.
Aceita o `reference_code` no lugar do slug. `data[]`: `{id, url, thumbnail_url,
sort_order, is_cover}`, capa primeiro e depois pela ordem. Cache no escopo
`listing`. `404` se o imóvel não estiver visível no portal.

## POST .../properties/inquiries/

Body: `property` (UUID), `name`, `email`, `phone`, `message`,
`contact_preferences[]` (`WHATSAPP` | `PHONE` | `EMAIL`), `recaptcha_token`
(obrigatório só com `RECAPTCHA_SECRET_KEY`; ação `contatar`; reprovado → `400`
em `error.recaptcha_token`).

Bloqueia (`403`) remetentes em `BlockedSender` (e-mail ou IP). Resposta
`201` com `data.id`. Regra em `service/inquiry_service.py`.

Depois do commit, em thread (legado: `Contactar.php`):

- e-mail ao anunciante (ou ao portal, se o anunciante não tem e-mail real), com
  cópia ao e-mail do portal e `Reply-To` = visitante; assunto
  `[Cód - <código>] - <nome> tem interesse no imóvel - <portal>`, foto da capa e
  link para o imóvel;
- se a integração do anunciante tem `vista_api_url` e `vista_customer_key`, o
  lead vai ao CRM Vista (`POST <url>/lead?key=<chave>`, campo `cadastro`);
  cada chamada fica em `IntegrationLog` (`service = vista_lead`) e o sucesso
  preenche `forwarded_to_crm_at`.

## POST .../properties/contact-clicks/

Body: `property` (UUID) ou `advertiser` (UUID), `channel` (`PHONE` |
`WHATSAPP`). Resposta `{ok: true}`.
De robô responde `{ok: true}` sem gravar (ver *Robôs*).

## Robôs

Buscador, raspador e prévia de link não contam como visita: `PropertyView`,
`SearchLog` e `PropertyContactClick` não são gravados quando o `User-Agent`
do visitante é de robô (`public/services/bots.py`). O site **continua
respondendo normalmente** a eles — o que muda é só o que a API grava.
O `User-Agent` vem do visitante em `X-Visitor-User-Agent`
(`core/middleware/visitor_ip.py`); vazio conta como visita.

# Public Advertiser (imobiliárias)

Base: `/api/v1/public/portals/{portal_slug}/advertisers/`

| Método | URL | Descrição |
|---|---|---|
| GET | `.../advertisers/` | `{agencies: [...], brokers: [...]}` com página no portal, ordem aleatória |
| GET | `.../advertisers/{slug}/` | Hotsite (exige `has_hotsite`); 404 caso contrário |

Campos: os mesmos de `data.property.advertiser` acima. Para listar os
imóveis do hotsite use a busca com `advertiser={slug}`.

## GET /api/v1/public/portals/{portal_slug}/properties/{slug}/related/

Imóveis relacionados (mesmo tipo e cidade, preço mais próximo no mesmo
objetivo), até 6. Aceita slug ou código. `data`: lista de cards (mesmo formato
de `featured-properties`). `404` se o imóvel não estiver visível no portal.

O detalhe aceita `?related=0` para não calcular os relacionados; o site usa
essa opção e busca esta rota à parte, para a página aparecer antes.

## Vários bairros na busca

`GET /api/v1/public/portals/{portal_slug}/properties/` aceita
`neighborhood=slug1,slug2` (até 20). Sem `city`, cada slug é resolvido
preferindo a cidade principal do portal. Slugs inexistentes são ignorados; se
nenhum existir, o resultado é vazio. `data.applied.neighborhoods` traz
`[{name, slug}]` dos bairros aplicados; `data.applied.neighborhood` continua
preenchido só quando há exatamente um. Com bairros de uma única cidade e sem
`city`, `applied.city` vem preenchida com essa cidade.

`show_city_filter` do portal vem `true` quando a flag está ligada **ou** o
portal tem mais de uma cidade.
