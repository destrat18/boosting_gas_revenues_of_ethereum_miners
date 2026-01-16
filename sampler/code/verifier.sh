# Set Node.js memory limit to 32GB
export NODE_OPTIONS="--max-old-space-size=32192"

# Define common paths
PIXIU_PATH="/workspaces/oem"
SCRIPT_PATH="${PIXIU_PATH}/code/oem.py"
DATA_PATH="${PIXIU_PATH}/data"


# Execute command with monitoring
run_with_monitor() {
    local cmd="$1"
    eval "$cmd" &
    PID=$!
    wait $PID
}

# script is to run as bash ./script.sh block_numer

i=$1

echo >&2 "Starting processing for block ${i}"
# Define block path
BLOCK_PATH="notrace/ord-200/${i}"

# Using set -e to exit on any error within the loop
(
    set -e

    echo >&2 "Downloading block ${i}..."
    run_with_monitor "python ${SCRIPT_PATH} download --path ${BLOCK_PATH} --block-number ${i} --number-of-blocks 1 -p ${DATA_PATH}"

    echo >&2 "Preprocessing block ${i}..."
    run_with_monitor "python ${SCRIPT_PATH} preprocess ${BLOCK_PATH} -p ${DATA_PATH} --no-tracer"

    # echo >&2 "Generating orders for block ${i}..."
    # run_with_monitor "python ${SCRIPT_PATH} ordgen ${BLOCK_PATH} -n 200 -p ${DATA_PATH} --no-tracer"

    # echo >&2 "Executing block ${i}..."
    # run_with_monitor "timeout 12h python ${SCRIPT_PATH} exec ${BLOCK_PATH} -hhp 1401-1402 -p ${DATA_PATH} --no-tracer"

    # echo >&2 "Aggregating block ${i}..."
    # run_with_monitor "python ${SCRIPT_PATH} aggregate ${BLOCK_PATH} -hhp 1303-1313 -p ${DATA_PATH} --no-tracer"

    # echo >&2 "Detecting dependencies for block ${i}..."
    # run_with_monitor "python ${SCRIPT_PATH} detect_dependencies ${BLOCK_PATH} -hhp 1303-1313 -p ${DATA_PATH} --no-tracer"

    # echo >&2 "Generating permutation tables for block ${i}..."
    # run_with_monitor "python ${SCRIPT_PATH} generate_permutation_tables ${BLOCK_PATH} -hhp 1303-1313 -p ${DATA_PATH}"

    # echo >&2 "Solving for fees optimization..."
    # run_with_monitor "python ${SCRIPT_PATH} solve ${BLOCK_PATH} --objective total-fees -hhp 1303-1313 -p ${DATA_PATH}"
    # run_with_monitor "python ${SCRIPT_PATH} postverify ${BLOCK_PATH} --objective total-fees -hhp 1303-1313 -p ${DATA_PATH} --no-tracer"

    # echo >&2 "Solving for gas optimization..."
    # run_with_monitor "python ${SCRIPT_PATH} solve ${BLOCK_PATH} --objective total-gas -hhp 1303-1313 -p ${DATA_PATH}"
    # run_with_monitor "python ${SCRIPT_PATH} postverify ${BLOCK_PATH} --objective total-gas -hhp 1303-1313 -p ${DATA_PATH} --no-tracer"

    # echo >&2 "Solving for miner revenue optimization..."
    # run_with_monitor "python ${SCRIPT_PATH} solve ${BLOCK_PATH} --objective miner-revenue -hhp 1303-1313 -p ${DATA_PATH}"
    # run_with_monitor "python ${SCRIPT_PATH} postverify ${BLOCK_PATH} --objective miner-revenue -hhp 1401-1406 -p ${DATA_PATH} --no-tracer"

    echo >&2 "Successfully completed all operations for block ${BLOCK_PATH}"
) || {
    echo >&2 "Error processing block ${BLOCK_PATH}, skipping to next block"
    continue
}
