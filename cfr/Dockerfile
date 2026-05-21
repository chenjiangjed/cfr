FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    linux-perf \
    perl \
    git \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN git clone --depth 1 https://github.com/brendangregg/FlameGraph.git /opt/flamegraph \
    && rm -rf /opt/flamegraph/.git

WORKDIR /opt/cfr

COPY scripts/cfr-entrypoint.sh /usr/local/bin/cfr-entrypoint.sh
RUN chmod +x /usr/local/bin/cfr-entrypoint.sh

COPY . /opt/cfr

RUN pip install --no-cache-dir -e .

VOLUME ["/data"]

ENTRYPOINT ["/usr/local/bin/cfr-entrypoint.sh", "python", "-m", "cfr.cli"]
CMD ["start"]
