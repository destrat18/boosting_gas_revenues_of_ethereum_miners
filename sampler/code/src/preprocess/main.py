# this file is a cleaned version of generate_orders.py 
from src import eth

import time
import pandas as pd
import os
import concurrent.futures
import json
from pandarallel import pandarallel
from web3 import Web3
import numpy as np
import asyncio
from decimal import Decimal
from src.util import hex_to_decimal, decimal_to_hex


# todo: we need to refactor this in the way eth_post in a separate folder 
from src.exec.eth_async import eth_post

from src.preprocess.download_accounts import download_accounts_in_pool


import logging
logger = logging.getLogger(__name__)

# TODO: make this local 
balance_map = {}
transaction_count_map = {}


global_pandarallel_num_workers = 0

def decode_tx_input(tx, codes_dir):
    try:
        if not tx['is_smart_contract'] or not tx['is_verified']:
            return None, None
        
        ABI = None
        contract_json_path = os.path.join(codes_dir, f"{tx['to']}.json")
        with open(contract_json_path) as f:
            json_data =  json.loads(f.read())
            ABI = json_data['ABI']
            if ABI == "Contract source code not verified":
                return None, None
            if type(ABI) == str:
                ABI = json.loads(ABI)


        w3 = Web3()
        contract = w3.eth.contract(abi=ABI, address=Web3.to_checksum_address(tx['to']))


        func, params = contract.decode_function_input(tx['input'])
        return str(func).split(" ")[-1][:-1], params
    
    except Exception as e:
        logger.debug(f'{tx["hash"]}:{str(e)}')
    
    return None, None





def prepare_tx(tx, block_number, codes_dir):
    # We don't crawl information for invalid transactions    
    if not tx['is_valid']:
        return tx
    
    # We don't need this anymore
    # try:
    #     # this is a check for none, as we might have contract creation transactions
    #     if tx['to'] == tx['to']:
    #         with open(os.path.join(codes_dir, f"{tx['to']}.summary"), 'r') as fp:
    #             account = json.load(fp)
    #             tx['is_smart_contract'] = account["is_smart_contract"]
    #             tx['is_verified'] = account['is_verified']
    #             tx['contract_name'] = account['contract_name']
            
    #         # Decode input if the contract is verified
    #         # if tx['is_verified']:
    #         #     tx['function_name'], tx['function_params'] = decode_tx_input(tx, codes_dir)
    #     else: 
    #         pass
    # except Exception as e:
    #     logger.exception(e)
    
    # TODO: add it if needed, otherwise it makes it
    # try:
    #     # RPC Estimate Gas Method
    #     if tx['is_smart_contract']:
    #         tx['estimate_gas'] = eth.eth_estimateGas(
    #             {
    #             "from": tx['from'],
    #             "to": tx['to'],
    #             "gas": tx['gas'],
    #             "value": tx['value'],
    #             "data": tx['input']
    #         },
    #         hex(block_number-1),
    #         web3_url=random.choice(eth.INF_WEB3_URL_LIST)
    #     )
    #     else:
    #         tx['estimate_gas'] = str(hex(21000))
    # except Exception as e:
    #     logger.exception(e)

    # TODO Add Balances and Nonces
    try:
        if (tx['from'] is None): 
            pass
        elif tx['from'] in balance_map:
            tx['from_balance'] = balance_map[tx['from']]
        else:
            tx['from_balance'] = eth.eth_getBalance(
                tx['from'],
                hex(block_number-1),            
            )
            tx['from_balance'] = hex_to_decimal(tx['from_balance'])
            balance_map[tx['from']] = tx['from_balance']
    except Exception as e:
        raise e
    
    try:
        if (tx['from'] is None):
            pass
        elif tx['from'] in transaction_count_map:
            tx['from_nonce'] = transaction_count_map[tx['from']]
        else:
            tx['from_nonce'] = eth.eth_getTransactionCount(
                tx['from'],
                hex(block_number-1)
            )
            tx['from_nonce'] = hex_to_decimal(tx['from_nonce']) - 1 # Nonce is zero indexed
            transaction_count_map[tx['from']] = tx['from_nonce']
    except Exception as e:
        raise e
    
    # Add type3 informatio
    
    # try:    
    #     if tx['type'] in [3, 0x3, '3', '0x3']:
    #         blob_data = []
    #         for blob_hash in tx['blobversionedhashes'].split(","):
    #             blob_data.append(eth.blocknative_get_blob_data(blob_hash)['blob'])
            
    #         tx['blob_data'] = blob_data        
    # except Exception as e:
    #     raise e
    
    
    
    return tx


# set is_valid column for each transaction based on the ethereum protocols
def pre_download_validate(df_tx):
    
    # BUG: This is wrong and we are already doing this in the download part
    # check if they have enough gas to get their shit done based on basefeepergas
    # df_tx['is_valid'] = df_tx['is_valid'] & (df_tx['gasPrice'].fillna(df_tx['maxPriorityFeePerGas']+df_tx['maxFeePerGas']) > df_tx['block_baseFeePerGas'])
    # FIXED: 
    df_tx['is_valid'] = df_tx['is_valid'] & (df_tx['gasPrice'].apply(Decimal).fillna(df_tx['maxFeePerGas'].apply(Decimal)) >= df_tx['block_baseFeePerGas'].apply(Decimal))
    return df_tx
    

