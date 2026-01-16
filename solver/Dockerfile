# Use Python as the base image
FROM --platform=linux/amd64 ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive


# install dependencies
# Install basic dependencies
RUN apt-get update && apt-get install -y \
    build-essential \
    cmake \
    git \
    curl \
    libgmp-dev \
    zlib1g-dev \
    libreadline-dev \
    libncurses5-dev \
    python3 \
    python3-pip \
    python3-dev \
    libclang-dev \
    pkg-config \
    libmetis-dev \
    sudo \
    vim \
    wget \
    coinor-libcbc-dev \
    coinor-libcoinutils-dev \
    coinor-libosi-dev \
    coinor-libclp-dev \
    libboost-dev \
    libboost-program-options-dev \
    libboost-serialization-dev \
    libblas-dev \
    liblapack-dev \
    libopenblas-dev \
    libtbb-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*


# Switch to the non-root user
WORKDIR /app

RUN curl --proto '=https' --tlsv1.2 -sSf XXXX | sh -s -- -y \
    && . $HOME/.cargo/env \
    && rustup install nightly \
    && rustup default nightly \
    && rustup component add rustfmt clippy rust-src --toolchain nightly 

# add cargo to the path
ENV PATH="/root/.cargo/bin:${PATH}"

ENV RUST_BACKTRACE=full

# Set up environment variables
ENV LIBCLANG_PATH="/usr/lib/x86_64-linux-gnu"
ENV CFLAGS="-march=x86-64 -mtune=generic"
ENV CXXFLAGS="-march=x86-64 -mtune=generic"


# clone dependencies
WORKDIR /app/
RUN git clone XXXX
WORKDIR /app/good_lp
RUN git reset --hard 0613b97bb9bf795fcc27ffa2a6c314f0a28d749f


# Copy solver folder
COPY solver /app/solver

WORKDIR /app/solver
RUN cargo build --release


# Create directories for input files
RUN mkdir -p /app/data/a /app/data/b

# Create an entrypoint script
COPY entrypoint.sh /app/
RUN chmod +x /app/entrypoint.sh


RUN apt-get update && apt-get install -y \
    libblas-dev \
    liblapack-dev \
    gfortran \
    libgfortran5 \
    libcliquer-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# get XXXX
WORKDIR /app/
RUN wget XXXX
RUN apt-get install -y ./SCIPOptSuite-9.2.1-Linux-ubuntu24.deb
RUN rm SCIPOptSuite-9.2.1-Linux-ubuntu24.deb


# Set the entrypoint
ENTRYPOINT ["/app/entrypoint.sh"]

# to build the docker: 
# docker build -t solver-image .

# to run the docker:
# docker run -it --rm -v $(pwd)/test/:/app/data/a/ --entrypoint bash solver-image