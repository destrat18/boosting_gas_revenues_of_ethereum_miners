FROM ubuntu:latest

# Create user with specific UID
RUN useradd -u 31772 -m pixiu

# Base system dependencies
RUN apt-get update && \
    apt-get install -y curl software-properties-common sudo && \
    rm -rf /var/lib/apt/lists/*

# Base system dependencies and build tools
RUN apt-get update && \
    apt-get install -y curl software-properties-common sudo build-essential && \
    rm -rf /var/lib/apt/lists/*

# Python dependencies
RUN add-apt-repository ppa:deadsnakes/ppa && \
    apt-get update && \
    apt-get install -y python3.10 python3.10-venv python3.10-dev python3-pip python3-setuptools && \
    rm -rf /var/lib/apt/lists/*

# Build tools and additional dependencies
RUN apt-get update && \
    apt-get install -y build-essential git graphviz graphviz-dev && \
    rm -rf /var/lib/apt/lists/*

# Install Node.js and npm
RUN curl -fsSL XXXX | bash -
RUN apt-get install -y nodejs
RUN npm install -g npm@latest
RUN npm install -g yarn


RUN usermod -aG sudo pixiu && \
    echo "pixiu ALL=(ALL) NOPASSWD:ALL" >> /etc/sudoers

# Configure sudo for pixiu
# Configure sudo and permissions for pixiu
RUN mkdir -p /home/pixiu/app/node_modules
RUN mkdir -p /home/pixiu/app/tracer-clone/hardhat-tracer/node_modules
RUN mkdir -p /home/pixiu/.config/yarn



RUN mkdir -p /home/pixiu/.npm
RUN mkdir -p /home/pixiu/.config
RUN mkdir -p /home/pixiu/.cache
RUN mkdir -p /home/pixiu/.local
RUN mkdir -p /home/pixiu/app/logs
RUN touch /home/pixiu/app/emoe.log
RUN chown -R pixiu:pixiu /home/pixiu/.npm
RUN chown -R pixiu:pixiu /home/pixiu/.config
RUN chown -R pixiu:pixiu /home/pixiu/.cache
RUN chown -R pixiu:pixiu /home/pixiu/.local
RUN chown -R pixiu:pixiu /home/pixiu/app
RUN chmod -R 775 /home/pixiu 
RUN chmod -R 2775 /home/pixiu/app/node_modules
RUN chmod -R 2775 /home/pixiu/.config/yarn


# Set npm global directory to user's home
ENV NPM_CONFIG_PREFIX=/home/pixiu/.npm-global
RUN mkdir -p /home/pixiu/.npm-global && \
    chown -R pixiu:pixiu /home/pixiu/.npm-global

# Switch to pixiu
USER pixiu
WORKDIR /home/pixiu/app

# Copy project files
# COPY --chown=pixiu:pixiu . .
COPY --chown=pixiu:pixiu ./requirements.txt ./requirements.txt
# COPY --chown=pixiu:pixiu ./tracer-clone ./tracer-clone
# COPY --chown=pixiu:pixiu ./hardhat.config.js ./hardhat.config.js
COPY --chown=pixiu:pixiu ./code/bin/ ./code/bin/

# Compile the C++ file with -O3 optimization and move to PATH
RUN g++ -std=c++11 -O3 ./code/bin/find_all_conflicting.cpp -o find_all_conflicting && \
    sudo mv find_all_conflicting /usr/local/bin/ && \
    sudo chmod +x /usr/local/bin/find_all_conflicting

# Create and activate virtual environment with Python 3.10
RUN python3.10 -m venv /home/pixiu/venv
ENV PATH="/home/pixiu/venv/bin:$PATH"

# Upgrade pip and install wheel
RUN pip3 install --upgrade pip setuptools wheel

RUN sudo apt-get install python3.12-dev
# Install requirements
RUN pip3 install --no-cache-dir -r requirements.txt

# Install Hardhat
RUN sudo npm install --save-dev hardhat

# # Install and build tracer-clone
# WORKDIR /home/pixiu/app/tracer-clone/hardhat-tracer
# RUN chmod +x fire.sh && ./fire.sh

# Return to app directory
WORKDIR /home/pixiu/app

# RUN yarn link "hardhat-tracer"

# Set environment variables
ENV PATH="/usr/local/bin:${PATH}"
ENV HOME="/home/pixiu"


RUN sudo apt-get update && \
    sudo apt-get install -y build-essential git graphviz graphviz-dev coreutils psmisc && \
    sudo rm -rf /var/lib/apt/lists/*


# Install Anvil
ENV SHELL=/bin/bash
ENV PATH="/home/pixiu/.foundry/bin:${PATH}"
RUN cd /home/pixiu && \
 curl -L XXXX | bash
RUN foundryup
