# Thin wrapper around the scripts in cluster/. Tunables live in
# cluster/cluster.env (created from config/cluster.env.example), versions in
# cluster/versions.env.

SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c
.DEFAULT_GOAL := help

VENV := .venv
PY := $(VENV)/bin/python
VENV_ML := .venv-ml
# Where `make host-spec` writes its JSON; override with OUT=path.
OUT ?= runs/host-spec.json

.PHONY: help venv check up down smoke build build-dummy host-spec run runs dataset ml viewer test lint prometheus grafana

help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

venv: $(VENV)/.installed ## Create .venv and install the package with its pinned dependencies

$(VENV)/.installed: pyproject.toml
	python3 -m venv $(VENV)
	$(PY) -m pip install --quiet --upgrade pip
	$(PY) -m pip install --quiet --editable '.[dev]'
	@touch $@

check: ## Verify host requirements (tools, Docker, cgroup v2, memory budget)
	@cluster/check-requirements.sh

up: ## Create the cluster and install monitoring (idempotent)
	@cluster/up.sh

down: ## Delete the cluster and all its k3d resources
	@cluster/down.sh

build: venv ## Build workloads/$(WORKLOAD) and import it into the agent node (WORKLOAD=name)
	@test -n "$(WORKLOAD)" || { echo "usage: make build WORKLOAD=<name>" >&2; exit 2; }
	@cluster/build-workload.sh $(WORKLOAD)

build-dummy: ## Same as make build WORKLOAD=dummy
	@$(MAKE) --no-print-directory build WORKLOAD=dummy

smoke: venv build-dummy ## Run the three smoke Pods through the measurement layer; check Prometheus
	@cluster/smoke.sh

host-spec: ## Write host/cluster description as JSON to $(OUT)
	@cluster/host-spec.sh $(OUT)

run: venv ## Run a workload through the engine (WORKLOAD=name STRATEGY=na|vpa|predictive [INPUT='glob'] [PARAMS="engine.max_attempts=1 na.memory=3Gi"])
	@cluster/run.sh "$(WORKLOAD)" "$(STRATEGY)" '$(INPUT)' '$(PARAMS)'

dataset: venv ## Build the dataset of finished runs (RUN=<id> or RUNS="<id> <id>" [OUT=name])
	@runs="$(RUNS) $(RUN)"; \
	test -n "$${runs// /}" || { echo "usage: make dataset RUN=<run-id> | RUNS=\"<id> <id>\" [OUT=name]" >&2; exit 2; }; \
	args=(); for r in $$runs; do args+=(--run "$$r"); done; \
	$(if $(filter command line,$(origin OUT)),args+=(--out "$(OUT)");) \
	$(PY) -m scaler dataset "$${args[@]}"

runs: ## List the runs under runs/
	@python3 cluster/list_runs.py

$(VENV_ML)/.installed: ml/requirements.lock
	python3 -m venv $(VENV_ML)
	$(VENV_ML)/bin/python -m pip install --quiet -r ml/requirements.lock
	@touch $@

ml: $(VENV_ML)/.installed ## Evaluate and refit the memory models (rewrites ml/results, ml/models, figures)
	$(VENV_ML)/bin/python ml/evaluate.py
	$(VENV_ML)/bin/python ml/save_model.py

viewer: venv ## Build docs/viewer/index.html: one offline page comparing runs (reads runs/ and ml/results/)
	$(PY) tools/build_viewer.py

prometheus: ## Port-forward Prometheus to localhost (foreground)
	@cluster/port-forward-prometheus.sh

grafana: ## Port-forward Grafana to localhost (foreground)
	@cluster/port-forward-grafana.sh

test: venv ## Run unit tests
	$(PY) -m pytest

lint: venv ## Run ruff
	$(PY) -m ruff check .
