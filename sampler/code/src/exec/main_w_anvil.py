import argparse, os, signal
from pathlib import Path
import pandas as pd
import random, time
from web3 import Web3, HTTPProvider
from web3.types import HexBytes
import numpy as np
from decimal import Decimal
from threading import Thread
import multiprocessing as mp
import logging
import subprocess
import socket
from src import eth
import requests
import time
import shutil
from src.util import decimal_to_hex, hex_to_decimal


def find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('', 0))
        return s.getsockname()[1]

def get_receipt(tx_hash, local_web3_url):
    try:
        rec = eth.eth_getTransactionReceipt(tx_hash.hex(), web3_url=local_web3_url)
        rec['from_after_balance'] = eth.eth_getBalance(rec['from'], web3_url=local_web3_url)
        if rec is not None:
            return rec
    except Exception as e:
        pass
    return {'blockHash': None, 'blockNumber': None, 'contractAddress': None, 'cumulativeGasUsed': None, 'effectiveGasPrice': None, 'from': None, 'gasUsed': None, 'logs': None, 'logsBloom': None, 'status': None, 'to': None, 'transactionHash': tx_hash, 'transactionIndex': None, 'type': None, 'from_after_balance': None}


class AnvilThread(Thread):
    
    def __init__(
            self, 
            fork_url, 
            block_number, 
            ordering='fifo', # Can bee fees or fifo,
            abs_path_to_caches=None, # if we have a path for cache, then we CACHE!
            disable_gas_limit=False
        ):
        super().__init__()
        self.port = find_free_port()
        self.fork_url = fork_url
        self.block_number = block_number
        self.local_web3_url = f"XXXX:{self.port}"
        self.process = None
        self.ordering = ordering
        self.disable_gas_limit = disable_gas_limit
        self.abs_path_to_caches = abs_path_to_caches
        
    def run(self):
        command = (
            f"anvil --port {self.port} --no-mining --accounts 0 "
            f"--fork-url {self.fork_url} "
            f"--fork-block-number {self.block_number} "
            f"{'--disable-block-gas-limit' if self.disable_gas_limit else ''} "
            f"--no-rate-limit --prune-history "
            f"{'--no-storage-caching' if self.abs_path_to_caches is None else ''} "
            f"--auto-impersonate -vv --threads 16 --order {self.ordering}"
        )
        env = os.environ.copy()
        if self.abs_path_to_caches:
            env["HOME"] = self.abs_path_to_caches
            logging.info(f'Saving cache: {self.abs_path_to_caches}')
        self.process = subprocess.Popen(
            command, 
            shell=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, 
            universal_newlines=True,
            preexec_fn=os.setsid,
            env=env if self.abs_path_to_caches else None
        )
        self.process.wait()
        
        # We see anvil errors
        for stderr_line in iter(self.process.stderr.readline, ""):
            logging.error(f"Block{self.block_number}: Anvil Errors: {stderr_line}")

    def stop(self):
        if self.process:
            os.killpg(os.getpgid(self.process.pid), signal.SIGTERM)
            self.process.wait()
            
