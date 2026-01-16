#!/bin/bash

# Check if correct number of arguments are provided
if [ "$#" -ne 2 ]; then
    echo "Usage: ./run.sh <file_a> <file_b>"
    echo "Example: ./run.sh path/to/a.txt path/to/b.txt"
    exit 1
fi

# Get the absolute paths of the input files
FILE_A=$(realpath "$1")
FILE_B=$(realpath "$2")

# Get the file names
FILE_A_NAME=$(basename "$FILE_A")
FILE_B_NAME=$(basename "$FILE_B")

# Get the directories containing the files
DIR_A=$(dirname "$FILE_A")
DIR_B=$(dirname "$FILE_B")

# Check if files exist
if [ ! -f "$FILE_A" ]; then
    echo "Error: File $1 does not exist"
    exit 1
fi

if [ ! -f "$FILE_B" ]; then
    echo "Error: File $2 does not exist"
    exit 1
fi

# if name ends with .csv, we need to gzip it
if [[ $FILE_A_NAME == *.csv ]]; then
    echo "Compressing $FILE_A_NAME..."
    gzip -c "$FILE_A" > "$DIR_A/$FILE_A_NAME.gz"
    FILE_A_NAME="$FILE_A_NAME.gz"
    FILE_A="$DIR_A/$FILE_A_NAME"
fi

if [[ $FILE_B_NAME == *.csv ]]; then
    echo "Compressing $FILE_B_NAME..."
    gzip -c "$FILE_B" > "$DIR_B/$FILE_B_NAME.gz"
    FILE_B_NAME="$FILE_B_NAME.gz"
    FILE_B="$DIR_B/$FILE_B_NAME"
fi


# Run the Docker container
echo "Running solver with $FILE_A_NAME and $FILE_B_NAME..."
docker run --rm \
    -v "$DIR_A:/app/data/a" \
    -v "$DIR_B:/app/data/b" \
    solver-image "$FILE_A_NAME" "$FILE_B_NAME"