import pandas as pd
import ast
import argparse
import os
from multiprocessing import Pool
from tqdm import tqdm



default_filtered_opcodes = ["STOP", "ADD", "MUL", "SUB", "DIV", "SDIV", "MOD", "SMOD", \
                            "ADDMOD", "MULMOD", "EXP", "SIGNEXTEND", "LT", \
                            "GT", "SLT", "SGT", "EQ", "ISZERO", "AND", "OR", "XOR", \
                            "NOT", "BYTE", "SHL", "SHR", "SAR", "POP", "PC", "MSIZE", \
                            "GAS", "PUSH0", "PUSH1", "PUSH2", "PUSH3", "PUSH4", "PUSH5", \
                            "PUSH6", "PUSH7", "PUSH8", "PUSH9", "PUSH10", "PUSH11", "PUSH12", \
                            "PUSH13", "PUSH14", "PUSH15", "PUSH16", "PUSH17", "PUSH18", "PUSH19", \
                            "PUSH20", "PUSH21", "PUSH22", "PUSH23", "PUSH24", "PUSH25", "PUSH26", \
                            "PUSH27", "PUSH28", "PUSH29", "PUSH30", "PUSH31", "PUSH32", "DUP1", \
                            "DUP2", "DUP3", "DUP4", "DUP5", "DUP6", "DUP7", "DUP8", "DUP9", "DUP10", \
                            "DUP11", "DUP12", "DUP13", "DUP14", "DUP15", "DUP16", "SWAP1", "SWAP2", \
                            "SWAP3", "SWAP4", "SWAP5", "SWAP6", "SWAP7", "SWAP8", "SWAP9", "SWAP10", \
                            "SWAP11", "SWAP12", "SWAP13", "SWAP14", "SWAP15", "SWAP16", "LOG0", "LOG1", \
                            "LOG2", "LOG3", "LOG4", "JUMP", "JUMPI", "PC", "MSIZE", "GAS", "JUMPDEST"
                            ]

def clean_trace(trace, filtered_opcodes=default_filtered_opcodes):
    trace_list = ast.literal_eval(trace)
    
    # Filter out entries with the specified opcodes
    cleaned_trace = [
        entry for entry in trace_list 
        if entry['op'] not in filtered_opcodes
    ]
    
    # Convert the cleaned trace back to string
    return str(cleaned_trace)

def process_csv(file_path):
    # Read the CSV file
    df = pd.read_csv(file_path)
    
    # Apply the clean_trace function to the trace column
    df['trace'] = df['trace'].apply(clean_trace)
    
    # Write the DataFrame back to the CSV file in place
    df.to_csv(file_path, index=False)


# some GPT code
def find_csv_files(directory):
    csv_files = []
    for root, _, files in os.walk(directory):
        for file in files:
            if file.endswith('exec.csv'):
                csv_files.append(os.path.join(root, file))
    return csv_files

def process_files_in_parallel(file_list):
    with Pool(5) as pool:
        list(tqdm(pool.imap(process_csv, file_list), total=len(file_list)))

def main(directory):
    csv_files = find_csv_files(directory)
    process_files_in_parallel(csv_files)



if __name__ == "__main__":
    # parse the arguments
    parser = argparse.ArgumentParser()

    # path to a folder containing the CSV files
    parser.add_argument("--path", type=str, required=True, help="Path to the folder containing the CSV files")

    # create a list of csv files ending with exec.csv
    args = parser.parse_args()

    main(args.path)



    # files = [f for f in os.listdir(args.path) if f.endswith('exec.csv')]

    # # process each file
    # for i, file in enumerate(files):
    #     print(f"Processing {i+1}/{len(files)}")
    #     process_csv(os.path.join(args.path, file))
