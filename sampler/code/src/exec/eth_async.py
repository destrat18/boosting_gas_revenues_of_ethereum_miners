import aiohttp
import json
import time
import random
from functools import lru_cache
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type, AsyncRetrying, wait_fixed
from typing import Any, Optional
import asyncio

import logging
logger = logging.getLogger(__name__)


log_file_name = "eth_requests.log"
log_file = open(log_file_name, "a")

random.seed(time.time())



INF_WEB3_URL_LIST = [
]

INF_WEB3_URL_LIST = [
]

DEFAULT_WEB3_URL = None

def get_remote_api():

    # Use the default web3 url
    if DEFAULT_WEB3_URL:
        return DEFAULT_WEB3_URL
    
    return random.choice(INF_WEB3_URL_LIST)

# INF_WEB3_URL_LIST = QN_WEB3_URL_LIST # TODO: revert to the previous list


class NoRetryError(Exception):
    """Error that should not trigger a retry."""
    pass

def should_retry_exception(exception):
    if isinstance(exception, NoRetryError):
        return False
    return isinstance(exception, (
        aiohttp.ClientError,
        aiohttp.ServerTimeoutError,
        aiohttp.ClientResponseError,
        asyncio.TimeoutError,
        Exception
    ))

async def eth_post(payload, web3_url=None, return_error=False):
    web3_url_given = web3_url
    max_attempts = 10
    attempt = 0
    last_exception = None

    while attempt < max_attempts:
        try:
            attempt += 1
            logger.debug(f"Attempt {attempt}")

            if web3_url_given is None:
                
                if DEFAULT_WEB3_URL is None:
                    web3_url = random.choice(INF_WEB3_URL_LIST)
                else:
                    web3_url = DEFAULT_WEB3_URL

            headers = {
                'Content-Type': 'application/json'
            }

            timeout = aiohttp.ClientTimeout(
                total=1000,
                connect=1000,
                sock_connect=1000,
                sock_read=1000
            )

            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(web3_url, headers=headers, data=payload) as response:
                    logger.debug(f"POST (async): {web3_url}")
                    logger.debug(f"PAYLOAD (async): {payload}")
                    logger.debug(f"HEADERS (async): {headers}")
                    logger.debug(f"RESPONSE (async): {response}")
                    logger.debug(f"RESPONSE STATUS (async): {response.status}")

                    if response.status == 200:
                        response_json = await response.json()
                        if 'result' in response_json:
                            return response_json['result']
                        elif "error" in response_json:
                            if return_error:
                                return response_json
                            raise NoRetryError(response_json['error'])
                        else:
                            if return_error:
                                return response_json
                            raise NoRetryError(f"Unexpected response format: {response_json}")
                    else:
                        logger.error(f"POST (async): {web3_url}")
                        logger.error(f"PAYLOAD (async): {payload}")
                        logger.error(f"HEADERS (async): {headers}")
                        logger.error(f"RESPONSE (async): {response}")
                        logger.error(f"RESPONSE STATUS (async): {response.status}")

                        raise aiohttp.ClientResponseError(
                            response.request_info,
                            response.history,
                            status=response.status
                        )

        except Exception as e:
            last_exception = e
            logger.error(f"POST (async): {web3_url}, payload: {payload}, headers: {headers}, error: {e}, attempt: {attempt}")
            if should_retry_exception(e):
                if attempt < max_attempts:
                    await asyncio.sleep(1)  # Wait 1 second between retries
                    continue
            raise e

    raise last_exception

# async def eth_post(payload, web3_url=None, return_error=False):
#     if web3_url == None:
#         web3_url = random.choice(INF_WEB3_URL_LIST)

#     headers = {
#         'Content-Type': 'application/json'
#     }

#     timeout = aiohttp.ClientTimeout(
#         total=1000000,          # 5 minutes total
#         connect=1000000,         # connection timeout
#         sock_connect=1000000,    # socket connect timeout
#         sock_read=1000000        # socket read timeout
#     )

#     async with aiohttp.ClientSession(timeout=timeout) as session:

#         log_file.write(f"POST: {web3_url}\n")
#         log_file.write(f"PAYLOAD: {payload}\n")
#         log_file.write(f"HEADERS: {headers}\n")
#         # flush the buffer
#         log_file.flush()


#         async with session.post(web3_url, headers=headers, data=payload) as response:
#             if response.status == 200:
#                 response_json = await response.json()
#                 if 'result' in response_json:
#                     return response_json['result']
#                 elif "error" in response_json:
#                     raise Exception(response_json['error'])
#                 else:
#                     if return_error:
#                         return response_json
#                     raise Exception(response)
#             else:
#                 raise aiohttp.ClientResponseError(
#                     response.request_info,
#                     response.history,
#                     status=response.status
#                 )

async def eth_newBlockFilter(web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "eth_newBlockFilter",
        "params": [],
        "id": 67
    })
    return await eth_post(payload, web3_url)

async def eth_newPendingTransactionFilter(web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "eth_newPendingTransactionFilter",
        "params": [],
        "id": 67
    })
    return await eth_post(payload, web3_url)

