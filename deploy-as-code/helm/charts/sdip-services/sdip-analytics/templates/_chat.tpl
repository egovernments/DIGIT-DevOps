{{- /*
sdip-analytics.chatProvider: the LENSPACK_LLM_PROVIDERS entry for .chat, as a
dict, or an empty dict when the chat is off. Fails the render on a bad setting.

  openai      OpenAI API, openai-compatible adapter
  google      Gemini through its OpenAI-compatible endpoint (as sdip/run.sh)
  anthropic   Anthropic API, anthropic adapter
  open-model  any OpenAI-compatible endpoint (vLLM, Ollama, TGI, ...);
              baseUrl and model required, key optional (useApiKey: false)
*/ -}}
{{- define "sdip-analytics.chatProvider" -}}
{{- $chat := .chat | default dict -}}
{{- $out := dict -}}
{{- /* Fail closed: only true (or "true") turns the chat on, and anything but
       true/false stops the render, so a quoted "false" cannot enable it. */ -}}
{{- $enabled := toString $chat.enabled -}}
{{- if not (has $enabled (list "true" "false" "<nil>")) -}}
{{- fail (printf "sdip-analytics.chat.enabled must be true or false, not %q" $enabled) -}}
{{- end -}}
{{- if eq $enabled "true" -}}
{{- $defaults := dict
    "openai"     (dict "label" "OpenAI"        "baseUrl" "https://api.openai.com/v1"                                "model" "gpt-4.1-mini")
    "google"     (dict "label" "Google Gemini" "baseUrl" "https://generativelanguage.googleapis.com/v1beta/openai" "model" "gemini-3.5-flash-lite")
    "anthropic"  (dict "label" "Anthropic"     "baseUrl" ""                                                         "model" "claude-haiku-5-5")
    "open-model" (dict "label" "Open model"    "baseUrl" ""                                                         "model" "") -}}
{{- $p := toString $chat.provider -}}
{{- if not (hasKey $defaults $p) -}}
{{- fail (printf "sdip-analytics.chat.provider must be openai, anthropic, google or open-model, not %q" $p) -}}
{{- end -}}
{{- $d := get $defaults $p -}}
{{- $model := $chat.model | default $d.model -}}
{{- $baseUrl := $chat.baseUrl | default $d.baseUrl -}}
{{- $useKey := ne (toString $chat.useApiKey) "false" -}}
{{- if and (eq $p "open-model") (not $baseUrl) -}}
{{- fail "sdip-analytics.chat.baseUrl is required for provider open-model (an OpenAI-compatible URL ending in /v1)" -}}
{{- end -}}
{{- if and (eq $p "open-model") (not $model) -}}
{{- fail "sdip-analytics.chat.model is required for provider open-model" -}}
{{- end -}}
{{- if and (not $useKey) (ne $p "open-model") -}}
{{- fail (printf "sdip-analytics.chat.useApiKey: false is only for provider open-model; %s needs a key" $p) -}}
{{- end -}}
{{- $out = dict "name" $p "label" (printf "%s (%s)" $d.label $model) "model" $model -}}
{{- if eq $p "anthropic" -}}{{- $_ := set $out "kind" "anthropic" -}}{{- end -}}
{{- if $baseUrl -}}{{- $_ := set $out "baseUrl" $baseUrl -}}{{- end -}}
{{- if $useKey -}}{{- $_ := set $out "apiKeyFile" "/llm/api-key" -}}{{- end -}}
{{- /* Lenspack prices only these Anthropic models itself (adapters/anthropic.ts,
       Lenspack b947585); every other model needs chat.pricing, or its calls are
       unpriced and budget.usdPerDay cannot cap them. */ -}}
{{- $builtinPrices := list "claude-fable-5-1" "claude-opus-5-5" "claude-opus-5" "claude-sonnet-5-5" "claude-sonnet-5" "claude-sonnet-4-6" "claude-haiku-5-5" "claude-haiku-4-5" -}}
{{- $pricing := $chat.pricing | default dict -}}
{{- if $pricing -}}
{{- if not (and (hasKey $pricing "input") (hasKey $pricing "output")) -}}
{{- fail "sdip-analytics.chat.pricing needs input and output (US$ per million tokens); cachedInput is optional" -}}
{{- end -}}
{{- range $k, $v := $pricing -}}
{{- if not (has (kindOf $v) (list "float64" "int" "int64")) -}}
{{- fail (printf "sdip-analytics.chat.pricing.%s must be a number, not %q" $k (toString $v)) -}}
{{- end -}}
{{- end -}}
{{- $_ := set $out "pricing" $pricing -}}
{{- else if not (and (eq $p "anthropic") (has $model $builtinPrices)) -}}
{{- fail (printf "sdip-analytics.chat.pricing is required for %s model %s: without it the daily budget cannot cap spend. Set input and output in US$ per million tokens (0 for a free self-hosted model)." $p $model) -}}
{{- end -}}
{{- end -}}
{{- toJson $out -}}
{{- end -}}
