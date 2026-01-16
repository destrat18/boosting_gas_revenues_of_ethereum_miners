
import requests, json, random
import time
from functools import lru_cache
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type, wait_fixed
import copy
import uuid
import threading 

random_lock = threading.Lock()


import logging
from urllib.parse import urljoin
logger = logging.getLogger(__name__)

random.seed(time.time())

TX_FILTER_ID = "0xdd893de3a09a4cceebc7894f568ab10b"

LOCAL_WEB_URL = []

FILTER_WEB3_URL_LIST = QN_WEB3_URL_LIST = [

    ]

ETHER_API_URL = "XXXX"

ETHERSCAN_TOKEN_LIST = [

    ]

INF_WEB3_URL_LIST = [
 
]

# If this parameter is set, we will always use this url. If not, we can random among current infura urls
DEFAULT_WEB3_URL = None

# INF_WEB3_URL_LIST = QN_WEB3_URL_LIST # TODO: revert to the previous list



class NoRetryError(Exception):
    """Error that should not trigger a retry."""
    pass

def should_retry_exception(exception):
    retry_exceptions = (
        requests.exceptions.RequestException,
        requests.exceptions.Timeout,
        requests.exceptions.ConnectionError,
        requests.exceptions.HTTPError,
        Exception
    )
    return isinstance(exception, retry_exceptions) and not isinstance(exception, NoRetryError)

def get_random_web3_url(exclude_urls=None):
    available_urls = INF_WEB3_URL_LIST if exclude_urls is None else [url for url in INF_WEB3_URL_LIST if url not in exclude_urls]
    if not available_urls:
        # If we've tried all URLs, reset the list
        available_urls = INF_WEB3_URL_LIST

    # random is not thread safe     
    g_mutex = threading.Lock()
    g_mutex.acquire()
    current_time = time.time()
    new_url = random.choice(available_urls)
    g_mutex.release()

    logger.debug(f"Current time: {current_time}, Using URL: {new_url}")
    return new_url


def eth_post(payload, web3_url=None, return_error=False, timeout=30):
    random_call_id = uuid.uuid4().hex
    # Store the original web3_url value
    original_web3_url = web3_url
    logger.debug(f"uuid={random_call_id}, original_web3_url={original_web3_url}")
    
    max_attempts = 10
    attempt = 0
    last_exception = None
    tried_urls = set()

    while attempt < max_attempts:
        try:
            if original_web3_url is not None:
                current_url = original_web3_url
                logger.debug(f"uuid={random_call_id} Using provided URL: {current_url}")
            elif DEFAULT_WEB3_URL is not None:
                current_url = DEFAULT_WEB3_URL
                logger.debug(f"uuid={random_call_id} Using default URL: {current_url}")    
            else:
                # Get a new URL that hasn't been tried yet
                current_url = get_random_web3_url(exclude_urls=tried_urls)
                tried_urls.add(current_url)
                logger.debug(f"uuid={random_call_id} Using random URL: {current_url}")


            logger.debug(f"uuid={random_call_id} Attempt {attempt + 1}/{max_attempts} using URL: {current_url}")

            headers = {
                'Content-Type': 'application/json'
            }

            response = requests.request(
                "POST", 
                current_url, 
                headers=headers, 
                data=payload,
                timeout=timeout
            )

            if response.status_code == 200:
                response_json = response.json()
                if 'result' in response_json:
                    return response_json['result']
                elif "error" in response_json:
                    raise NoRetryError(response_json['error'])
                else:
                    if return_error:
                        return response_json
                    raise NoRetryError(response)
            else:
                logger.error(f"Failed to get response from {current_url} with payload: {payload}")
                response.raise_for_status()

        except Exception as e:
            last_exception = e
            if should_retry_exception(e):
                attempt += 1
                if attempt < max_attempts:
                    wait_time = 1
                    logger.debug(f"Attempt {attempt} failed with URL {current_url}, trying different URL in {wait_time} seconds...")
                    time.sleep(wait_time)
                continue
            else:
                raise e

    # If we've exhausted all attempts, raise the last exception
    raise last_exception

