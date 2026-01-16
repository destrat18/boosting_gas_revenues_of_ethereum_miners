import os, threading, time, sys
import argparse, random

import pandas as pd
import queue
import socket
import subprocess
from contextlib import closing
from rlp import encode

from web3 import Web3, HTTPProvider
from web3.types import HexBytes
from web3.datastructures import AttributeDict
from eth_utils import to_bytes

import logging
logger = logging.getLogger(__name__)

from src import eth
from .clean_trace import default_filtered_opcodes, clean_trace # the list of opcode to be filtered out

###
#   The purpose of this code is to provide functionlies for transaction exections in EVM
###

def calculate_next_base_fee(current_base_fee, current_gas_used, gas_target):
    """
    Calculate the base gas fee for the next block in Ethereum.

    Parameters:
    current_base_fee (int): The base fee of the current block.
    current_gas_used (int): The total gas used in the current block.
    gas_target (int): The target gas usage per block.

    Returns:
    int: The base fee for the next block.
    """
    # Calculate the gas delta
    gas_delta = current_gas_used - gas_target

    # Calculate the base fee adjustment factor
    adjustment_factor = gas_delta / gas_target / 8

    # Calculate the next base fee
    next_base_fee = current_base_fee * (1 + adjustment_factor)

    # Ensure the base fee is at least 1 (to avoid zero fee)
    next_base_fee = max(1, int(next_base_fee))
    return next_base_fee


def find_free_port():
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
        s.bind(('', 0))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return s.getsockname()[1]


