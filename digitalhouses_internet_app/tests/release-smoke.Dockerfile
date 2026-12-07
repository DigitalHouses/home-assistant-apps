ARG DH_SMOKE_RUN
RUN --network=none test -n "$DH_SMOKE_RUN" && test -x /run.sh && /usr/local/bin/speedtest --version && PYTHONPATH=/app python3 -B -c "from app import InternetApp; from discovery import build_discovery_payload; assert build_discovery_payload('1.0.0')"
