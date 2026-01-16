import os
import pandas as pd 
import time
import sys

import logging
logger = logging.getLogger(__name__)


def aggregate_stats(stat_files_list):
    """
    aggregate the stats files from different runs, returns a single dataframe
    """
    # print("stats_files_list", stat_files_list, file=sys.stderr)

    result_df = pd.DataFrame(columns=["block_number", "order", "hash", "fee"])  
    for file in stat_files_list:
        file_name = os.path.basename(file)
        
        if file_name.endswith(".csv.gz"):
            file_name_no_ext = file_name[:-7]
            ext = ".csv.gz"
        else:
            file_name_no_ext, ext = os.path.splitext(file_name)

        block_number = file_name_no_ext.split("_")[1]
        order_i = file_name_no_ext.split("_")[2]

        # print("read csv start", file, file=sys.stderr)
        time_start = time.time()
        compression = 'gzip' if file.endswith(".gz") else None
        # print("compression", compression, file=sys.stderr)
        df = pd.read_csv(file, compression=compression)
        # print("read csv end, total time in ms", (time.time() - time_start) * 1000, file=sys.stderr)

        # rename order to order_pos 
        df_block_number = df["block_number"]

        # assert that all block numbers are the same and same as block_number in the file name
        if not all(df_block_number == int(block_number)):
            logger.error(f"Block number in the file {file} is not the same as block_id in the file name")

    
        df_hash = df["realHash"]

        # df is bad with large numbers, so we double convert everything to strings
        df_gas_used = df["gasUsed"].apply(lambda x: str(int(str(x), 16)) if str(x) != 'nan' else 0)
        df_effective_gas_price = df["effectiveGasPrice"].apply(lambda x: str(int(str(x), 16)) if str(x) != 'nan' else 0)

        # first, zip the two lists
        fees = [str(int(x) * int(y)) for x, y in zip(df_gas_used, df_effective_gas_price)]

        new_df = pd.DataFrame({
            "block_number": df_block_number,
            "order": [order_i] * len(df),
            "hash": df_hash,
            "fee": fees, 
            "gasUsed": df_gas_used,
            "effectiveGasPrice": df_effective_gas_price
        })

        result_df = pd.concat([result_df, new_df])


    # we do this have the tx order be recoverable
    result_df = result_df.reset_index()
    
    return result_df
        