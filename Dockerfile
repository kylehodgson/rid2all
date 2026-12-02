FROM python:3.13-slim

# pymavlink pulls no compiled deps; nothing else needed at runtime.
COPY pyproject.toml README.md LICENSE /src/
COPY rid2all /src/rid2all
RUN pip install --no-cache-dir /src && rm -rf /src

# Runs as root inside the container, like the other sdr-enthusiasts ADS-B
# containers: the compose service grants the radio with device_cgroup_rules
# + a /dev mount (survives hot-plug), so no host uid/gid has to be looked up.
# Configuration is environment variables only -- see rid2all.env.example.
STOPSIGNAL SIGTERM
ENTRYPOINT ["/usr/local/bin/rid2all"]
