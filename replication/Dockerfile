# Build from the authors' existing image; do not edit their Dockerfile.
ARG TYPECARE_BASE=typecare
FROM ${TYPECARE_BASE}

# Use the same parser source and missing dependency versions as the local pilot.
RUN git -C /home/TypeT5 checkout d8ff8638f4d00f03042db5780a8d4fa09a72916d && \
    . /home/.cargo/env && \
    python -m pip install --no-cache-dir libcst==0.4.2 pyright==1.1.414 && \
    python -m pip install --no-deps -e /home/TypeT5 && \
    pyright --version

# The real TypeT5 normalizer imports a tokenizer at startup. Cache the same
# small resources as the experiments; table replay can then run without network.
COPY cache_tokenizer.py /tmp/typecare-cache-tokenizer.py
RUN python /tmp/typecare-cache-tokenizer.py && \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python -c "from typet5.type_check import parse_type_str; assert str(parse_type_str('str').normalized()) == 'str'"

WORKDIR /home/TypeCare
CMD ["sleep", "infinity"]
