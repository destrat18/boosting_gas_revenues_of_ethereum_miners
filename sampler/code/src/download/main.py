import argparse
from src import eth
import logging, time
import pandas as pd
import threading, os, random
import concurrent.futures
from urllib.request import urlretrieve
from datetime import timedelta 
from decimal import Decimal
from src.util import hex_to_decimal, decimal_to_hex

ARCHIVE_URL_TEMPLATE = "XXXX{date}/{hour}.csv.gz"

ARCHIVE_NAME_TEMPLATE = "archive_{date}_{hour}.csv.gz"
    
def process_one_archive_chunk(block_number, archive_path):
    df_tx = pd.read_csv(archive_path, sep="\t", low_memory=False, compression='gzip', dtype=str)
    
    # Select transctions in the correct range
    # curblocknumber = The block number the event was detected in.
    keep_seen_before_cond = (df_tx.curblocknumber.apply(int) <= block_number)
    drop_rejected_cond = (df_tx.status!="rejected")
    drop_evicted_cond = (df_tx.status!="evicted")
    
    
    # blockspending = If a transaction was finalized (confirmed, failed), this refers to the number of blocks that the transaction was waiting to get on-chain. This will keep transactions that haven't got mined yet.
    # I found bugs in blockspending
    # We can detect this by checking the nonces
    df_tx = df_tx[
        keep_seen_before_cond & drop_rejected_cond & drop_evicted_cond
            ] 

    # # Convert dates
    # df_tx['detecttime'] = pd.to_datetime(df_tx['detecttime'], errors="coerce")
    
    df_tx['status'] = pd.Categorical(
        df_tx['status'], 
        categories=[
            # "rejectet",
            # "evicted", 
            "dropped",
            "speedup",
            "cancel", 
            "stuck",
            "pending",
            "failed" ,
            "confirmed",
            ], 
        ordered=True
    )
    
    df_tx = df_tx.sort_values(by="status").drop_duplicates(subset=["hash"], keep="last")

    # df_tx = df_tx[~(((df_tx.status=="confirmed")|(df_tx.status=="failed"))&(df_tx.curblocknumber < block_number))]

    return df_tx

# look back must be in secends
def generate_tx_pool_for_block_number(block_number, look_back, archive_dir):
    block = eth.eth_getBlockByNumber(hex(block_number))
    block_date = pd.to_datetime(int(block['timestamp'],16), unit='s')
    logging.info(f"Block {block_number}: mined at {block_date}")
    
    df_tx = None
    # TODO: Do it in parallel
    cur_archive_date = block_date

    while cur_archive_date <= block_date and (block_date-cur_archive_date).total_seconds() < look_back:
        try:
            archive_path = os.path.join(archive_dir, ARCHIVE_NAME_TEMPLATE.format(
                date=cur_archive_date.strftime("%Y%m%d"),
                hour=cur_archive_date.strftime("%H")))
            
            # Find if file is downloaded fully
            if os.path.exists(archive_path):
                # wait for some else to downlaod the file
                attemp = 0
                while attemp < 30:
                    try:
                        df = pd.read_csv(archive_path, sep="\t", low_memory=False, compression='gzip', dtype=str)
                        # Means that the file is downlaoded
                        # TODO: I can do this better but now this one will do the job
                        assert(len(df)>0)
                        break
                    except Exception as e:
                        time.sleep(1)
                    attemp += 1

            # If archive file does not exist, we must download it
            else:
                archive_url = ARCHIVE_URL_TEMPLATE.format(
                        date=cur_archive_date.strftime("%Y%m%d"),
                        hour=cur_archive_date.strftime("%H")) 
                logging.info(f'Downloading: {archive_url}')
                urlretrieve(
                    archive_url, 
                    archive_path
                    )
                # sleep to avoid rate limiting
                time.sleep(random.uniform(0.5, 1.5))

            df_tx_chunk = process_one_archive_chunk(block_number, archive_path)

            if df_tx is None:
                df_tx = df_tx_chunk
                df_tx = df_tx[~(((df_tx.status=="confirmed")|(df_tx.status=="failed"))&(df_tx.curblocknumber.apply(int) < block_number))]
            else:
                df_tx = pd.concat([df_tx, df_tx_chunk])
                # Drop seen transactions
                df_tx = df_tx.sort_values(by="status").drop_duplicates(subset=["hash"], keep="last")

                # we should do this after concatenating with the previous df since in previous tx could be pending, in new we dropped confirmed in process chunk step
                df_tx = df_tx[~(((df_tx.status=="confirmed")|(df_tx.status=="failed"))&(df_tx.curblocknumber.apply(int) < block_number))]
                    
            logging.info(f"Block {block_number}: #TX: {len(df_tx)}, Archive: {archive_path}")
            cur_archive_date = cur_archive_date - timedelta(hours=1)
        except Exception as e:
            logging.exception(e)

    
    
    # Rename so it matches RPC naming
    # Stupid names
    df_tx = df_tx.rename(columns={
        "fromaddress": "from",
        "toaddress": "to",
        "maxfeepergas" : "maxFeePerGas",
        "maxpriorityfeepergas": "maxPriorityFeePerGas",
        "gasprice": "gasPrice"
    })
    
    return df_tx

