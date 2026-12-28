# Spike only: the Dagster images with the Docker run launcher added. Built
# locally by e2e.sh, never published. --target daemon or worker. The wheels
# come from the build context `wheels` (downloaded by e2e.sh); pip checks them
# against the hashes in launcher-requirements.txt.
FROM morrow-glow-dagster:local AS daemon
USER 0
COPY spikes/e2-run-launcher/launcher-requirements.txt /tmp/launcher-requirements.txt
RUN --mount=from=wheels,target=/wheels python3 -m pip install --no-index --find-links /wheels --no-deps \
      --require-hashes --only-binary=:all: --target /opt/morrow-glow/site -r /tmp/launcher-requirements.txt && rm /tmp/launcher-requirements.txt

FROM morrow-glow-pipeline:local AS worker
USER 0
COPY spikes/e2-run-launcher/launcher-requirements.txt /tmp/launcher-requirements.txt
RUN --mount=from=wheels,target=/wheels python3 -m pip install --no-index --find-links /wheels --no-deps \
      --require-hashes --only-binary=:all: --target /opt/morrow-glow/site -r /tmp/launcher-requirements.txt && rm /tmp/launcher-requirements.txt
