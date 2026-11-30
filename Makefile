.PHONY: up down logs fmt lint test

GENERATED := LANGFUSE_USER_PASSWORD POSTGRES_PASSWORD CLICKHOUSE_PASSWORD MINIO_PASSWORD \
	REDIS_PASSWORD LANGFUSE_SALT LANGFUSE_ENCRYPTION_KEY LANGFUSE_NEXTAUTH_SECRET

.env:
	cp .env.example $@
	for key in $(GENERATED); do sed -i "s/^$$key=$$/$$key=$$(openssl rand -hex 32)/" $@; done
	sed -i "s/^LANGFUSE_PUBLIC_KEY=$$/LANGFUSE_PUBLIC_KEY=pk-lf-$$(openssl rand -hex 16)/" $@
	sed -i "s/^LANGFUSE_SECRET_KEY=$$/LANGFUSE_SECRET_KEY=sk-lf-$$(openssl rand -hex 16)/" $@
	@echo "Created .env with generated secrets; fill LLM_API_KEY."

up: .env
	docker compose up -d --build --wait

down:
	docker compose down

logs:
	docker compose logs -f agent

fmt:
	uv run ruff check --fix
	uv run ruff format

lint:
	uv run ruff check
	uv run ruff format --check

test:
	uv run pytest
