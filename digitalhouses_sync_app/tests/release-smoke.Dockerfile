ARG DH_SMOKE_RUN
RUN --network=none test -n "$DH_SMOKE_RUN" && test -x /run.sh && PYTHONPATH=/app python3 -B -c "import app; assert app.create_mqtt_client() is not None"
