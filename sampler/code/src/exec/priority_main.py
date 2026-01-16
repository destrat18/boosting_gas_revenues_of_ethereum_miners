import os
import json
import pandas as pd
import time
import queue 
import threading 
from random import choice
import asyncio
import requests
import socket
import os
import secrets
import shutil

import logging
logger = logging.getLogger(__name__)

from web3 import Web3


from src.exec.prepocess_vm_logs import inject_hash_to_execution_log

from src.eth import INF_WEB3_URL_LIST
from .mine import execute_transactions
from .eth_async import get_remote_api, eth_post, eth_getBlockByNumber
from .main import check_port_sync

async def handle_priority_exection(path_to_pool, block_id, servers, abs_path_to_priority_executions):
    df_tx = pd.read_csv(path_to_pool)
    
    server = choice(servers)
    host, port = server
    server_address = f"http://{host}:{port}"
    
    block_info = await eth_getBlockByNumber(block_id)

    if 'timestamp' not in block_info:
        raise Exception("Block info does not contain timestamp")
    else:
        timestamp = int(block_info['timestamp'], 16)
        
    # TODO @Soroush: we should not have block_id - 1 here
    status, result = await execute_transactions(df_tx, df_tx['hash'].to_list(), block_id-1, get_remote_api(), server_address, timestamp)
    
    df_tx_receipt = result['df_tx_receipt']
    mined_block_info = await eth_getBlockByNumber(block_id-1, web3_url=server_address)
    
    df_tx_mined = pd.DataFrame(mined_block_info['transactions'])
    
    df_tx_receipt.dropna(subset=['gasUsed'], inplace=True)
    
    logger.debug(f"df_tx_receipt: {df_tx_receipt}")
    
    
    print(int(mined_block_info['gasLimit'], 16), int(mined_block_info['gasUsed'], 16), df_tx_receipt['gasUsed'].apply(lambda x: int(x, 16)).sum())
    assert len(df_tx_receipt) == len(df_tx_mined)
    
    # df_tx_receipt
    # TODO @soroush final solution format
    
    print(result)


def main(path_to_pool, 
         block_id, 
         path_to_hardhat_config, 
         config_json, 
         servers,
         abs_path_to_priority_executions,
         execute_only_uuids = None
         ):
    max_workers = int(config_json['max_workers'])
    max_retry = int(config_json['max_retry'])
    
    # Check initial server availability
    available_hardhat_servers = []
    not_available_servers = []
    
    
    
    tries_count = 0
    while True:
        # Recheck server availability on retries
        if tries_count > 0:
            available_hardhat_servers = [
                server for server in available_hardhat_servers 
                if check_port_sync(server[0], server[1])
            ]
            if not available_hardhat_servers:
                logger.error("No servers available after retry")
                break
        
        success, all_orders_to_execute = asyncio.run(
           handle_priority_exection(path_to_pool, block_id, servers, abs_path_to_priority_executions)
        )

        

        