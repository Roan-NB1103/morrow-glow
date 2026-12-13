# age for the spike: run.sh builds age and age-keygen 1.4.0 with `go install`
# (module proxy, checked against the Go checksum database, toolchain go1.27.5)
# into this build context. The image carries only the two static binaries.
FROM scratch
COPY age age-keygen /usr/local/bin/
USER 65534:65534