def execute_order(block_number, order_id, pool_path, order_path, result_path, fork_url, ordering, abs_path_to_caches, disable_gas_limit):
    
    total_runtime = time.time()
    
    df_tx = pd.read_csv(pool_path, compression='gzip', dtype='str').set_index('hash')
    
    df_order = pd.read_csv(order_path, compression='gzip', dtype='str')
    tx_hash_list = df_order['order'].to_list()
    df_tx = df_tx.loc[tx_hash_list]
    
    logging.debug(f"Block{block_number}({order_id}): Starting Anvil process")
    anvil_thread = AnvilThread(fork_url=fork_url, block_number=block_number-1, ordering=ordering, abs_path_to_caches=abs_path_to_caches, disable_gas_limit=disable_gas_limit)
    anvil_thread.start()
    
    local_web3_url = anvil_thread.local_web3_url
    local_w3 = Web3(HTTPProvider(local_web3_url))
    
    # Wait 30 seconds
    wait_counter = 0
    while not local_w3.is_connected():
        logging.debug(f"Block{block_number}({order_id}): Waiting for Anvil...")
        time.sleep(1)
        wait_counter+=1
        
        if wait_counter > 30:
            logging.error(f"Block{block_number}({order_id}): Life is not long enough to wait for Anvil more than {wait_counter}s! Stopping...")
            return

    start_time = time.time()
    # eth.evm_setBlockGasLimit(hex(df_tx['gas'].apply(lambda x: int(x)).sum()*2), web3_url=local_web3_url)
    eth.evm_setNextBlockTimestamp(int(eth.eth_getBlockByNumber(block_number, web3_url=fork_url)['timestamp'], 16), web3_url=local_web3_url)
    
    # for c in ['from_balance', 'gasPrice', 'maxPriorityFeePerGas', 'block_baseFeePerGas', 'gas', 'value']:  
    #     df_tx[c] = df_tx[c].apply(str).apply(Decimal)    
        
    # This is crazy but it is the safest way
    df_tx['need_inf_bal'] = df_tx['gasPrice'].apply(Decimal).fillna(df_tx['maxPriorityFeePerGas'].apply(Decimal) + df_tx['block_baseFeePerGas'].apply(Decimal)) * df_tx['gas'].apply(Decimal) + df_tx['value'].apply(Decimal) > df_tx['from_balance'].apply(Decimal)

    start_time = time.time()
    local_tx_hash_list = []
    local_tx_hash_to_tx_hash = {}
    tx_hash_to_local_tx_hash = {}
    logging.debug("Sending transactions")
    for tx_hash, tx in df_tx.iterrows():
        try:
            if tx['type'] in ["0x2", 2, '2']:
                tx_dict = {
                    "data": tx['input'],
                    "from": str(Web3.to_checksum_address(tx['from'])),
                    "gas": decimal_to_hex(Decimal(tx['gas'])),
                    "nonce": decimal_to_hex(Decimal(tx['nonce'])),
                    "to": str(Web3.to_checksum_address(tx['to'])) if len(str(tx['to'])) > 30 else None,
                    "value": decimal_to_hex(Decimal(tx['value'])),
                    "maxFeePerGas": decimal_to_hex(Decimal(tx['maxFeePerGas'])),
                    "maxPriorityFeePerGas": decimal_to_hex(Decimal(tx['maxPriorityFeePerGas'])),
                }
            elif tx['type'] in ["0x0", 0, '0',"0x1", 1, '1']:
                tx_dict = {
                    "data": tx['input'],
                    "from": str(Web3.to_checksum_address(tx['from'])),
                    "gas": decimal_to_hex(Decimal(tx['gas'])),
                    "gasPrice": decimal_to_hex(Decimal(tx['gasPrice'])),
                    "nonce": decimal_to_hex(Decimal(tx['nonce'])),
                    "to": str(Web3.to_checksum_address(tx['to'])) if len(str(tx['to'])) > 30 else None,
                    "value": decimal_to_hex(Decimal(tx['value'])),
                }
            else:
                raise Exception(f"Not supported: {tx['type']}")


            if tx['need_inf_bal']:
                eth.hardhat_setBalance(
                    tx_dict['from'],
                    "0xffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff",
                    web3_url=local_web3_url
                )

            local_tx_hash = eth.eth_sendTransaction(
                tx_dict, web3_url=local_web3_url
            )
            local_tx_hash_to_tx_hash[local_tx_hash] = tx_hash
            tx_hash_to_local_tx_hash[tx_hash] = local_tx_hash
            
            if tx['need_inf_bal']:
                eth.hardhat_setBalance(
                    tx_dict['from'],
                    decimal_to_hex(Decimal(tx['from_balance'])),
                    web3_url=local_web3_url
                )
            local_tx_hash_list.append(local_tx_hash)

        except requests.RequestException as re:
            logging.exception(re)
            logging.error(f'Block{block_number}({order_id}): Stopped execution due to network problem!')
            return False

        except Exception as e:
            logging.exception(e)
            logging.error(f"Block{block_number}({order_id}): Transaction with hash {tx_hash} failed: {e}")
            local_tx_hash_list.append(None)
            
    logging.debug(f"Block{block_number}({order_id}): Sent transactions in {time.time() - start_time:.2f} seconds")

    start_time = time.time()
    logging.debug(f"Block{block_number}({order_id}): Mining block")
    eth.evm_mine(local_web3_url, timeout=20*60) # 10 mins!
    logging.debug(f"Block{block_number}({order_id}): Mined block in {time.time() - start_time:.2f} seconds")

    start_time = time.time()
    logging.debug(f"Block{block_number}({order_id}): Fetching transaction receipts")
    local_tx_receipts = []
    local_tx_balances = []
    for i, local_tx_hash in enumerate(local_tx_hash_list):
        tx = df_tx.iloc[i]
        try:
            if local_tx_hash is None:
                raise Exception(f"Block{block_number}({order_id}): Missing transaction hash")
            # Get the transaction receipt
            receipt = eth.eth_getTransactionReceipt(local_tx_hash, web3_url=local_web3_url)
            if receipt is None:
                raise Exception(f"Block{block_number}({order_id}): Missing transaction receipt")
            local_tx_receipts.append(receipt)

            # Get updated balances
            local_tx_balances.append(hex_to_decimal(eth.eth_getBalance(tx['from'], web3_url=local_web3_url)))
        
        except requests.RequestException as re:
            logging.exception(re)
            logging.error(f'Block{block_number}({order_id}): Stopped execution due to network problem!')
            return False
                
        except Exception as e:
            logging.debug(f"Block{block_number}({order_id}): Failed to fetch receipt for transaction {local_tx_hash}: {e}")
            # When the transaction does not exists
            local_tx_receipts.append({'blockHash': None, 'blockNumber': block_number, 'contractAddress': None, 'cumulativeGasUsed': None, 'effectiveGasPrice': None, 'from': tx['from'], 'gasUsed': None, 'logs': None, 'logsBloom': None, 'status': None, 'to': tx['to'], 'transactionHash': local_tx_hash, 'transactionIndex': None, 'type': tx['type']})
            local_tx_balances.append(None)
    logging.debug(f"Block{block_number}({order_id}): Fetched transaction receipts in {time.time() - start_time:.2f} seconds")
        
    anvil_thread.stop()
    anvil_thread.join()
    

    # Create a dataframe from transaction reciepts 
    df_tx_receipt = pd.DataFrame(local_tx_receipts)
    df_tx_receipt['from_after_balance'] = local_tx_balances
    df_tx_receipt['realHash'] = tx_hash_list
    
    df_order = df_order.reset_index().rename(columns={'index': "order_index"})
    df_tx_receipt = df_order.merge(df_tx_receipt, left_on='order', right_on='realHash').sort_values('order_index')
    df_tx_receipt = df_tx_receipt.drop(columns=['logs', 'logsBloom'])

    if len(df_tx_receipt) > 0:
        logging.info(f"Block{block_number}({order_id}): Time: {time.time()-total_runtime:.2f}s, Transactions: {len(df_tx_receipt['gasUsed'].dropna())}/{len(df_tx_receipt)}, Total Gas Used: {df_tx_receipt['gasUsed'].dropna().apply(hex_to_decimal).sum()}/{df_tx['gas'].apply(hex_to_decimal).sum()}")
        df_tx_receipt.to_csv(result_path, index=False, compression='gzip')
    

