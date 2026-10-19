CONFIG ?= config/zone.yaml

.PHONY: ingest test clean-interim

ingest:
	python -m src.ingest.run_ingest --config $(CONFIG)

test:
	python -m pytest -q tests

clean-interim:
	rm -rf data/interim/*
