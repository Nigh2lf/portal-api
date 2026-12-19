# App `xml_import` — importação dos XML dos anunciantes

Substitui `xml/salvartodosxml.php`, `xml/salvartodosxmllocal.php` e `xml/importarxml.php`
do legado. Models continuam em `core/models.py` (`AdvertiserIntegration`, `XmlImportBatch`,
`XmlImportRun`, `XmlImportError`, `RejectedProperty`); aqui só há serviços e comandos.

## Fluxos

1. **Baixar e normalizar** (`services/download.py`): baixa `AdvertiserIntegration.xml_url`
   em blocos para um arquivo temporário, lê o XML em streaming (`formats.read_file`, um
   imóvel por vez, sem montar a árvore inteira) e grava `media/xml_import/<id do anunciante>.json`
   no formato normalizado (ver `formats/base.py`), substituindo o anterior.
2. O snapshot do banco do legado (`PI-<id>.xml`) **não existe mais**: o fluxo 3 compara
   direto com o banco.
3. **Comparar e aplicar** (`services/apply.py`): casa pelo código do anunciante e grava
   em lote o que é novo ou mudou; exclui o que saiu do feed; registra os ignorados.
4. **Capas** (`services/photos.py`): baixa a capa de cada imóvel novo ou trocado (a foto
   marcada no feed, senão a primeira) e grava a miniatura 480x320 no storage (S3). Imóvel
   cuja capa não baixa ou não é imagem válida **é rejeitado**: sai do site (soft delete) e
   entra em `RejectedProperty` com motivo "Foto de capa indisponível: <url>", além de um
   `XmlImportError` na execução. A rejeição é automática e revista a cada importação: se a
   foto voltar, o imóvel volta e o registro some.

`services/execution.py` orquestra um anunciante (`import_advertiser`) e a janela noturna
(`run_window`). `services/batches.py` cuida dos **lotes** (`XmlImportBatch`): fila de
anunciantes, contadores de progresso, batimento (`heartbeat_at`) e cancelamento
cooperativo (`services/cancellation.py`), checado entre anunciantes, depois do download e a
cada 200 imóveis comparados, nunca durante a gravação de um anunciante.

## Formatos (`formats/readers.py`)

| Integrador (`legacy_id`) | Formato | Itens |
|---|---|---|
| 1 Petrópolis Imóveis (TrustImóvel) | `pi` | `Imoveis/Imovel` |
| 2 Value Gaia | `value_gaia` | `Imoveis/Imovel` |
| 3 Viva Real (VRSync) | `viva_real` | `Listings/Listing` |
| 4 Union Software | `union` | `Imoveis/Imovel` |
| 5 Vista (feed vistahost) | `vista` | `Imovel` direto na raiz |

A estrutura do arquivo prevalece sobre o integrador cadastrado (exceto PI × Value
Gaia, que têm a mesma estrutura). Tabelas de tipo e de características portadas do
legado; bugs documentados corrigidos (item/foto único, "Sale/Rent", flags repetidas).

**Características (D19).** A importação não cria `Feature`. Cada nome de `infra_imovel` /
`infra_condominio` é comparado com o catálogo ativo do mesmo escopo, pelo nome e pelos
`import_aliases` (sem acento e sem maiúsculas; `services/features.py`). O que casa vira vínculo;
o resto fica como texto no imóvel (`extra_features` / `extra_condominium_features`, até 60 nomes
por escopo) e aparece na aba Rejeitadas do admin (`RejectedFeature`), recalculada no fim do lote
ou da importação avulsa.

As chaves do JSON normalizado (`codigo`, `preco_venda`, `fotos`...) e da simulação
(`novos`, `alterados`, `codigos_alterados`...) são contrato de dados lido pelo painel e
ficam em português; identificadores de código são em inglês.

## Regras

- Limite do plano: entram os N primeiros do feed; fotos até o limite; destaque e
  superdestaque na ordem do feed até os limites do anunciante.
- Cidade desconhecida ou sem preço: ignorado (o imóvel existente fica como está).
  Código barrado em `RejectedProperty` pela moderação: ignorado. Tudo vira `XmlImportError`
  da execução.
