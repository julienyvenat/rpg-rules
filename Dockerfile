FROM python:3.10-slim AS builder
WORKDIR /build
COPY pyproject.toml README.md ./
COPY rpg_rules ./rpg_rules
RUN pip wheel --no-deps --wheel-dir /wheels .

FROM python:3.10-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY --from=builder /wheels /wheels
# rpg-kit: vendored wheel pinned by sha256, installed by exact path (never resolved by name).
COPY vendor/rpg_kit-0.1.1-py3-none-any.whl /vendor/
RUN echo "1cba45d139ae7a4abb571dd66b20755260de1303f5260f0f0e3c799684e835b1  /vendor/rpg_kit-0.1.1-py3-none-any.whl" | sha256sum -c - \
    && pip install /wheels/*.whl \
    && pip install --no-index --no-deps --force-reinstall /vendor/rpg_kit-0.1.1-py3-none-any.whl \
    && rm -rf /wheels /vendor && useradd --create-home --uid 10001 rules \
    && install -d -m 0700 -o rules -g rules /var/lib/rpg-rules
ENV RULES_STATE_DIR=/var/lib/rpg-rules
COPY data ./data
USER rules
EXPOSE 8000
ARG RPG_VERSION=
ENV RPG_VERSION=$RPG_VERSION
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/editions', timeout=4)" || exit 1
CMD ["python", "-m", "rpg_rules.cli", "serve", "--host", "0.0.0.0", "--port", "8000", "--data", "/app/data", "--db", "/tmp/rules.sqlite"]
