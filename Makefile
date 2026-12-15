.PHONY: up down logs fmt lint test eval eval-judge eval-stand stand stand-cluster stand-images stand-down

GENERATED := LANGFUSE_USER_PASSWORD POSTGRES_PASSWORD CLICKHOUSE_PASSWORD MINIO_PASSWORD \
	REDIS_PASSWORD LANGFUSE_SALT LANGFUSE_ENCRYPTION_KEY LANGFUSE_NEXTAUTH_SECRET ALERTMANAGER_TOKEN

STAND := aiduty
KUBECTL := kubectl --context $(STAND)
AGENT_KUBECONFIG := .kube/agent.yaml
export VERSION ?= $(shell git describe --always --dirty)
EVAL_ARGS ?= --runs 3

.env:
	cp .env.example $@
	for key in $(GENERATED); do sed -i "s/^$$key=$$/$$key=$$(openssl rand -hex 32)/" $@; done
	sed -i "s/^LANGFUSE_PUBLIC_KEY=$$/LANGFUSE_PUBLIC_KEY=pk-lf-$$(openssl rand -hex 16)/" $@
	sed -i "s/^LANGFUSE_SECRET_KEY=$$/LANGFUSE_SECRET_KEY=sk-lf-$$(openssl rand -hex 16)/" $@
	@echo "Created .env with generated secrets; fill LLM_API_KEY."

up: .env $(AGENT_KUBECONFIG)
	docker compose up -d --build --wait

down:
	docker compose down

logs:
	docker compose logs -f agent

eval: $(AGENT_KUBECONFIG)
	docker compose stop agent
	uv run python -m evals.run $(EVAL_ARGS)

eval-judge:
	uv run python -m evals.judge --run-id "$(RUN_ID)"

eval-stand:
	docker compose stop agent
	uv run python -m evals.run --stand-only

stand: .env stand-images
	$(KUBECTL) apply -f stand/k8s/
	$(KUBECTL) create namespace monitoring --dry-run=client -o yaml | $(KUBECTL) apply -f -
	$(KUBECTL) -n monitoring create secret generic alertmanager-agent \
		--from-literal=token="$$(sed -n 's/^ALERTMANAGER_TOKEN=//p' .env)" \
		--dry-run=client -o yaml | $(KUBECTL) apply -f -
	cd stand && helmfile sync
	$(KUBECTL) -n shortener rollout status deploy -l app=api --timeout=180s
	$(KUBECTL) -n aiduty rollout status statefulset/toolbox --timeout=180s
	$(MAKE) -B $(AGENT_KUBECONFIG)

stand-cluster:
	minikube start -p $(STAND) --driver=docker --cni=calico --subnet=192.168.59.0/24 \
		--memory=5g --cpus=4

stand-images: stand-cluster
	eval "$$(minikube -p $(STAND) docker-env --shell bash)" && \
	docker build --build-arg VERSION=$(VERSION) -t shortener-api:$(VERSION) stand/backend && \
	docker build --build-arg VERSION=$(VERSION) -t shortener-web:local stand/frontend

stand-down:
	minikube stop -p $(STAND)

$(AGENT_KUBECONFIG):
	mkdir -p $(@D)
	$(KUBECTL) -n aiduty get secret agent-token -o jsonpath='{.data.ca\.crt}' | base64 -d > $(@D)/ca.crt
	kubectl config --kubeconfig=$@ set-cluster $(STAND) --server=https://192.168.59.2:8443 \
		--certificate-authority=$(@D)/ca.crt --embed-certs=true
	kubectl config --kubeconfig=$@ set-credentials agent \
		--token="$$($(KUBECTL) -n aiduty get secret agent-token -o jsonpath='{.data.token}' | base64 -d)"
	kubectl config --kubeconfig=$@ set-context $(STAND) --cluster=$(STAND) --user=agent \
		--namespace=aiduty
	kubectl config --kubeconfig=$@ use-context $(STAND)
	rm $(@D)/ca.crt

fmt:
	uv run ruff check --fix
	uv run ruff format

lint:
	uv run ruff check
	uv run ruff format --check

test:
	uv run pytest