- Capa que não baixa: imóvel rejeitado (fluxo 4). Só a moderação barra o código nas próximas
  importações; a rejeição por foto é tentada de novo a cada noite.
- Tipo desconhecido → "Outros"; bairro desconhecido → texto em `neighborhood_name`.
  Nomes casam sem acento/maiúsculas, também pelos `import_aliases`.
- Fora do feed (ou acima do limite) → **excluído** (as estatísticas ficam no anunciante:
  visitas, cliques e mensagens têm `SET_NULL`). Feed sem imóveis não exclui nada.
- Código repetido no banco para o mesmo anunciante: fica um, os demais são excluídos.

## Execução

Toda importação roda em `python manage.py import_xml` num **processo separado**
(`services/spawn.py`), disparado pelo painel. O motivo é memória: a
importação chega a centenas de MB (feed, miniaturas com Pillow) e o Python não devolve ao
sistema o que já pegou; numa thread do gunicorn o worker ficaria desse tamanho até
reiniciar. O processo filho devolve tudo ao terminar. `XML_IMPORT_SUBPROCESS=false` volta
ao modelo de threads (só para depurar). O log de cada anunciante no lote traz
`memória rss=... pico=...` para achar o feed pesado.

- **Janela noturna:** não há agendador no serviço web (removido em 2026-10-09). Para
  importar toda noite, agende por fora `python manage.py import_xml --window --origin cron`
  (uma linha em `scripts/cron/portal-api.cron`, ver `docs/deploy.md`). Não inicia anunciante depois de
  `XML_IMPORT_WINDOW_END` (03:00); quem ficou de fora vai primeiro na noite seguinte.
  `GET_LOCK` do MySQL garante uma execução só.
- **Admin:** tela "Importações XML" → "Importar agora" (todos os anunciantes ou os
  escolhidos; simulação com um só), via `POST /api/v1/xml-import-runs/batches/`.
  O lote é criado `QUEUED` e `import_xml --batch <id>` roda no processo filho.
  Progresso em `GET .../batches/active/`; cancelar em `POST .../batches/<id>/cancel/`.
- **Comando:** `python manage.py import_xml --advertiser <Id_Cliente|UUID> [--simulate] [--no-download]`,
  `--all`, `--window [--origin cron]` ou `--batch <uuid>`.

E-mails (`xml_import/services/reports.py`):

- **Início e fim de cada lote** (painel, cron e comando `--window`/`--all`/`--batch`) para o
  e-mail das **Configurações gerais** do admin (`GeneralSettings.xml_import_notify_email`),
  só com `xml_import_notify_enabled` ligado. O do início traz a fila de anunciantes; o do fim,
  os totais e um bloco por anunciante (situação, no XML, novos, alterados, excluídos,
  ignorados, sem foto de capa e o motivo de falha/pulo). Disparados em `batches.run_batch`;
  erro inesperado no lote (`run_batch_safely`) ainda manda o do fim. O `--advertiser` avulso e
  a simulação não enviam.
- **Relatório da carga** para o anunciante com "notificar por e-mail", como o legado
  (`Relatorio-Carga-Diaria.html`): imóveis no XML, válidos, inválidos e os códigos que
  ficaram de fora com o motivo. Só em lote do cron e só com
  `XML_IMPORT_ADVERTISER_REPORTS=true`; desligado enquanto o cron do legado ainda manda
  o mesmo relatório. Cópia para `XML_IMPORT_REPORT_EMAIL`. Marca `report_email_sent`.

Feeds que falhavam em 2026-12-09 (27 de 69, sempre os mesmos): 9 timeouts, todos no host
`iwrobust.com`, que também não conecta fora do EC2; 17 com 404/400 do provedor (URL
vencida na Value Gaia, imobibrasil, goiconnect e Union); a Iga Imóveis (Vista) responde
vazio. Não é problema do leitor: o anunciante precisa mandar a URL nova, ou a
integração deve ser desativada no admin.
