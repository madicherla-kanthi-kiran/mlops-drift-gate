# Security

- The HTTP API has no authentication, TLS or rate limiting. Bind it
  to localhost or place it behind a gateway that provides those.
  Request bodies are capped at 5 MB.
- The registry file contains model metadata and metrics only. Do not
  store secrets in params or tags; artifact URIs should not embed
  credentials.
- CSV and JSON inputs are parsed as data only; nothing in them is
  executed.
