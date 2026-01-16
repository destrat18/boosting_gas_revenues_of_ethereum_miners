# mines a list of transactions using given RPC json server 

import pandas as pd 
import time
import json

from web3 import Web3
from web3.types import HexBytes

from .clean_trace import default_filtered_opcodes, clean_trace # the list of opcode to be filtered out
import src.exec.eth_async as eth
from src.exec.prepocess_vm_logs import inject_hash_to_execution_log

import logging
logger = logging.getLogger(__name__)

import secrets
from web3 import Web3


# we use this address to end the block
# that's how hardhat knows that the tx was the last one and it can split the logs
MAGIC_END_OF_BLOCK_ADDRESS = "0x0214b7DaC86f5552819eB717958664Eae10bB827"
w3 = Web3()

def get_random_account_address(w3=w3):
    # Initialize Web3
    private_key = secrets.token_hex(32)
    account = w3.eth.account.from_key('0x' + private_key)
    return account.address


async def execute_transactions(
        df_tx, 
        tx_hash_list, 
        block_number, 
        remote_web3_url, 
        local_web3_url, 
        block_timestamp
    ):
    


    tx_to_discard = [tx for tx in tx_hash_list if tx not in df_tx['hash'].to_list()]
    # log warnings for discarded tx
    for tx in tx_to_discard:
        logger.warning(f"Warning: tx {tx} is not in the df_tx")
    tx_hash_list = [tx for tx in tx_hash_list if tx in df_tx['hash'].to_list()]


    df_tx = df_tx.set_index('hash').loc[tx_hash_list]


    # Reset hardhat
    await eth.hardhat_reset(json_rpc_url=remote_web3_url, block_number=block_number-1, web3_url=local_web3_url)


    set_timestamp_payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "evm_setNextBlockTimestamp",
        "params": [str(hex(block_timestamp))],
        "id": 1
    })
    
    await eth.eth_post(set_timestamp_payload, web3_url=local_web3_url)
    time.sleep(0.1)
    await eth.evm_setAutomine(False, web3_url=local_web3_url)
    automine_on = await eth.hardhat_getAutomine(web3_url=local_web3_url)
    assert(automine_on == False)

    time.sleep(0.1)
    time.sleep(0.1)



    
    
    # Set block gas limit
    assert(await eth.evm_setBlockGasLimit(max(int(df_tx['gas'].sum()*2), 30_000_000), web3_url=local_web3_url))
    
    
    # Enable impersonation
    start_time = time.time()
    for from_address in df_tx.loc[tx_hash_list]['from'].to_list():
        res = await eth.hardhat_impersonateAccount(
            account=from_address,
            web3_url=local_web3_url
        )
        assert(res)
    logger.info(f"impersonation took {time.time()-start_time}s")
    
    start_time = time.time()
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
            elif tx['type'] in ["0x0", 0, "0x1", 1]:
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
                raise NotImplementedError("Transaction type not supported")
            
            currect_balance = await eth.eth_getBalance(tx_dict['from'], web3_url=local_web3_url)
            assert((await eth.hardhat_setBalance(tx_dict['from'], hex(pow(2,100)-1), web3_url = local_web3_url))==True)
            
            local_tx_hash = await eth.hardhat_sendTransaction(tx_dict, web3_url=local_web3_url)
            local_tx_hash = HexBytes(local_tx_hash)

            await eth.hardhat_setBalance(tx_dict['from'], currect_balance, web3_url = local_web3_url)
            local_tx_hash_list.append(local_tx_hash)
            
        except Exception as e:
            e = f"execute_transactions: {e}"
            logger.error(e)
            local_tx_hash_list.append(None)
    logger.info(f"sending transactions took {time.time()-start_time}s")
            
    # now we create the fake transaction that will end the block
    # first, impersonate the MAGIC_END_OF_BLOCK_ADDRESS 
    res = await eth.hardhat_impersonateAccount(
        account=MAGIC_END_OF_BLOCK_ADDRESS,
        web3_url=local_web3_url
    )
    assert(res)

    random_to_address = get_random_account_address().lower()
    tx_dict = {
        "data": "0x",
        "from": Web3.to_checksum_address(MAGIC_END_OF_BLOCK_ADDRESS),
        "gas": 21000,
        "nonce": 0,
        "to": Web3.to_checksum_address(random_to_address),
        "value": 1,
        "maxFeePerGas": 2137489314000,
        "maxPriorityFeePerGas": 2137489314000,
    }
    currect_balance = await eth.eth_getBalance(tx_dict['from'], web3_url=local_web3_url)
    assert(await eth.hardhat_setBalance(tx_dict['from'], hex(pow(2,100)-1), web3_url = local_web3_url)==True)
    local_tx_hash = await eth.hardhat_sendTransaction(tx_dict, web3_url=local_web3_url)
    local_tx_hash = HexBytes(local_tx_hash)
    # await eth.hardhat_setBalance(tx_dict['from'], currect_balance, web3_url = local_web3_url)
    # local_tx_hash_list.append(local_tx_hash) # we do not append it as it is a fake transaction
    logger.info(f"logs will be saved to vm_log_{random_to_address}.json")

    local_tx_receipts = []
    local_tx_traces = []
    local_tx_balances = []
    start_time = time.time()

    logger.info("Mining starts!")   
    await eth.evm_mine(local_web3_url)
    logger.info(f"Mining ended in {time.time()-start_time}s!")
    
    time_start = time.time()
    for i, local_tx_hash in enumerate(local_tx_hash_list):
        tx = df_tx.iloc[i]

        try:
            local_tx_hash = local_tx_hash.hex()

            max_tries = 3
            tried_times = 0
            while True:
                try:
                    to_append = await eth.hardhat_getTransactionReceipt(local_tx_hash, web3_url=local_web3_url)
                    local_tx_receipts.append(to_append)
                    break
                except Exception as e:
                    if tried_times > max_tries:
                        raise e
                    tried_times += 1
                    logger.error(f"execute_transactions: local_w3.eth.get_transaction_receipt: {e}")
                    continue
            
            local_tx_traces.append([])

            local_tx_balances.append(int(await eth.eth_getBalance(tx['from'], block_number=hex(block_number), web3_url=local_web3_url), 16))
        
        except Exception as e:
            e = f"execute_transactions: {e}"
            logger.error(e)
            local_tx_receipts.append({
                'blockHash': None, 
                'blockNumber': block_number, 
                'contractAddress': None, 
                'cumulativeGasUsed': None, 
                'effectiveGasPrice': None, 
                'from': tx['from'], 
                'gasUsed': None, 
                'logs': None, 
                'logsBloom': None, 
                'status': None, 
                'to': tx['to'], 
                'transactionHash': local_tx_hash, 
                'transactionIndex': None, 
                'type': tx['type']
            })
            local_tx_traces.append([])
            local_tx_balances.append(None)
    logger.info(f"getting receipts took {time.time()-time_start}s")
    
    for i, tx in enumerate(local_tx_receipts):
        if tx is None:
            logger.warning(f"execute_transactions: tx_receipt is None for {local_tx_hash_list[i]}")
            local_tx_receipts[i] = {
                'blockHash': None, 
                'blockNumber': block_number, 
                'contractAddress': None, 
                'cumulativeGasUsed': None, 
                'effectiveGasPrice': None, 
                'from': df_tx.loc[tx_hash_list[i]]['from'], 
                'gasUsed': None, 
                'logs': None, 
                'logsBloom': None, 
                'status': None, 
                'to': df_tx.loc[tx_hash_list[i]]['to'], 
                'transactionHash': local_tx_hash_list[i], 
                'transactionIndex': None, 
                'type': df_tx.loc[tx_hash_list[i]]['type']
            }

    df_tx_receipt = pd.DataFrame(local_tx_receipts)
    df_tx_receipt['trace'] = local_tx_traces
    df_tx_receipt['trace'] = df_tx_receipt['trace'].apply(lambda x: clean_trace(str(x)))
    df_tx_receipt['from_after_balance'] = local_tx_balances
    df_tx_receipt['realHash'] = tx_hash_list
    




    result = df_tx_receipt
    result = {
        'df_tx_receipt': df_tx_receipt,
        'where_is_log_saved': f"vm_log_{random_to_address}.json"
    }
    return (True, result)