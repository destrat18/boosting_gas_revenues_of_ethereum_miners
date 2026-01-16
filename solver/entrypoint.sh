#!/bin/bash

# Check if two arguments are provided
if [ "$#" -ne 2 ]; then
    echo "Usage: docker run solver-image file_a.txt file_b.txt"
    echo "Note: First file should be in /app/data/a/ and second file in /app/data/b/"
    exit 1
fi

# Extract just the filenames (in case paths were provided)
FILE_A=$(basename "$1")
FILE_B=$(basename "$2")

# Run the solver with the provided arguments
# python /app/solve.py "/app/data/a/$FILE_A" "/app/data/b/$FILE_B"

/app/solver/target/release/solver  "/app/data/a/$FILE_A" "/app/data/b/$FILE_B"