def execute_transactions(
        df_tx, 
        tx_hash_list, 
        block_number, 
        remote_web3_url, 
        local_web3_url):
    
    start_time = time.time()
    stats = {}
    # Debug
    tx_hash_list = tx_hash_list
    df_tx = df_tx.set_index('hash').loc[tx_hash_list]

    # Hardhat reference: XXXX
    # play with Hardhat
    local_w3 = Web3(HTTPProvider(local_web3_url))
    remote_w3 = Web3(HTTPProvider(remote_web3_url))

    # Reset hardhat to the current block number
    eth.hardhat_reset(
        json_rpc_url=remote_web3_url, 
        block_number=block_number-1, 
        web3_url=local_web3_url
    )

    # Turn off automine
    eth.evm_setAutomine(False, web3_url=local_web3_url)
    assert(eth.hardhat_getAutomine(web3_url=local_web3_url)==False)
    
    # set Block gas limit
    assert(eth.evm_setBlockGasLimit(
        max(int(df_tx['gas'].sum()*2), 30_000_000), 
        web3_url=local_web3_url)
    )
    
    # Enable impersonate since we don't have signatures
    for from_address in df_tx.loc[tx_hash_list]['from'].to_list():
        res = eth.hardhat_impersonateAccount(
            account=from_address,
            web3_url=local_web3_url
        )
        assert(res)
    
    # TODO make it faster by filtering df_tx first based on the hash list
    # Send transactions one by one
    local_tx_hash_list = []
    for tx_hash, tx in df_tx.iterrows():
        try:
            if tx['type'] in ["0x2", 2]:
                tx_dict = {
                    "data": tx['input'],
                    "from": Web3.to_checksum_address(tx['from']),
                    "gas": int(tx['gas']),
                    "nonce": int(tx['nonce']),
                    "to": Web3.to_checksum_address(tx['to']),
                    "value": int(tx['value']),
                    "maxFeePerGas": int(tx['maxFeePerGas']),
                    "maxPriorityFeePerGas": int(tx['maxPriorityFeePerGas']),
                } 
            elif tx['type'] in ["0x0", 0]:
                tx_dict = {
                    "data": tx['input'],
                    "from": Web3.to_checksum_address(tx['from']),
                    "gas": int(tx['gas']),
                    "gasPrice": int(tx['gasPrice']),
                    "nonce": int(tx['nonce']),
                    "to": Web3.to_checksum_address(tx['to']),
                    "value": int(tx['value']),
                }
            else:
                raise Exception(f"Not supported: {tx['type']}")
            
            
            # Set the balance to high number
            # We do this to go around hardhat's stupid constraints
            # TODO Replace it with from balance
            currect_balance = eth.eth_getBalance(tx_dict['from'], web3_url=local_web3_url)
            assert(
                eth.hardhat_setBalance(
                    tx_dict['from'], 
                    hex(pow(2,256)-1), 
                    web3_url = local_web3_url
                ) == True
            )

            local_tx_hash = local_w3.eth.send_transaction(tx_dict)
                                                     
            # Set the balance to the correct value
            eth.hardhat_setBalance(
                tx_dict['from'], 
                hex(int(tx['from_balance'])), 
                web3_url = local_web3_url
            )

            local_tx_hash_list.append(local_tx_hash)
            
                
        except Exception as e:
            logger.error(e)
            local_tx_hash_list.append(None)

    # Mine the new block
    local_tx_receipts = []
    local_tx_traces = []
    local_tx_balances = []

    stats['pre_time']=time.time()-start_time
    start_time = time.time()
    
    logger.error("Mining starts!")
    eth.evm_mine(local_web3_url)
    logger.error(f"Mining ended in {time.time()-start_time}s!")
    
    stats['mine_time']=time.time()-start_time
    start_time = time.time()
    
    
    # retrieve all receipts
    for i, local_tx_hash in enumerate(local_tx_hash_list):
        tx = df_tx.iloc[i]
        try:
            local_tx_hash = local_tx_hash.hex()
            # Get the transaction receipt
            local_tx_receipts.append(local_w3.eth.get_transaction_receipt(local_tx_hash))
            
            # Get the running trace
            # XXXX
            # XXXX
            
            #local_tx_traces.append(eth.eth_debug_traceTransaction(local_tx_hash,{ "disableMemory": True, "disableStack": True, "disableStorage": False},web3_url=local_web3_url)['structLogs'])
            # TODO: revert this
            local_tx_traces.append([]) # eth.eth_debug_traceTransaction(local_tx_hash,{ "disableMemory": True, "disableStack": True, "disableStorage": False},web3_url=local_web3_url)['structLogs'])


            # Get updated balances
            local_tx_balances.append(int(eth.eth_getBalance(tx['from'], block_number=hex(block_number), web3_url=local_web3_url), 16))
        
        except Exception as e:
            # When the transaction does not exists
            local_tx_receipts.append({'blockHash': None, 'blockNumber': block_number, 'contractAddress': None, 'cumulativeGasUsed': None, 'effectiveGasPrice': None, 'from': tx['from'], 'gasUsed': None, 'logs': None, 'logsBloom': None, 'status': None, 'to': tx['to'], 'transactionHash': local_tx_hash, 'transactionIndex': None, 'type': tx['type']})
            local_tx_traces.append([])
            local_tx_balances.append(None)
            
            
            
            
    # Create a dataframe from transaction reciepts 
    df_tx_receipt = pd.DataFrame(local_tx_receipts)

    # print(df_tx_receipt)
    # local_tx_traces_cleaned = clean_trace(df_tx_receipt))
    # df_tx_receipt['trace'] = local_tx_traces_cleaned

    # apply cleat_trace to each df_tx_receipt['trace'] and replace: 
    df_tx_receipt['trace'] = local_tx_traces
    
    # TODO revert comment 
    df_tx_receipt['trace'] = df_tx_receipt['trace'].apply(lambda x: clean_trace(str(x)))

    df_tx_receipt['from_after_balance'] = local_tx_balances

    # print(df_tx_receipt)

    df_tx_receipt['realHash'] = tx_hash_list

    stats['post_time']=time.time()-start_time
    

    return df_tx_receipt, stats



# This function is just for test to see if ''execute_transactions'' works
def execute_transactions_in_mined_block(
        block_number, 
        local_web3_url, 
        web3_url, 
        pools_dir):
    
    ### Get the block's transctions
    block = eth.eth_getBlockByNumber(block_number, True, web3_url=web3_url)
    df_tx_block = pd.DataFrame(block['transactions'])
    tx_hash_list = None

    for c in ['value', 'gas', 'gasPrice', 'nonce', 'transactionIndex']:
        df_tx_block[c] = df_tx_block[c].apply(lambda x: int(x, 16))

    df_tx_block = df_tx_block.sort_values('transactionIndex')

    ### Execute first i transctions of the block
    i = 23
    df_tx = df_tx_block.head(i)
    # df_tx = df_tx_block
    tx_hash_list = list(df_tx['hash'])
    logger.info(f'Block {block_number}: Checking {len(df_tx)} txs')

    start_time = time.time()
    # Execute them in local 
    df_tx_receipt_local = execute_transactions(
        df_tx,
        tx_hash_list,
        block_number,
        web3_url,
        local_web3_url
    )
    print(time.time()-start_time)

    # Get the receipts for real on-chain transactions so we can compare
    df_tx_receipt_real = []
    for tx_hash in tx_hash_list:
        df_tx_receipt_real.append(eth.eth_getTransactionReceipt(tx_hash))
    df_tx_receipt_real = pd.DataFrame(df_tx_receipt_real).set_index('transactionHash')
    for c in ['transactionIndex', 'gasUsed']:
        df_tx_receipt_real[c] = df_tx_receipt_real[c].apply(lambda x: int(x, 16))
    df_tx_receipt_real = df_tx_receipt_real.sort_values("transactionIndex")


    # Must comapre the real values and the local values
    # df_ shows gasUsed for both real and local
    df_ = df_tx_receipt_local.reset_index()[['realHash', 'gasUsed']]\
        .merge(
            df_tx_receipt_real[['gasUsed']],
            left_on='realHash', 
            right_index=True, 
            suffixes=('Local', 'Real'))
    
    print((df_['gasUsedLocal']==df_['gasUsedReal']).all())
    print(df_)
    df_.to_csv(f"{block_number}_test.csv")

    # If all the gas values are the same
    if (df_['gasUsedLocal']==df_['gasUsedReal']).all():
        return True
    else:
        print(df_[df_['gasUsedLocal']!=df_['gasUsedReal']])

    return False


