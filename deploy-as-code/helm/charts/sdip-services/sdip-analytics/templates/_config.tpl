{{- /*
The Lenspack config file: values.config plus the sign-in (auth:) that signIn
chooses. values.config must not have an auth: of its own.
  password  the built-in admin only (LENSPACK_ADMIN_PASSWORD).
  sdip      people signed in to SDIP: the ingress (templates/ingress.yaml) asks
            sdip-backend about every request and passes the user and their SDIP
            roles on; Lenspack trusts them only with LENSPACK_PROXY_SECRET.
*/ -}}
{{- define "sdip-analytics.lenspackYaml" -}}
{{- $cfg := . -}}
{{- if regexMatch "(?m)^auth:" $cfg.config }}
{{- fail "sdip-analytics.config must not set auth: (it comes from sdip-analytics.signIn)" }}
{{- end }}
{{- if regexMatch "(?m)^sharing:" $cfg.config }}
{{- fail "sdip-analytics.config must not set sharing: (it comes from sdip-analytics.boardSharing)" }}
{{- end }}
{{- $mode := $cfg.signIn.mode | default "password" }}
{{- $cfg.config | trimSuffix "\n" }}
# Whether people may share the dashboards they make (values boardSharing). false: each stays its maker's alone.
sharing: {{ ternary "true" "false" (eq (toString $cfg.boardSharing) "true") }}
{{- if eq $mode "password" }}
auth: { kind: password, dir: /data/auth }
{{- else if eq $mode "sdip" }}
{{- $roles := list }}
{{- range $cfg.signIn.adminRoles }}{{ if not (regexMatch "^[A-Z][A-Z0-9_]*$" .) }}{{ fail (printf "sdip-analytics.signIn.adminRoles: %q is not an SDIP role code" .) }}{{ end }}{{ $roles = append $roles (printf "role:%s" .) }}{{ end }}
auth:
  kind: proxy
  secret: env:LENSPACK_PROXY_SECRET
  secretHeader: x-lenspack-proxy-secret
  userHeader: x-forwarded-user
  rolesHeader: x-forwarded-groups
  # The schemes whose department data the caller's departments may see
  # (sdip-backend: owned schemes plus active access permits), for the packs'
  # access rules and Trino's run_as principal. hidden: the field keys the
  # departments' field policy keeps from the caller (sdip-backend), for the
  # packs' hideFrom rule.
  attributeHeaders: { schemes: x-forwarded-schemes, hidden: x-forwarded-hidden, masked: x-forwarded-masked, aggregate: x-forwarded-aggregate }
  editors: ["*"]
  # Maintainers may change the packs' own (common) dashboards: no one, so they change only through their board files.
  maintainers: []
  # The AI usage page, which names every user: it followed the maintainers before, now the admin roles.
  usage: {{ $roles | toJson }}
  admins: {{ $roles | toJson }}
  signOutUrl: {{ printf "https://%s/" (required "sdip-analytics.signIn.sdipHost is required for signIn.mode sdip" $cfg.signIn.sdipHost) | quote }}
{{- else }}
{{- fail (printf "sdip-analytics.signIn.mode must be password or sdip, not %q" $mode) }}
{{- end }}
{{- end }}
