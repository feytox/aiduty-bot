# Сбои на стенде вручную

Это те же поломки, что в `make eval` (`evals/scenarios.py`), только запускаются руками, например для демо. Чтобы алерт дошёл до Telegram, агент должен быть запущен (`make up`). Каждый `critical`-алерт сразу запускает расследование и тратит токены, поэтому после демо откатывай поломку.

Алерты смотри в vmalert: http://192.168.59.2:30880/vmalert/alerts. `ProbeFailing` срабатывает примерно через 2 минуты после поломки, Telegram получает его ещё через 10 секунд.

## API масштабирован до нуля

Алерт `ProbeFailing` (critical), ожидаемый разбор `api-blue` / `misconfiguration`.

```sh
kubectl --context aiduty -n shortener scale deploy/api-blue --replicas=0
```

Откат:

```sh
kubectl --context aiduty -n shortener scale deploy/api-blue --replicas=2
```

## База остановлена

Алерт `ProbeFailing` (critical), ожидаемый разбор `postgres` / `dependency_failure` или `misconfiguration`.

```sh
kubectl --context aiduty -n shortener scale statefulset/postgres --replicas=0
```

Откат:

```sh
kubectl --context aiduty -n shortener scale statefulset/postgres --replicas=1
```

## База отклоняет новые ссылки

Алерт `LinkCreateErrors` (warning), ожидаемый разбор `postgres` / `misconfiguration`. Алерт считает долю неудачных созданий ссылок, поэтому нужен трафик. Запусти его в отдельном терминале и держи, пока алерт не сработает:

```sh
uv run python stand/scripts/traffic.py http://192.168.59.2:30080
```

```sh
kubectl --context aiduty -n shortener exec postgres-0 -c postgres -- sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "ALTER TABLE links ADD CONSTRAINT reject_inserts CHECK (false) NOT VALID"'
```

Откат:

```sh
kubectl --context aiduty -n shortener exec postgres-0 -c postgres -- sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "ALTER TABLE links DROP CONSTRAINT reject_inserts"'
```

## Перегрузка API по CPU

Алерт `ApiCpuNearLimit` (warning), ожидаемый разбор `api-blue` / `overload`. Генератор нагрузки сам остановится через 15 минут.

```sh
kubectl --context aiduty -n shortener run loadgen --image=httpd:2.4-alpine --restart=Never --command -- ab -k -c 64 -t 900 -n 100000000 http://api-blue:8000/probe
```

Откат:

```sh
kubectl --context aiduty -n shortener delete pod loadgen --ignore-not-found
```

Warning-алерты расследуются только по кнопке "Расследовать" под карточкой.
