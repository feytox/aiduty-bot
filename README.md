# AIDuty Bot

Агент для дежурного разработчика. На каждый алерт из Alertmanager он заводит тему в чате дежурных в Telegram и пишет, шум это, дубль, проблема с фиксом одной командой или инцидент для человека. По кнопке "Расследовать" (для `critical` сразу) агент смотрит кластер, логи и метрики и присылает отчёт: компонент, причина, доказательства и команда для исправления.

Стенд для демо - сокращатель ссылок в minikube с VictoriaMetrics, VictoriaLogs, vmalert и Alertmanager (`stand/`). Агент, его Postgres и Langfuse поднимаются через docker compose.

## Запуск

Нужны Docker, minikube, kubectl, helm, helmfile и uv.

1. Создать `.env` со сгенерированными паролями и вписать в него `LLM_API_KEY`:

   ```sh
   make .env
   ```

2. Поднять стенд: кластер minikube с профилем `aiduty`, приложение, мониторинг и под `toolbox`, в котором агент выполняет команды:

   ```sh
   make stand
   ```

3. Поднять агента, Postgres и Langfuse:

   ```sh
   make up
   ```

Langfuse открывается по адресу `LANGFUSE_PUBLIC_URL` (http://127.0.0.1:3000: ссылки на localhost Telegram не принимает), логин `LANGFUSE_USER_EMAIL` и пароль `LANGFUSE_USER_PASSWORD` из `.env`. Без настроек Telegram агент пишет инциденты в лог: `make logs`.

## Telegram

1. Создать бота в @BotFather и вписать токен в `TELEGRAM_BOT_TOKEN`.
2. Создать группу, включить в ней темы и добавить бота администратором с правом управлять темами.
3. Вписать id группы в `TELEGRAM_CHAT_ID`, а Telegram id дежурных, которым можно запускать расследование, через запятую в `TELEGRAM_ALLOWED_USER_IDS`.
4. Пересоздать агента: `docker compose up -d --force-recreate agent`.

## Безопасность

Агент выполняет команды только через `kubectl exec` в под `toolbox`: его kubeconfig не разрешает ничего, кроме этого. У `toolbox` роль `view` без доступа к Secrets, метрики и логи он читает через `vmauth`, который пропускает только запросы на чтение, а NetworkPolicy закрывает ему всё остальное, включая интернет.

## Проверка качества

- `make test` - тесты без обращений к модели. Тесты хранилища инцидентов запускаются, если задан `TEST_DATABASE_URL`.
- `make eval` - оценка на живом стенде, описана в [docs/metrics.md](docs/metrics.md). Тратит токены.
  Отдельные сценарии и число прогонов задаёт `EVAL_ARGS`, например `make eval EVAL_ARGS="--scenario postgres-down --runs 1"`.
- `make eval-stand` - проверяет, что поломки из сценариев вызывают нужные алерты, без вызовов модели.

Как вызвать те же сбои вручную, например для демо, описано в [docs/faults.md](docs/faults.md).