def eth_get(url_path, base_url, headers=None, return_raw_json=False, return_error=False, timeout=30):
    random_call_id = uuid.uuid4().hex
    original_base_url = base_url
    logger.debug(f"uuid={random_call_id}, base_url={original_base_url}")

    max_attempts = 10
    attempt = 0
    last_exception = None
    tried_urls = set()

    while attempt < max_attempts:
        try:

            full_url = urljoin(base_url, url_path)
            logger.debug(f"uuid={random_call_id} Attempt {attempt + 1}/{max_attempts} using URL: {full_url}")

            if headers is None:
                headers = {
                    'Content-Type': 'application/json'
                }

            response = requests.get(
                full_url,
                headers=headers,
                timeout=timeout
            )

            if response.status_code == 200:
                response_json = response.json()
                
                if return_raw_json:
                    return response_json
                elif 'result' in response_json:
                    return response_json['result']
                elif "error" in response_json:
                    raise NoRetryError(response_json['error'])
                else:
                    if return_error:
                        return response_json
                    raise NoRetryError(response)
            else:
                logger.error(f"Failed to get response from {full_url}")
                response.raise_for_status()

        except Exception as e:
            last_exception = e
            if should_retry_exception(e):
                attempt += 1
                if attempt < max_attempts:
                    wait_time = 1
                    logger.debug(f"Attempt {attempt} failed with URL {full_url}, trying different URL in {wait_time} seconds...")
                    time.sleep(wait_time)
                continue
            else:
                raise e

    raise last_exception

def eth_newBlockFilter(web3_url=None):
    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "eth_newBlockFilter",
    "params": [],
    "id": 67
    })

    return eth_post(payload, web3_url)

def eth_newPendingTransactionFilter(web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "eth_newPendingTransactionFilter",
    "params": [],
    "id": 67
    })

    return eth_post(payload, web3_url)


def eth_getFilterChanges (filter_id, web3_url=None):

    payload = json.dumps({
    "method": "eth_getFilterChanges",
    "params": [
        filter_id
    ],
    "id": 1,
    "jsonrpc": "2.0"
    })

    return eth_post(payload, web3_url)


def eth_getTransactionByHash(tx_hash, web3_url=None):

    payload = json.dumps({
    "method": "eth_getTransactionByHash",
    "params": [
        tx_hash
    ],
    "id": 1,
    "jsonrpc": "2.0"
    })
    
    return eth_post(payload, web3_url)

def eth_estimateGas(tx, block_number, web3_url=None):

    payload = json.dumps({
    "method": "eth_estimateGas",
    "params": [
        tx,
        block_number
    ],
    "id": 1,
    "jsonrpc": "2.0"
    })
    
    return eth_post(payload, web3_url, return_error=True)



def eth_getTransactionReceipt(tx_hash, web3_url=None):

    payload = json.dumps({
    "method": "eth_getTransactionReceipt",
    "params": [
        tx_hash
    ],
    "id": 1,
    "jsonrpc": "2.0"
    })
    
    return eth_post(payload, web3_url)

def eth_blockNumber(web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "eth_blockNumber",
    "params": [],
    "id": 1
    })

    return eth_post(payload, web3_url)


def eth_getBlockByNumber(blockNumber, transaction_detail_flag=False, web3_url=None):
    
    try:
        blockNumber = int(blockNumber)
        blockNumber = hex(blockNumber)
    except:
        pass        

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "eth_getBlockByNumber",
    "params": [str(blockNumber),transaction_detail_flag],
    "id": 1
    })

    return eth_post(payload, web3_url)

def eth_getBlockByHash(blockHash, transaction_detail_flag=False, web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "eth_getBlockByHash",
    "params": [blockHash,transaction_detail_flag],
    "id": 1
    })

    return eth_post(payload, web3_url)

def eth_getCode(account_address, web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "eth_getCode",
    "params": [account_address,"latest"],
    "id": 1
    })

    return eth_post(payload, web3_url)

# @lru_cache(ssmaxsize=None)
def eth_getBalance(account_address, block_number="latest", web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "eth_getBalance",
    "params": [account_address, block_number],
    "id": 1
    })

    return eth_post(payload, web3_url)

# @lru_cache(maxsize=None)
def eth_getTransactionCount(account_address, block_number="latest", web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "eth_getTransactionCount",
    "params": [account_address, block_number],
    "id": 1
    })

    return eth_post(payload, web3_url)

def eth_getBlockReceipts(blockNumber, web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "eth_getBlockReceipts",
    "params": [blockNumber],
    "id": 1
    })

    return eth_post(payload, web3_url)