def post_download_validate(df_tx, block_number):
    df_tx['block_baseFeePerGas'] = hex_to_decimal(eth.eth_getBlockByNumber(block_number)['baseFeePerGas'])

    df_tx = df_tx[df_tx['gasPrice'].apply(Decimal).fillna(df_tx['maxFeePerGas'].apply(Decimal))>df_tx['block_baseFeePerGas']]

    return df_tx


def main(
        full_path_to_pools_dir,
        full_path_to_archive_dir,
        block_number,
        number_of_blocks=1,
        block_number_last=None,
        look_back=3600
        ):
    
    block_start = block_number
    block_end = block_start + number_of_blocks
    if block_number_last:
        block_end = block_number_last

    archive_dir = full_path_to_archive_dir
    # archive_dir = os.path.join(args.path, "archives")
    # os.makedirs(archive_dir, exist_ok=True)

    pool_dir = full_path_to_pools_dir
    # pool_dir = os.path.join(args.path, "pools", args.pool_name)
    # os.makedirs(pool_dir, exist_ok=True)


    print("Processing blocks: ", block_start, block_end)
    for block_number in range(block_start, block_end):
        try:

            path_to_save = os.path.join(pool_dir, f"tx_pool_{block_number}.csv.raw.gz") 
                        
            # check if the file already exists then skip
            if os.path.exists(path_to_save):
                logging.info(f"Block {block_number}: Already exists at {path_to_save}")
                continue

            df_tx = generate_tx_pool_for_block_number(
                block_number=block_number, 
                archive_dir=archive_dir,
                look_back=3600
                )

            os.makedirs(pool_dir, exist_ok=True)

            # df_tx = pd.read_csv(f"data/pools/tx_pool_{args.block_number}.csv.raw")
            df_tx = post_download_validate(df_tx, block_number)
            df_tx['value'] = df_tx['value'].astype(str)

            # Store the dataset
            df_tx.to_csv(
                path_to_save,
                index=False,
                compression='gzip'
            )

            logging.info(f"Block {block_number}: Stored {len(df_tx)} txs at {path_to_save}")
        except Exception as e:
            logging.exception(e)
            logging.error(f"Block {block_number}: Failed")
            continue



if __name__== "__main__":
    
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(
        prog='Mega Miners',
        description='Increase ethereum miners revenue'
        )

    parser.add_argument("--path", help="Path to the data directory (root)", type=str, default=None)
    parser.add_argument("--pool-name", help="Path to 1h data", type=str, default=None)
    
    
    parser.add_argument("--block-number", help="block number", type=int, default=None)
    parser.add_argument("--number-of-blocks", help="number of blocks to process starting from the block number", type=int, default=1)
    parser.add_argument("--block-number-last", help="last block number", type=int, default=None)
    parser.add_argument("--look-back-days", help="Number of days to go in past to find related transactions", type=int, default=None)
    args = parser.parse_args()

    block_start = args.block_number
    block_end = block_start + args.number_of_blocks
    if args.block_number_last:
        block_end = args.block_number_last

    archive_dir = os.path.join(args.path, "archives")
    os.makedirs(archive_dir, exist_ok=True)

    pool_dir = os.path.join(args.path, "pools", args.pool_name)
    os.makedirs(pool_dir, exist_ok=True)


    for block_number in range(block_start, block_end):
        try:

            df_tx = generate_tx_pool_for_block_number(
                block_number=block_number, 
                archive_dir=archive_dir,
                look_back=3600
                )

            # df_tx = pd.read_csv(f"data/pools/tx_pool_{args.block_number}.csv.raw")
            df_tx = post_download_validate(df_tx, block_number)

            # Store the dataset
            
            path_to_save = os.path.join(pool_dir, f"tx_pool_{block_number}.csv.raw") 
            df_tx.to_csv(
                path_to_save,
                index=False
            )

            logging.info(f"Block {block_number}: Stored {len(df_tx)} txs at {path_to_save}")
        except Exception as e:
            logging.exception(e)
            logging.error(f"Block {block_number}: Failed")
            continue
