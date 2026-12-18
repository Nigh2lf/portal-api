# GeneralSettings (configurações gerais)

`view_name`: `general_settings` · papéis: `ADMIN` · base: `/api/v1/general-settings/`

Configurações do sistema editadas no admin. É uma linha só (`GeneralSettings.load()`),
criada com os padrões na primeira leitura.

Toda resposta usa o envelope `{success, status, message, data, error}`.

| Método | URL | Permissão |
|---|---|---|
| GET | `/api/v1/general-settings/` | `READ` |
| PATCH | `/api/v1/general-settings/update/` | `UPDATE` |

## Campos

- `id` (uuid, leitura).
- `xml_import_notify_enabled` (bool, padrão `false`): envia os e-mails de início e de fim
  de cada lote da importação XML (painel, cron e comando `import_xml --window/--all/--batch`).
  O do fim traz o resumo por anunciante. Ver `xml_import/services/reports.py`.
- `xml_import_notify_email` (e-mail, padrão `""`): destinatário desses e-mails.
- `updated_at` (ISO, leitura).

## GET /api/v1/general-settings/

`data`: os campos acima.

## PATCH /api/v1/general-settings/update/

Body: qualquer subconjunto de `xml_import_notify_enabled` e `xml_import_notify_email`.
O e-mail é gravado sem espaços e em minúsculas.

`data`: os campos gravados. `message`: "Configurações salvas."

Erros `400`: `xml_import_notify_email` inválido, ou vazio com o envio ligado
("Informe o e-mail para ligar os avisos da importação.").