# set is_valid column for each transaction based on the ethereum protocols
def post_download_validate(df_tx):
    # check to low nonce
    df_tx['is_valid'] = df_tx['is_valid'] & (df_tx['from_nonce'].apply(Decimal)+1<=df_tx['nonce'].apply(Decimal))
    return df_tx
    

def is_prepared(df_tx):
    # check if we already prepared
    important_columns = ['from_nounce', 'from_balance', 'from_nonce', 'is_valid']
    return all([x in df_tx.columns for x in important_columns])


def prepare_pool(path_to_file, block_number, pools_dir, codes_dir, max_workers):
    # TODO must add block transactions
    df_tx = pd.read_csv(path_to_file, compression='gzip', dtype=str) # Add compression

    if len(df_tx) == 0:
        logger.warning(f"The pool file {path_to_file} is empty")
        return df_tx

    if is_prepared(df_tx):
        return df_tx

    df_tx['block_baseFeePerGas'] = hex_to_decimal(eth.eth_getBlockByNumber(block_number)['baseFeePerGas'])

    # Set default values
    if 'is_smart_contract' not in df_tx.columns: 
        df_tx['is_smart_contract'] = None
    if 'is_verified' not in df_tx.columns:
        df_tx['is_verified'] = None
    if 'contract_name' not in df_tx.columns:
        df_tx['contract_name'] = None
    if 'function_name' not in df_tx.columns:
        df_tx['function_name'], df_tx['function_params'] = None, None
    if 'estimate_gas' not in df_tx.columns:
        df_tx['estimate_gas'] = None
    if 'from_balance' not in df_tx.columns:
        df_tx['from_balance'] = None
    if 'from_nonce' not in df_tx.columns:
        df_tx['from_nonce'] = None
    if "blob_data" not in df_tx.columns:
        df_tx['blob_data'] = None
    if 'is_valid' not in df_tx.columns:
        df_tx['is_valid'] = True # every person accused of any crime is considered innocent until proven guilty # lol, nice one -SN
                                 # So every person passes the course until they fail the exam -SF

    # validate here so we don't have to download information for invalid txs
    df_tx = pre_download_validate(df_tx)

    prepared_tx_list = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_tx_hash = {}
            ## Start creating download jobs ##
        for _, tx in df_tx.iterrows():
            future_to_tx_hash[executor.submit(prepare_tx, tx, block_number, codes_dir)]=tx['hash']
        
        for future in concurrent.futures.as_completed(future_to_tx_hash):
            try:
                tx_hash = future_to_tx_hash[future]
                prepared_tx_list.append(future.result())
                if len(prepared_tx_list)%100 == 0:
                    c = (len(prepared_tx_list)*100)/len(df_tx)
                    logger.debug(f"{c:.1f}% Complete")
            except Exception as exc:
                raise exc

    df_tx = pd.DataFrame(prepared_tx_list)
    # Convert hex numbers to integers
    # for c in ['gas', 'gasPrice', 'estimate_gas', 'fromBalance', 'nonce', 'fromTransactionCount']:
    #     if c in df_tx.columns:
    #         df_tx[c] = df_tx[c].apply(lambda x: int(x, 16) if str(x).startswith('0x') else x)
    #         df_tx[c] = pd.to_numeric(df_tx[c], errors='coerce')

    # the case of very large numbers, larger than 64 bits, we are working with them like with strings, but first 
    # we need to convert them to integers and then to strings
    # for c in ['value']:
    #     if c in df_tx.columns:
    #         df_tx[c] = df_tx[c].apply(lambda x: str(int(x, 16) if str(x).startswith('0x') else x))


    
    # TODO: maybe add it later
    # Fill the estimate gas with maximum gas if it's nan
    # df_tx.estimate_gas = df_tx.estimate_gas.fillna(df_tx.gas).apply(int)
    # df_tx['estimate_tx_fee'] = df_tx.estimate_gas*df_tx.gasPrice.apply(int)
    # Add balances and nonce
    # validate again based on the current information
    df_tx = post_download_validate(df_tx)
    return df_tx


