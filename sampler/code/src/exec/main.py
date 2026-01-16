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
from .eth_async import get_remote_api, eth_post



# this function checks if a port is open on a host
def check_port_sync(host, port, timeout=3):
    return True
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        result = sock.connect_ex((host, port))
        sock.close()
        return result != 0
    except:
        return False


async def handle_order_on_one_server(bin, path_to_pool, block_id, server, abs_path_to_executions):
    host, port = server

    # assert isinstance(port, int)
    # assert isinstance(host, str)
    # assert isinstance(bin, list)

    server_address = f"http://{host}:{port}"
    success = []
    failed = []

    # TODO: rename df_tx to df_pool
    df_tx = pd.read_csv(path_to_pool, compression='gzip')

    # get timestamp of the block block_id - 1

    get_block_by_block_number = json.dumps({
        "method": "eth_getBlockByNumber",
        "params": [hex(block_id), False],
        "id": 1,
        "jsonrpc": "2.0"
    }) 
    # TODO: add transactions from the block to the reference pool 

    block_info = await eth_post(get_block_by_block_number)

    timestamp = 1734501095 + 60 * 60 * 24 * 7;
    if 'timestamp' not in block_info:
        logger.error(f"Error getting block info for {block_id} on server {server_address}, setting a default timestamp {timestamp}")
    else:
        timestamp = int(block_info['timestamp'], 16)
    

    for df_path in bin:
        try:
            tx_ord_df = pd.read_csv(df_path, compression='gzip')
            if len(tx_ord_df) == 0:
                logger.warning(f"order {df_path} is empty")
                continue

            logger.info(f"executing order {df_path} on server {server_address}")
            order_list = tx_ord_df['order'].tolist()
            
            remote_api = get_remote_api()
            # todo: check if block_id - 1
            status, result = await execute_transactions(df_tx, order_list, block_id, remote_api, server_address, timestamp)

            time.sleep(0.1)

            # post processing
            df_order = tx_ord_df.reset_index().rename(columns={'index': "order_index"})
            df_exec = result['df_tx_receipt'].copy()
            df_exec = df_order.merge(df_exec, left_on='order', right_on='realHash').sort_values('order_index')
            df_exec = df_exec.drop(columns=['logs', 'logsBloom'])



            if status:
                success.append(df_path)
                unique_name = df_path.split('_')[-1].split('.')[0]
                df_exec.to_csv(os.path.join(abs_path_to_executions, f"stats_{block_id}_{unique_name}.csv.gz"), index=False, compression='gzip')

                # copy log form cwd to abs_path_to_executions
                log_file = result['where_is_log_saved']

                # check if the log file exists
                if os.path.exists(os.path.join(os.getcwd(), log_file)):
                    # check if the log file is not empty
                    if os.path.getsize(os.path.join(os.getcwd(), log_file)) == 0:
                        logger.warning(f"empty log file for block {block_id} and order {df_path}")
                        continue


                    move_from = os.path.join(os.getcwd(), log_file)
                    move_to = os.path.join(abs_path_to_executions, f"vm_log_{block_id}_{unique_name}.json")
                    logger.debug(f"Moving {move_from} to {move_to}")
                    # TODO: use move instead of copy
                    
                    # shutil.copy(log_file, os.path.join(abs_path_to_executions, f"vm_log_{unique_name}.json"))
                    shutil.move(move_from, move_to)
                    # save df_exec to abs_path_to_executions under the name stats_{unique_name}.csv

                    # now we can inject tx_hash field into the log file 
                    log_json = json.load(open(move_to, 'r'))
                    inject_hash_to_execution_log(log_json, df_order, df_tx)
                    # write it back
                    with open(move_to, 'w') as f:
                        json.dump(log_json, f, indent=4)
                else: 
                    logger.warning(f"no log file for block {block_id} and order {df_path}")
            else:
                failed.append(df_path)
        except Exception as e:
            logger.error(f"Error executing order {df_path} on server {server_address}: {e}")
            failed.append(df_path)

    return success, failed

async def handle_orders(bins, path_to_pool, block_id, servers, abs_path_to_executions):
    assert len(bins) <= len(servers)
    tasks = []
    for i, bin in enumerate(bins):
        server = servers[i]
        tasks.append(handle_order_on_one_server(bin, path_to_pool, block_id, server, abs_path_to_executions))
    
    results = await asyncio.gather(*tasks)

    all_success = []
    all_failed = []

    for success, failed in results:
        all_success.extend(success)
        all_failed.extend(failed)

    logger.info(f"all orders executed, success: {len(all_success)}, failed: {len(all_failed)}")

    return all_success, all_failed


def main(absolute_path_to_orders, 
         path_to_pool, 
         block_id, 
         path_to_hardhat_config, 
         config_json, 
         servers,
         abs_path_to_executions,
         execute_only_uuids = None
         ):
    max_workers = int(config_json['max_workers'])
    max_retry = int(config_json['max_retry'])
    
    # Check initial server availability
    available_hardhat_servers = []
    not_available_servers = []

    for server in servers:
        host, port = server
        if check_port_sync(host, port):
            available_hardhat_servers.append(server)
        else:
            not_available_servers.append(server)

    if len(not_available_servers) > 0:
        logger.warning(f"The following servers are not available: {not_available_servers}")
    
    if len(available_hardhat_servers) == 0:
        logger.error(f"No servers among {servers} are available")
        return

    if execute_only_uuids is None:
        orders = os.listdir(absolute_path_to_orders)

        all_orders_to_execute = []
        for order in orders:
            order_path = os.path.join(absolute_path_to_orders, order)
            all_orders_to_execute.append(order_path)
    else: 
        orders = os.listdir(absolute_path_to_orders)
        all_orders_to_execute = []
        for order in orders:
            filename = order.split('/')[-1]
            file_uuid = filename.split('_')[-1].split('.')[0]
            if file_uuid in execute_only_uuids:
                order_path = os.path.join(absolute_path_to_orders, order)
                all_orders_to_execute.append(order_path)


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

        # Calculate number of bins based on available servers
        n_servers = len(available_hardhat_servers)
        n_orders = len(all_orders_to_execute)
        
        # Create roughly equal-sized bins
        bins = []
        base_size = n_orders // n_servers
        remainder = n_orders % n_servers
        
        start = 0
        for i in range(n_servers):
            # Add one extra item to the first 'remainder' bins
            bin_size = base_size + (1 if i < remainder else 0)
            end = start + bin_size
            if bin_size > 0:  # Only create non-empty bins
                bins.append(all_orders_to_execute[start:end])
            start = end

        if not bins:
            logger.error("No bins created - no orders to process")
            break

        # Use only as many servers as we have bins
        active_servers = available_hardhat_servers[:len(bins)]
        
        logger.info(f"Distributing {n_orders} orders across {len(bins)} bins")
        for i, bin in enumerate(bins):
            logger.info(f"Bin {i}: {len(bin)} orders assigned to {active_servers[i]}")

        success, all_orders_to_execute = asyncio.run(
            handle_orders(bins, path_to_pool, block_id, active_servers, abs_path_to_executions)
        )

        tries_count += 1
        if len(all_orders_to_execute) == 0 or tries_count >= max_retry:
            break

    if len(all_orders_to_execute) > 0:
        logger.warning(f"!!!Failed to execute {len(all_orders_to_execute)} orders after {tries_count} tries")
        for order in all_orders_to_execute:
            logger.error(order)
    else: 
        logger.info("All orders executed successfully")