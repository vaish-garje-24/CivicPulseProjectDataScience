PY ?= python

.PHONY: help data ingest validate build rebuild report notes findings dashboard test

help:
	@echo "make rebuild    - rebuild the whole warehouse from data/raw with one command"
	@echo "make ingest     - load every monthly file not yet loaded (safe to repeat)"
	@echo "make build      - SQL tables + frozen regulator returns"
	@echo "make report     - run log, rows set aside, return drift"
	@echo "make notes      - run logs + data quality note (data/out)"
	@echo "make findings   - findings report for management (data/out/findings)"
	@echo "make dashboard  - open the Streamlit dashboard"
	@echo "make test       - run the tests"
	@echo "make data       - sample data for testing only (real files go in data/raw)"

data:
	$(PY) -m pipeline.cli generate

ingest:
	$(PY) -m pipeline.cli ingest-all

validate: report

build:
	$(PY) -m pipeline.cli build

rebuild:
	$(PY) -m pipeline.cli rebuild

report:
	$(PY) -m pipeline.cli report

notes:
	$(PY) -m pipeline.cli notes

findings:
	$(PY) -m pipeline.cli findings

dashboard:
	$(PY) -m streamlit run dashboard/app.py

test:
	$(PY) -m pytest -q