def create_new_record(api_response):
    current_time = pd.Timestamp.now()
    
    # Create record with default values

    # convert = str
    convert = lambda x: x

    record = {
        'detecttime': current_time,
        'hash': api_response.get('hash'),
        'status': 'pending',  # default status
        'region': 'unknown',  # default region
        'reorg': False,      # default reorg
        'replace': False,    # default replace
        'curblocknumber': hex_to_decimal(api_response.get('blockNumber', '0x0')) if api_response.get('blockNumber') else None,
        'failurereason': '',  # default empty
        'blockspending': 0,   # default 0
        'timepending': 0,     # default 0
        'nonce': hex_to_decimal(api_response.get('nonce', '0x0')),
        'gas': hex_to_decimal(api_response.get('gas', '0x0')),
        'gasPrice': hex_to_decimal(api_response.get('gasPrice', '0x0')),
        'value': hex_to_decimal(api_response.get('value', '0x0')),
        'to': api_response.get('to'),
        'from': api_response.get('from'),
        'input': api_response.get('input'),
        'network': 'main',  # default network
        'type': hex_to_decimal(api_response.get('type', '0x0')),
        'maxPriorityFeePerGas': hex_to_decimal(api_response.get('maxPriorityFeePerGas', '0x0')),
        'maxFeePerGas': hex_to_decimal(api_response.get('maxFeePerGas', '0x0')),
        'basefeepergas': None,  # not in API response
        'dropreason': '',       # default empty
        'rejectionreason': '',  # default empty
        'stuck': False,         # default False
        'gasused': None,        # not in API response
        'detect_date': current_time.date(),
        'blobversionedhashes': None,  # not in API response
        'maxfeeperblobgas': None,     # not in API response
        'block_baseFeePerGas': None   # not in API response
    }
    
    return record



def add_tx_not_in_pool_but_in_block(path_to_pool_input_file, block_number):
    # 1. read the pool file 
    df_tx_pool = pd.read_csv(path_to_pool_input_file, compression='gzip', dtype='str')

    # 2. get the transactions in the block
    tx_in_pool = set(df_tx_pool['hash'])

    # 3. get the transactions in the block

    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "eth_getBlockByNumber",
        "params": [str(hex(block_number)), True],
        "id": 1
    })

    block = asyncio.run(eth_post(payload))
    block_baseFeePerGas = hex_to_decimal(block['baseFeePerGas'])

    if 'transactions' not in block:
        logger.error(f"Block {block_number} is empty")
        return
    
    block_transactions = block['transactions']
    # 5. Find transactions that are in block but not in pool
    
    new_records = []
    for tx in block_transactions:
        if tx['hash'] not in tx_in_pool:
            new_record = create_new_record(tx)
            # Add additional block-specific information
            new_record.update({
                'status': 'confirmed',  # Transaction is in block, so it's confirmed
                'curblocknumber': block_number,
                'detect_date': pd.Timestamp.now().date(),
                'blockspending': 0,  # Already in block, so 0 blocks pending
                'timepending': 0,    # Already in block, so 0 time pending
                'block_baseFeePerGas': block_baseFeePerGas
            })
            new_records.append(new_record)


    df_new_tx = pd.DataFrame(new_records)
    df_combined = pd.concat([df_tx_pool, df_new_tx], ignore_index=True)

    # now check if gasused is set for the transactions in the block 

    for tx in block_transactions:
        if tx['hash'] == '0xbd55231243776038ce0ddc202b146014e8961268cf257ad911ec29cf03349d3d':
            print("DEBUG")
        # get tx form the df_combined
        tx_df = df_combined[df_combined['hash'] == tx['hash']]
        if len(tx_df) == 0:
            continue

        tx_df = tx_df.iloc[0]
        if tx_df['gasused'] is not None and Decimal(tx_df['gasused']) > 0:
            continue
        # get transaction receipt
        payload = json.dumps({
            "jsonrpc": "2.0",
            "method": "eth_getTransactionReceipt",
            "params": [tx['hash']],
            "id": 1
        })
        tx_receipt = asyncio.run(eth_post(payload))
        if tx_receipt is None:
            continue
        gas_used = hex_to_decimal(tx_receipt['gasUsed'])
        df_combined.loc[df_combined['hash'] == tx['hash'], 'gasused'] = gas_used

    df_combined.to_csv(path_to_pool_input_file, index=False, compression='gzip')
    logger.info(f"Added {len(new_records)} transactions to the pool file {path_to_pool_input_file}")



def main(
        path_to_pool_raw_file, 
        block_number, 
        path_to_pool_output_folder,
        summary_dir, 
        config_json,
        force_to_update=False # If True, preprocess even if the file exists
    ):
    global global_pandarallel_num_workers
    
    abs_path_to_preprocessed_pool = os.path.join(path_to_pool_output_folder, f"tx_pool_{block_number}.csv.gz")
    
    if os.path.exists(abs_path_to_preprocessed_pool) and not force_to_update:
        return
        
    
    add_tx_not_in_pool_but_in_block(path_to_pool_raw_file, block_number)

    pandarallel_workers = int(config_json['pandarallel_workers'])
    if global_pandarallel_num_workers != pandarallel_workers: # pandarallel is not initialized
        pandarallel.initialize(nb_workers=pandarallel_workers)
        global_pandarallel_num_workers = pandarallel_workers

    # We don't need this in our pipeline
    # download_accounts_in_pool(path_to_pool_input_file, summary_dir)

    df_tx = prepare_pool(path_to_pool_raw_file, block_number, path_to_pool_output_folder, summary_dir, pandarallel_workers)
    
    # early clean from is_valid = False 
    df_tx = df_tx[df_tx['is_valid']]

    # sort by hash 
    df_tx = df_tx.sort_values('hash')

    df_tx.to_csv(
        abs_path_to_preprocessed_pool,
        index=False,
        compression='gzip'
    )
    