async def eth_getFilterChanges(filter_id, web3_url=None):
    payload = json.dumps({
        "method": "eth_getFilterChanges",
        "params": [filter_id],
        "id": 1,
        "jsonrpc": "2.0"
    })
    return await eth_post(payload, web3_url)

async def eth_getTransactionByHash(tx_hash, web3_url=None):
    payload = json.dumps({
        "method": "eth_getTransactionByHash",
        "params": [tx_hash],
        "id": 1,
        "jsonrpc": "2.0"
    })
    return await eth_post(payload, web3_url)

async def eth_estimateGas(tx, block_number, web3_url=None):
    payload = json.dumps({
        "method": "eth_estimateGas",
        "params": [tx, block_number],
        "id": 1,
        "jsonrpc": "2.0"
    })
    return await eth_post(payload, web3_url, return_error=True)

async def eth_getTransactionReceipt(tx_hash, web3_url=None):
    payload = json.dumps({
        "method": "eth_getTransactionReceipt",
        "params": [tx_hash],
        "id": 1,
        "jsonrpc": "2.0"
    })
    return await eth_post(payload, web3_url)

async def eth_blockNumber(web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "eth_blockNumber",
        "params": [],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def eth_getBlockByNumber(blockNumber, transaction_detail_flag=False, web3_url=None):
    if isinstance(blockNumber, int):
        blockNumber = hex(blockNumber)
    
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "eth_getBlockByNumber",
        "params": [str(blockNumber), transaction_detail_flag],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def eth_getBlockByHash(blockHash, transaction_detail_flag=False, web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "eth_getBlockByHash",
        "params": [blockHash, transaction_detail_flag],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def eth_getCode(account_address, web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "eth_getCode",
        "params": [account_address, "latest"],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def eth_getBalance(account_address, block_number="latest", web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "eth_getBalance",
        "params": [account_address, block_number],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def eth_getTransactionCount(account_address, block_number="latest", web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "eth_getTransactionCount",
        "params": [account_address, block_number],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def eth_getBlockReceipts(blockNumber, web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "eth_getBlockReceipts",
        "params": [blockNumber],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def txpool_content(web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "txpool_content",
        "params": [],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def trace_call(tx, block_number, web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "trace_call",
        "params": [tx, ["trace"], block_number],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def eth_debug_traceTransaction(tx_hash, tracerConfig=[], web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "debug_traceTransaction",
        "params": [tx_hash, tracerConfig],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def etherscan_contract_getsourcecode(account_address):
    headers = {
        'Content-Type': 'application/json'
    }
    params = {
        "module": "contract",
        "action": "getsourcecode",
        "address": account_address,
        "apikey": random.choice(ETHERSCAN_TOKEN_LIST)
    }
    
    async with aiohttp.ClientSession() as session:
        async with session.get(ETHER_API_URL, headers=headers, params=params) as response:
            if response.status == 200:
                response_json = await response.json()
                if response_json['message'] != 'OK':
                    raise aiohttp.ClientResponseError(
                        response.request_info,
                        response.history,
                        status=response.status
                    )
                return response_json['result'][0]
            else:
                raise aiohttp.ClientResponseError(
                    response.request_info,
                    response.history,
                    status=response.status
                )

async def anvil_mine(web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "anvil_mine",
        "params": [],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def evm_mine(web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "evm_mine",
        "params": [],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def hardhat_reset(json_rpc_url, block_number, web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "hardhat_reset",
        "params": [{
            "forking": {
                "jsonRpcUrl": json_rpc_url,
                "blockNumber": block_number,
            }
        }],
        "id": 1
    })
    return await eth_post(payload, web3_url)


async def hardhat_getTransactionReceipt(tx_hash, web3_url=None):    
    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "eth_getTransactionReceipt",
    "params": [tx_hash],
    "id": 1
    })

    return await eth_post(payload, web3_url)


async def hardhat_getAutomine(web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "hardhat_getAutomine",
        "params": [],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def hardhat_impersonateAccount(account: list, web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "hardhat_impersonateAccount",
        "params": [account],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def evm_setAutomine(automine, web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "evm_setAutomine",
        "params": [automine],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def evm_setBlockGasLimit(BlockGasLimit, web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "evm_setBlockGasLimit",
        "params": [BlockGasLimit],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def hardhat_setBalance(address, balance, web3_url=None):
    if isinstance(balance, int):
        balance = hex(balance)
        
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "hardhat_setBalance",
        "params": [address, balance],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def anvil_reset(web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "anvil_reset",
        "params": [],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def anvil_loadState(state, web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "anvil_loadState",
        "params": [state],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def anvil_dumpState(web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "anvil_dumpState",
        "params": [],
        "id": 1
    })
    return await eth_post(payload, web3_url)

async def eth_trace_block(block_number, web3_url=None):
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "trace_block",
        "params": [block_number],
        "id": 1
    })
    return await eth_post(payload, web3_url)


async def hardhat_sendTransaction(tx_data, web3_url=None, timeout=30):    
    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "eth_sendTransaction",
    "params": [tx_data],
    "id": 1
    })
    
    return await eth_post(payload, web3_url)
