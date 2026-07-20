# Configuration directory

`monitoring.example.yaml` is the version-controlled operational-policy example loaded and validated by `infra_monitor.config`.

Copy and adjust it for a deployment, but keep database credentials, Flask secrets, and other sensitive values in environment variables outside version control. Validate changes with `infra-monitor-config` before starting an application process.
