.PHONY: all setup run test clean

all: setup test

setup:
	python3 -m venv .venv
	.venv/bin/python -m pip install --upgrade pip
	.venv/bin/pip install -r requirements.txt

run:
	.venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000 --reload

test:
	python3 -m py_compile main.py

clean:
	rm -rf __pycache__ .pytest_cache
