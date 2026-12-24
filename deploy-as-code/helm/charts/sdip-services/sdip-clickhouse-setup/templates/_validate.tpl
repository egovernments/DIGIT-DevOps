{{- /* Names go into SQL unquoted by the shell, so allow identifiers only. */ -}}
{{- define "sdip-clickhouse-setup.names" -}}
{{- $cfg := . -}}
{{- $names := concat (list $cfg.readUser $cfg.nlSqlUser $cfg.defaultDatabase $cfg.clickhouse.adminUser) $cfg.databases -}}
{{- range $n := $names }}
{{- if not (regexMatch "^[A-Za-z_][A-Za-z0-9_]*$" (toString $n)) }}
{{- fail (printf "sdip-clickhouse-setup: %q is not a plain identifier (letters, digits, _)" (toString $n)) }}
{{- end }}
{{- end }}
{{- if and (eq (toString $cfg.seedSyntheticRegistry) "true") (not (has "ubi" $cfg.databases)) }}
{{- fail "sdip-clickhouse-setup: seedSyntheticRegistry writes to ubi, so databases must include ubi" }}
{{- end }}
{{- range $cfg.retiredDatabases | default list }}
{{- if not (regexMatch "^[A-Za-z_][A-Za-z0-9_]*$" (toString .)) }}{{ fail (printf "sdip-clickhouse-setup: retired database %q is not a plain identifier" (toString .)) }}{{ end }}
{{- if has . $cfg.databases }}{{ fail (printf "sdip-clickhouse-setup: %s is in both databases and retiredDatabases" .) }}{{ end }}
{{- end }}
{{- if not (has $cfg.defaultDatabase $cfg.databases) }}
{{- fail (printf "sdip-clickhouse-setup: defaultDatabase %q must be one of databases" $cfg.defaultDatabase) }}
{{- end }}
{{- end }}