import subprocess
import threading

class HardHatNode(threading.Thread):
    
    command = None
    process = None
    
    def __init__(self, port, show_output, config_path):
        threading.Thread.__init__(self)
        self.port = port
        self.show_output = show_output
        self.config_path = config_path
    

    def run(self):
        # Construct the command
        command = ["npx", "hardhat", "node", "--port", str(self.port), "--config", self.config_path]
        self.process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        
        if(self.show_output or True):
            for stdout_line in iter(self.process.stdout.readline, ""):
                logger.info(f"Hardhat({self.port}): {stdout_line.strip()}")
        
    def stop(self):
        self.process.kill()



# Create two queues
ready_queue = queue.Queue()
done_queue = queue.Queue()

class Executer(threading.Thread):
    
    
    command = None
    hardhat_instance = None
    
    def __init__(self, port, show_output, config_path):
        threading.Thread.__init__(self)
        self.port = port
        self.show_output = show_output
        self.config_path = config_path
        self.node = None
    
    
    
    def run(self):
        # First run an instance of the hardhat
        self.hardhat_instance = HardHatNode(self.port, self.show_output, self.config_path)
        self.hardhat_instance.start()
        self.local_web3_url = f"XXXX:{self.port}"
        time.sleep(3)
    
        # Read the queue until it finishes
        while True:
            try:
                # Get an item from the to_run_queue
                order = ready_queue.get()
                
                # logger.info(f"Block {order['block_number']}: Order {order['order_name']} started!, Size: {len(order['tx_hash_list'])}")
                df_exec, stats = execute_transactions(
                    df_tx=order["df_tx"], 
                    tx_hash_list=order["tx_hash_list"], 
                    block_number=order["block_number"],
                    remote_web3_url=order["remote_web3_url"],
                    local_web3_url= self.local_web3_url
                )
                
                # Write the result of the execution
                done_queue.put((order, df_exec, stats))
                ready_queue.task_done()
            
            except Exception as e:
                logger.exception(e)

def process_done_order():
    total_mine_time = 0
    total_pre_time = 0
    total_post_time = 0
    total_orders_count = 0
    start_time = time.time()
    
    while True:
        # Get an item from the read_queue
        order, df_exec, stats = done_queue.get()
        
        if df_exec is None:  # Check for termination signal
            break
        
        
        df_exec = df_order.merge(df_exec, left_on='order', right_on='realHash').sort_values('order_index')

        # drop logs, logsBloom columns
        df_exec = df_exec.drop(columns=['logs', 'logsBloom'])

        df_exec.to_csv(
            order["order_path"].replace(".csv", "_exec.csv"),
            index=False
        )

        # Update the state
        total_orders_count += 1
        total_mine_time += stats['mine_time']
        total_pre_time += stats['pre_time']
        total_post_time += stats['post_time']
                
    
        # logger.info(f"Block {order['block_number']}: {order['order_name']}({order['order_path']}) -> Size: {len(order['tx_hash_list'])}, Pre Time: {stats['pre_time']:.2f}s, Mine Time: {stats['mine_time']:.2f}s, Post Time: {stats['post_time']:.2f}s")
        
        if total_orders_count%5==0:
            logger.info(f"Block {order['block_number']}: #orders: {total_orders_count}, Avg Pre Time: {total_pre_time/total_orders_count:.2f}s, Avg Mine Time: {total_mine_time/total_orders_count:.2f}s, Avg Post Time: {total_post_time/total_orders_count:.2f}s, Total time: {time.time()-start_time:.2f}s")

        
        done_queue.task_done()
    

