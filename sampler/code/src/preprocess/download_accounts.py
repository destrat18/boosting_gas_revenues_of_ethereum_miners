# TODO: be must make it asynk, download is too slow now. 

import argparse
from src import eth
import time
import pandas as pd
import threading, os, random
import concurrent.futures
import queue, json
from pandarallel import pandarallel

import sys

import logging
logger = logging.getLogger(__name__)

def download_code(address, codes_dir):

    # to prevent multiple queries for the same address
    if os.path.exists(os.path.join(codes_dir, f"{address}.summary")):
        # read the file and return the account
        with open(os.path.join(codes_dir, f"{address}.summary"), 'r') as fp:
            account = json.load(fp)
            # check the field "address" to make sure it's the correct account
            if account['address'] == address:
                return account        

    account = {
        'address': address,
        'is_smart_contract': False,
        # 'is_verified': False, 
        'is_verified': None, # we don't query this info
        'contract_name': None,
        'code': None
    }
    
    # check code in the blockchain, if it exists, it means that it's a smart-contract
    
    # TODO: do we just waste it??? 
    download_attempts = 0
    download_attempts_max = 3
    bytecode = None
    for i in range(download_attempts_max):
        try:
            bytecode = eth.eth_getCode(address)
            account['code'] = bytecode
            break
        except Exception as e:
            logger.exception(e)
            download_attempts += 1
            time.sleep(0.3)
            continue

    if download_attempts == download_attempts_max:
        logger.error(f"Failed to download code for {address} after {download_attempts_max} attempts")
        return account



    # with open(os.path.join(codes_dir, f"{address}.bin-runtime"), 'w') as fp:
    #     fp.write(bytecode)
    account['is_smart_contract']= len(bytecode)>2
    logger.info(f'Address ({account["address"]}) is a smart contract: ({account["is_smart_contract"]})')

    # if account['is_smart_contract']:
    #     try:
    #         resp = eth.etherscan_contract_getsourcecode(address)
    #         if resp['ABI'] != "Contract source code not verified":
    #             if resp is not None:
    #                 account['is_verified'] = True
    #                 account['contract_name'] = resp['ContractName']
    #             #writing the json
    #             with open(os.path.join(codes_dir, f"{address}.json"), 'w') as fp:
    #                 json.dump(resp, fp)
                
    #             logger.info(f'Contract {account["contract_name"]}({account["address"]}) is downloaded!')

    #         time.sleep(1) # reduce pressure on Etherscan API
            
    #     except Exception as e:
    #         logger.error(f"Faild to download the code for {address}: {str(e)}")
    #         logger.exception(e)

    with open(os.path.join(codes_dir, f"{address}.summary"), 'w') as fp:
        json.dump(account, fp)

    return account

# Generate current list of downloaded accounts
def read_account_addresses(codes_path):
    account_address_list = set([f_name.split(".")[0] for f_name in os.listdir(codes_path)])
    return account_address_list

def download_accounts_in_pool(path_to_pool_file, codes_dir):

    #####################################
    ############ Download Code ##########
    #####################################
    # More I/O is better than More RAM in Unviersity Servers
    
    try:
        df_tx = pd.read_csv(path_to_pool_file)
            
        current_account_address_list = read_account_addresses(codes_dir)
        all_accounts = set(df_tx['from'].unique()).union(df_tx['to'].unique())
        
        # drop nan, as to might be nan in the case of contract creation
        all_accounts = set([x for x in all_accounts if x == x])

        to_be_downloaded_account_address_list = all_accounts - current_account_address_list

        # for debug
        # account_address_list = ["0x0000000000771a79d0fc7f3b7fe270eb4498f20b"]
        if len(to_be_downloaded_account_address_list) > 0:
            with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
                
                future_to_index = {}
                # Start the load operations and mark each future with its URL
                for address in to_be_downloaded_account_address_list:
                    future_to_index[executor.submit(download_code, address, codes_dir)] = address

                account_list = []   
                for future in concurrent.futures.as_completed(future_to_index):
                    try:
                        account = future.result()
                    except Exception as exc:
                        logger.exception(exc)
    except Exception as e:
        logger.exception(e)
