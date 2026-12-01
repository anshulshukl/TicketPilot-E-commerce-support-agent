FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY ticketpilot ./ticketpilot
COPY api ./api
COPY ui ./ui
COPY .streamlit ./.streamlit
COPY evals ./evals
COPY policies ./policies
COPY scripts ./scripts

RUN pip install --upgrade pip && pip install .

EXPOSE 8000 8501

CMD ["python", "-m", "scripts.start"]
