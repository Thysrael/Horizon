# Use Python 3.11 slim image
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install uv for faster dependency management
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copy project files
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY data ./data
COPY profiles ./profiles
COPY .env.example .env.example

# Install optional extras from a comma-separated list, e.g. "trafilatura,openbb".
ARG EXTRAS=""
RUN set -eu; \
    set --; \
    if [ -n "$EXTRAS" ]; then \
        case "$EXTRAS" in ,*|*,|*,,*) echo "Invalid EXTRAS list: $EXTRAS" >&2; exit 2 ;; esac; \
        old_ifs=$IFS; IFS=,; \
        for extra in $EXTRAS; do \
            case "$extra" in [._-]*|*[._-]|*[!A-Za-z0-9._-]*) echo "Invalid extra: $extra" >&2; exit 2 ;; esac; \
            set -- "$@" --extra "$extra"; \
        done; \
        IFS=$old_ifs; \
    fi; \
    uv sync --frozen --no-dev "$@"

# Normalize private checkout modes and remove write access to shared uv files.
RUN chmod -R a+rX,go-w src profiles data pyproject.toml uv.lock README.md .env.example \
    && find .venv -type f -perm /022 -exec chmod go-w {} +

# Match private Linux bind mounts without granting write access to the application.
ARG HORIZON_UID=10001
ARG HORIZON_GID=10001
RUN set -eu; \
    for id in "$HORIZON_UID" "$HORIZON_GID"; do \
        case "$id" in ''|0*|*[!0-9]*) echo "HORIZON_UID and HORIZON_GID must be positive decimal integers without leading zeros" >&2; exit 2 ;; esac; \
    done; \
    groupadd --gid "$HORIZON_GID" horizon; \
    useradd --no-log-init --create-home --uid "$HORIZON_UID" --gid horizon horizon; \
    chmod 0700 /home/horizon; \
    install -d -m 0750 -o horizon -g horizon /app/data /app/docs/_posts

# Create volume mount points
VOLUME ["/app/data"]

# Use the environment installed at build time, including any optional extras.
ENV PYTHONUNBUFFERED=1 UV_NO_SYNC=1
USER horizon

# Run the application
ENTRYPOINT ["uv", "run", "horizon"]
CMD []
