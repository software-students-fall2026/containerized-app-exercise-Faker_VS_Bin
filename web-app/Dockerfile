FROM python:3.10-slim-bookworm AS dependencies

ENV PIPENV_VENV_IN_PROJECT=1

WORKDIR /app

COPY Pipfile Pipfile.lock ./
RUN python -m pip install --no-cache-dir pipenv==2024.4.1 \
    && pipenv verify \
    && pipenv sync

FROM dependencies AS test

RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && pipenv sync --dev \
    && pipenv run python -m playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*

COPY app.py auth.py receipt_api.py receipt_model.py pyproject.toml ./
COPY templates/ ./templates/
COPY static/ ./static/
COPY tests/ ./tests/

CMD ["pipenv", "run", "python", "-m", "pytest"]

FROM python:3.10-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:${PATH}"

WORKDIR /app

COPY --from=dependencies /app/.venv /app/.venv
COPY app.py auth.py receipt_api.py receipt_model.py ./
COPY templates/ ./templates/
COPY static/ ./static/

USER 10001:10001

EXPOSE 5000

STOPSIGNAL SIGINT

CMD ["python", "-m", "flask", "--app", "app", "--no-debug", "run", "--host", "0.0.0.0", "--port", "5000"]
