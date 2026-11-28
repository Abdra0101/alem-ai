# Adal Baspana
#   make predict         запуск в чистом Docker-контейнере (требование 1 раздела 7 ТЗ)
#   make predict-local   то же без Docker (нужен `make install`)
#   make demo            прогон на синтетических контрольных случаях Приложения A
# Свои файлы: make predict LISTINGS=... REGISTRY=... PRICES=... OUT=...

ifeq ($(IN_DOCKER),1)
PY       ?= python
else
PY       ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
endif
LISTINGS ?= data/listings_val.jsonl
REGISTRY ?= data/registry.csv
PRICES   ?= data/market_prices.csv
OUT      ?= predictions_val.jsonl
MODE     ?= hybrid
WORKERS  ?= 8
IMAGE    ?= adal-baspana
ENV_FILE := $(if $(wildcard .env),--env-file .env,)

.PHONY: help install predict predict-local docker-build demo baseline metrics validate report \
        prices schemas test ui clean

help:
	@grep -E '^#   ' Makefile | sed 's/^#   //'

install:
	python3 -m venv .venv
	.venv/bin/pip install -q -e '.[dev]'

ifeq ($(IN_DOCKER),1)
predict: predict-local
else
predict: docker-build
	docker run --rm $(ENV_FILE) -v "$(CURDIR)":/work -w /work $(IMAGE) \
		make predict-local LISTINGS=$(LISTINGS) REGISTRY=$(REGISTRY) PRICES=$(PRICES) OUT=$(OUT) MODE=$(MODE)
endif

docker-build:
	docker build -q -t $(IMAGE) .

predict-local:
	@test -f "$(LISTINGS)" || (echo "Нет файла $(LISTINGS). Для пробного прогона: make demo" && exit 2)
	$(PY) -m adal.cli check --listings $(LISTINGS) --registry $(REGISTRY) --prices $(PRICES) \
		--out $(OUT) --mode $(MODE) --workers $(WORKERS)
	$(PY) -m adal.cli validate --listings $(LISTINGS) --predictions $(OUT)

demo:
	$(MAKE) predict-local LISTINGS=data/demo/listings.jsonl REGISTRY=data/demo/registry.csv \
		PRICES=data/demo/market_prices.csv OUT=out/demo_predictions.jsonl MODE=rules
	$(PY) -m adal.cli metrics --listings data/demo/listings.jsonl --predictions out/demo_predictions.jsonl \
		--out-md out/demo_metrics.md
	$(PY) -m adal.cli report --listings data/demo/listings.jsonl --predictions out/demo_predictions.jsonl \
		--out out/demo_report.xlsx

# базовый вариант на ключевых словах на той же выборке (раздел 9 ТЗ)
baseline:
	$(PY) -m adal.cli check --listings $(LISTINGS) --registry $(REGISTRY) --prices $(PRICES) \
		--out out/baseline_predictions.jsonl --mode baseline
	$(PY) -m adal.cli metrics --listings $(LISTINGS) --predictions out/baseline_predictions.jsonl \
		--out-json out/metrics_baseline.json --out-md out/metrics_baseline.md

metrics:
	$(PY) -m adal.cli metrics --listings $(LISTINGS) --predictions $(OUT) \
		--out-json out/metrics.json --out-md out/metrics.md

validate:
	$(PY) -m adal.cli validate --listings $(LISTINGS) --predictions $(OUT)

report:
	$(PY) -m adal.cli report --listings $(LISTINGS) --predictions $(OUT) --out out/report.xlsx

# медианы цены за м² из собранных объявлений (train + val)
prices:
	$(PY) -m adal.cli build-prices --listings data/listings_train.jsonl data/listings_val.jsonl --out $(PRICES)

schemas:
	$(PY) -m adal.cli schemas --out schemas

test:
	$(PY) -m pytest -q

ui:
	$(PY) -m streamlit run app/streamlit_app.py

clean:
	rm -rf out .pytest_cache build *.egg-info
