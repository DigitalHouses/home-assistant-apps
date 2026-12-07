ARG DH_SMOKE_RUN
RUN --network=none test -n "$DH_SMOKE_RUN" && test -x /run.sh && PYTHONPATH=/app python3 -B -c "from app import BackblazeMonitorApp; from discovery import build_discovery_payload; assert build_discovery_payload('1.0.0')"
