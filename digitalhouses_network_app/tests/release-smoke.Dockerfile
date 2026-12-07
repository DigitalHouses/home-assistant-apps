ARG DH_SMOKE_RUN
RUN --network=none test -n "$DH_SMOKE_RUN" && test -x /run.sh && test -x /usr/local/bin/dh-network
