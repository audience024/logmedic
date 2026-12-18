FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY examples ./examples
RUN pip install --no-cache-dir .
EXPOSE 8000
# Demo backend by default; set LOGMEDIC_API_* env vars for a model endpoint.
CMD ["logmedic", "serve", "--host", "0.0.0.0", "--port", "8000"]
