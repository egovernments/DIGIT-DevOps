{{- /* Names go into SQL unquoted by the shell, so allow identifiers only. */ -}}
{{- define "sdip-clickhouse-setup.names" -}}
{{- $cfg := . -}}
{{- $names := concat (list $cfg.readUser $cfg.nlSqlUser $cfg.defaultDatabase $cfg.clickhouse.adminUser) $cfg.databases -}}
{{- range $n := $names }}
{{- if not (regexMatch "^[A-Za-z_][A-Za-z0-9_]*$" (toString $n)) }}
{{- fail (printf "sdip-clickhouse-setup: %q is not a plain identifier (letters, digits, _)" (toString $n)) }}
{{- end }}
{{- end }}
{{- if and (or (eq (toString $cfg.seedSyntheticSpine) "true") (eq (toString $cfg.seedSyntheticRegistry) "true")) (not (has "silver" $cfg.databases)) }}
{{- fail "sdip-clickhouse-setup: seedSyntheticSpine and seedSyntheticRegistry write to silver, so databases must include silver" }}
{{- end }}
{{- if not (has $cfg.defaultDatabase $cfg.databases) }}
{{- fail (printf "sdip-clickhouse-setup: defaultDatabase %q must be one of databases" $cfg.defaultDatabase) }}
{{- end }}
{{- end }}
