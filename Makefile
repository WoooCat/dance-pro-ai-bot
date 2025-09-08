fmt:
	ruff --fix .
	black .

lint:
	ruff .
	black --check .
	mypy app || true

test:
	pytest -q || true
