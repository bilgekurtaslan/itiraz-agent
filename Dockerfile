FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY data ./data
# Editable, so the policy documents in /app/data are found next to the source.
RUN pip install --no-cache-dir -e ".[openai,anthropic,postgres]" \
 && useradd --create-home app && mkdir -p /app/var && chown app /app/var
USER app
ENV ITIRAZ_HOST=0.0.0.0 ITIRAZ_MCP_HOST=0.0.0.0
EXPOSE 8000
CMD ["itiraz-api"]
