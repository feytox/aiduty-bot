# Как воспроизвести сбои на стенде

1. [Подними стенд](../README.md#запуск). Для демо в Telegram запусти агента через `make up`. Обработка алертов тратит токены модели.
2. Вызови один сбой и проверь алерт в [vmalert](http://192.168.59.2:30880/vmalert/alerts). Обычно `ProbeFailing` срабатывает за 2 минуты.
3. Выполни откат и дождись исчезновения алерта перед следующим сценарием.

[Эталонные ответы агента](metrics.md#поломки-на-стенде)

## API без реплик (`ProbeFailing`)

```sh
kubectl --context aiduty -n shortener scale deploy/api-blue --replicas=0
```

Откат

```sh
kubectl --context aiduty -n shortener scale deploy/api-blue --replicas=2
```

## Postgres остановлен (`ProbeFailing`)

```sh
kubectl --context aiduty -n shortener scale statefulset/postgres --replicas=0
```

Откат

```sh
kubectl --context aiduty -n shortener scale statefulset/postgres --replicas=1
```

## Postgres отклоняет новые ссылки (`LinkCreateErrors`)

В отдельном терминале запусти генератор запросов на создание ссылок.

```sh
uv run python stand/scripts/traffic.py http://192.168.59.2:30080
```

В основном терминале запрети вставку строк в таблицу `links`.

```sh
kubectl --context aiduty -n shortener exec postgres-0 -c postgres -- sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "ALTER TABLE links ADD CONSTRAINT reject_inserts CHECK (false) NOT VALID"'
```

После срабатывания алерта сними ограничение и останови генератор через `Ctrl+C`.

```sh
kubectl --context aiduty -n shortener exec postgres-0 -c postgres -- sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "ALTER TABLE links DROP CONSTRAINT reject_inserts"'
```

## Перегрузка API по CPU (`ApiCpuNearLimit`)

```sh
kubectl --context aiduty -n shortener run loadgen --image=httpd:2.4-alpine --restart=Never --command -- ab -k -c 64 -t 900 -n 100000000 http://api-blue:8000/probe
```

Нагрузка прекратится через 15 минут. Для отката удали под генератора.

```sh
kubectl --context aiduty -n shortener delete pod loadgen --ignore-not-found
```

## Сбой при обновлении API (`ProbeFailing`)

Выбери один сценарий. Каждая команда временно разрешает остановку всех реплик. Иначе старые реплики продолжат обслуживать запросы и алерт не сработает.

### Образ фронтенда вместо API

```sh
kubectl --context aiduty -n shortener patch deploy/api-blue -p '{"spec":{"strategy":{"rollingUpdate":{"maxUnavailable":"100%"}},"template":{"spec":{"containers":[{"name":"api","image":"shortener-web:local"}]}}}}'
```

### Неверный порт Postgres

```sh
kubectl --context aiduty -n shortener patch deploy/api-blue -p '{"spec":{"strategy":{"rollingUpdate":{"maxUnavailable":"100%"}},"template":{"spec":{"containers":[{"name":"api","env":[{"name":"DATABASE_URL","value":"postgres://postgres:5433/shortener"}]}]}}}}'
```

### Лимит памяти 6 MiB (`OOMKilled`)

```sh
kubectl --context aiduty -n shortener patch deploy/api-blue -p '{"spec":{"strategy":{"rollingUpdate":{"maxUnavailable":"100%"}},"template":{"spec":{"containers":[{"name":"api","resources":{"requests":{"memory":"6Mi"},"limits":{"memory":"6Mi"}}}]}}}}'
```

### Три поломки сразу

Неверный порт, лимит памяти 6 MiB и ноль реплик. Поды не создаются, поэтому порт и лимит видны только в конфигурации Deployment.

```sh
kubectl --context aiduty -n shortener patch deploy/api-blue -p '{"spec":{"replicas":0,"strategy":{"rollingUpdate":{"maxUnavailable":"100%"}},"template":{"spec":{"containers":[{"name":"api","env":[{"name":"DATABASE_URL","value":"postgres://postgres:5433/shortener"}],"resources":{"requests":{"memory":"6Mi"},"limits":{"memory":"6Mi"}}}]}}}}'
```

### Откат для всех четырёх сценариев

`rollout undo` не восстанавливает `maxUnavailable` и число реплик, поэтому верни их отдельной командой.

```sh
kubectl --context aiduty -n shortener rollout undo deploy/api-blue
kubectl --context aiduty -n shortener patch deploy/api-blue -p '{"spec":{"replicas":2,"strategy":{"rollingUpdate":{"maxUnavailable":0}}}}'
kubectl --context aiduty -n shortener rollout status deploy/api-blue --timeout=180s
```

## Проверки редиректа прекратились (`ProbeMissing`)

После остановки `blackbox-exporter` редирект по-прежнему отвечает HTTP 302.

```sh
kubectl --context aiduty -n monitoring scale deploy/blackbox-exporter --replicas=0
```

Откат

```sh
kubectl --context aiduty -n monitoring scale deploy/blackbox-exporter --replicas=1
```
