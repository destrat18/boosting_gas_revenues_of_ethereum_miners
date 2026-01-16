from typing import List
import os
import pandas as pd
import logging
import argparse
# for working with path 
from pathlib import Path


IMPORTANT_COLUNMS = ["blockNumber", "realHash", "cumulativeGasUsed", "gasUsed", "effectiveGasPrice", "from", "to", "transactionHash", "unique_identifier"]

def read_executions(path_to_exec_folder):
    """
    reads *_exec.csv files from path_to_exec_folder
    returns a list of dataframes
    """
    list_of_dfs = []
    logging.log(logging.INFO, f"overall numebr of files in the folder: {len(os.listdir(path_to_exec_folder))}")
    for i, file in enumerate(os.listdir(path_to_exec_folder)):
        logging.log(logging.INFO, f"processing file {i+1}/{len(os.listdir(path_to_exec_folder))}")
        if file.endswith("_exec.csv"):
            # extract the unique identifier 
            # the file name is in the format: tx_pool_{block_idx}_allContracts_{unique_identifier}_exec.csv
            unique_identifier = file.split("_")[4]
            new_df = pd.read_csv(os.path.join(path_to_exec_folder, file))

            # print the first 5 rows of the dataframe
            # logging.log(logging.INFO, new_df.head())
            # log hashes 
            logging.log(logging.INFO, new_df["realHash"].tolist())

            # remove all columns that are not in IMPORTANT_COLUNMS
            all_columns = new_df.columns
            only_important_columns = [col for col in all_columns if col in IMPORTANT_COLUNMS]
            new_df = new_df[only_important_columns]
                    
            # add a new column with the unique identifier
            new_df["unique_identifier"] = unique_identifier
            
            list_of_dfs.append(new_df)

        
    return list_of_dfs



if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    # get path to the folder with executions using argparse 
    parser = argparse.ArgumentParser(
        prog='Analyze Executions',
        description='Analyze the execution of transactions'
    )

    parser.add_argument("--exec-dir", help="Path to the directory with folders with the execution files", type=str)
    # add block idx 
    parser.add_argument("--block-idx", help="Block index", type=int, default=None)
    args = parser.parse_args()

    # read the execution files
    list_of_dfs = read_executions(args.exec_dir + f"/tx_block_{args.block_idx}")
    # print the first 5 rows of each dataframe
    for df in list_of_dfs:
        print(df.head())
    # create a new dataframe with columts: tx_hash, gas_for_unique_identifier1, gas_for_unique_identifier2, ...
    # and rows: tx_hash1, gas1, gas2, ...

    columns = ["tx_hash"]
    for df in list_of_dfs:
        columns.append(f"gasUsed_for_{df['unique_identifier'][0]}")
    # min_gas max_has [min_gas == max_gas]
    columns.append("min_gas")
    columns.append("max_gas")
    columns.append("constant_gas")

    # now build the list of tx_hashes by collecting all transactionHash from all dataframes
    tx_hashes = []
    for df in list_of_dfs:
        tx_hashes.extend(df["realHash"].tolist())
    # remove duplicates
    tx_hashes = list(set(tx_hashes))

    # now for each tx_hash, for each dataframe, get the effectiveGasPrice. If none, set to 0
    data = []
    for tx_hash in tx_hashes:
        row = [tx_hash]
        for df in list_of_dfs:
            # print column names
            logging.log(logging.INFO, f"columns: {df.columns}")
            gas = df[df["realHash"] == tx_hash]["gasUsed"]
            if gas.empty or pd.isnull(gas.values[0]):
                row.append(0)
            else:
                row.append(gas.values[0])
        # add min, max and constant gas
        min_gas = min(row[1:])
        max_gas = max(row[1:])
        constant_gas = min_gas == max_gas
        row.append(min_gas)
        row.append(max_gas)
        row.append(constant_gas)

        data.append(row)
    
    # create the dataframe
    df = pd.DataFrame(data, columns=columns)
    print(df.head())
    # save the dataframe to a csv file
    # sort by tx_hash column
    df = df.sort_values(by="tx_hash")
    df.to_csv(f"tx_block_{args.block_idx}_exec_analysis.csv", index=False)