def main(
        block_number,
        fork_url,
        abs_path_to_pool,
        # Changed this to list of path so it can support solution executions and so on
        abs_path_to_orders_list, 
        abs_path_to_executions,
        n_threads=1,
        ordering='fifo', # Can bee fees or fifo,
        force=False, # need to force the execution even if the file already exists
        abs_path_to_caches=None,
        disable_gas_limit=True
    ):    

    logging.debug(f"Executing orders for block number: {block_number}")
    
    if fork_url is None:
        fork_url = eth.DEFAULT_WEB3_URL
    
    orders = []
    for order_path in abs_path_to_orders_list:
        order_id = unique_name = order_path.split('_')[-1].split('.')[0]
        if str(block_number) in unique_name:
            order_id = unique_name = unique_name.replace(str(block_number), '')
        result_path = os.path.join(abs_path_to_executions, f"stats_{block_number}_{unique_name}.csv.gz")
        
        # TODO: I need to remove some these function inputs. It's getting out of hand!
        if force: # if force, always add to the list
            orders.append((block_number, order_id, abs_path_to_pool, order_path, result_path, fork_url, ordering, abs_path_to_caches, disable_gas_limit))
        elif not os.path.exists(result_path): # Skip already executed orders
            orders.append((block_number, order_id, abs_path_to_pool, order_path, result_path, fork_url, ordering, abs_path_to_caches, disable_gas_limit))
    
    for order in orders:
        try:
            execute_order(*order)
        except Exception as e:
            logging.exception(f"Block{order[0]}({order[1]}): {e}")
    
    
    if abs_path_to_caches:
        shutil.rmtree(abs_path_to_caches, ignore_errors=True)
