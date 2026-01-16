# Define common paths
SCRIPT_PATH="./oem.py"
DATA_PATH="./data"
URL="XXXX"

# Execute command with monitoring
run_with_monitor() {
    local cmd="$1"
    eval "$cmd" &
    PID=$!
    wait $PID
}

# script is to run as bash ./script.sh block_number

i=$1

echo >&2 "Starting processing for block ${i}"
# Define block path
BLOCK_PATH="test/${i}"

# Using set -e to exit on any error within the loop
(
    set -e

    echo >&2 "Downloading block ${i}..."
    run_with_monitor "python3 ${SCRIPT_PATH} download --path ${BLOCK_PATH} --block-number ${i} --number-of-blocks 1 -p ${DATA_PATH} --url ${URL}"

    echo >&2 "Preprocessing block ${i}..."
    run_with_monitor "python3 ${SCRIPT_PATH} preprocess ${BLOCK_PATH} -p ${DATA_PATH} --url ${URL}"

    echo >&2 "Generating orders for block ${i}..."
    run_with_monitor "python3 ${SCRIPT_PATH} ordgen ${BLOCK_PATH} -n 300 -p ${DATA_PATH} --url ${URL}"

    echo >&2 "Executing block ${i}..."
    run_with_monitor "timeout 12h python3 ${SCRIPT_PATH} exec ${BLOCK_PATH} -p ${DATA_PATH} --url ${URL} --anvil --cache"

    echo >&2 "Aggregating block ${i}..."
    run_with_monitor "python3 ${SCRIPT_PATH} aggregate ${BLOCK_PATH} -p ${DATA_PATH} --url ${URL}"

    echo >&2 "Successfully completed all operations for block ${BLOCK_PATH}"
) || {
    echo >&2 "Error processing block ${BLOCK_PATH}, skipping to next block"
    continue
}
