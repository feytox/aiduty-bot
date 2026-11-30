{{- define "api.weightedBackends" -}}
{{- range $track, $version := .Values.tracks }}
- name: api-{{ $track }}
  port: 8000
  weight: {{ index $.Values.route.weights $track | default 0 }}
{{- end }}
{{- end -}}