def txpool_content(web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "txpool_content",
    "params": [],
    "id": 1
    })

    return eth_post(payload, web3_url)


def trace_call(tx, block_number, web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "trace_call",
    "params": [
        tx,
        [
            "trace"
        ],
        block_number,

    ],
    "id": 1
    })

    return eth_post(payload, web3_url)


def eth_debug_traceTransaction(tx_hash, tracerConfig=[], web3_url=None):
    
    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "debug_traceTransaction",
    "params": [tx_hash, tracerConfig],
    "id": 1
    })

    return eth_post(payload, web3_url)

def etherscan_contract_getsourcecode(account_address):
    
    headers = {
    'Content-Type': 'application/json'
    }

    params = {
        "module": "contract",
        "action": "getsourcecode",
        "address": account_address,
        "apikey": random.choice(ETHERSCAN_TOKEN_LIST) 
    }

    response = requests.get(ETHER_API_URL, headers=headers, params=params)

    if response.status_code==200:
        if response.json()['message'] != 'OK':
           response.raise_for_status() 

        return response.json()['result'][0]
    else:
        response.raise_for_status()

def anvil_mine(web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "anvil_mine",
    "params": [],
    "id": 1
    })

    return eth_post(payload, web3_url)

def evm_mine(web3_url=None, timeout=30):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "evm_mine",
    "params": [],
    "id": 1
    })

    return eth_post(payload, web3_url=web3_url, timeout=timeout)

def hardhat_reset(json_rpc_url, block_number, web3_url=None):
    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "hardhat_reset",
    "params": [
        {
            "forking": {
                "jsonRpcUrl": json_rpc_url,
                "blockNumber": block_number,
            },
        },
    ],
    "id": 1
    })

    return eth_post(payload, web3_url)

def hardhat_getAutomine(web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "hardhat_getAutomine",
    "params": [],
    "id": 1
    })

    return eth_post(payload, web3_url)

def hardhat_impersonateAccount(account: list, web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "hardhat_impersonateAccount",
    "params": [account],
    "id": 1
    })

    return eth_post(payload, web3_url)

def evm_setAutomine(automine, web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "evm_setAutomine",
    "params": [automine],
    "id": 1
    })

    return eth_post(payload, web3_url)


def evm_setBlockGasLimit(BlockGasLimit, web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "evm_setBlockGasLimit",
    "params": [BlockGasLimit],
    "id": 1
    })

    return eth_post(payload, web3_url)

def hardhat_setBalance(address, balance, web3_url=None):
    
    if type(balance) == int:
        balance = hex(balance)

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "hardhat_setBalance",
    "params": [address, balance],
    "id": 1
    })

    return eth_post(payload, web3_url)

def anvil_reset(web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "anvil_reset",
    "params": [],
    "id": 1
    })

    return eth_post(payload, web3_url)

def anvil_loadState(state, web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "anvil_loadState",
    "params": [state],
    "id": 1
    })

    return eth_post(payload, web3_url)


def anvil_dumpState(web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "anvil_dumpState",
    "params": [],
    "id": 1
    })

    return eth_post(payload, web3_url)


def eth_trace_block(block_number, web3_url=None):
    
    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "trace_block",
    "params": [block_number],
    "id": 1
    })

    return eth_post(payload, web3_url)


def evm_setNextBlockTimestamp(block_timestamp, web3_url=None):
    

    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "evm_setNextBlockTimestamp",
    "params": [str(hex(block_timestamp))],
    "id": 1
    })

    return eth_post(payload, web3_url)


def eth_sendTransaction(tx_data, web3_url=None):    
    payload = json.dumps({
    "jsonrpc": "2.0",
    "method": "eth_sendTransaction",
    "params": [tx_data],
    "id": 1
    })
    
    return eth_post(payload, web3_url)

def eth_chainId(web3_url=None):
    payload = json.dumps({
        "method": "eth_chainId",
        "params": [],
        "id": 1,
        "jsonrpc": "2.0"
    })
    return eth_post(payload, web3_url)



def blocknative_get_blob_data(blob_hash):
    base_url = f"XXXX"
    url_path = f"v1/blob/{blob_hash}"
    
    headers = {
        'Content-Type': 'application/json'
    }
    time.sleep(random.uniform(0.1, 0.5))
    return eth_get(url_path=url_path, headers=headers, base_url=base_url, return_raw_json=True)
