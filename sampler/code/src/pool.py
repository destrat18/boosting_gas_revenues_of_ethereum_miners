import time, logging, random, os, threading
import pandas as pd
import numpy as np
from src import eth, sc
import concurrent.futures
import queue, json
from pandarallel import pandarallel
import json
import requests, json, random




# pandarallel.initialize(nb_workers=4)

# tx_hash_queue = queue.Queue()
# tx_queue = queue.Queue()

# WRITE_BATCH_SIZE = 250
# MAX_WORKERS = os.cpu_count()*2

# def read_df_account():
#     df_account = db.read_accounts()
#     if df_account is None:
#         raise Exception('Can not read accounts')
#     return df_account


# def read_df_block():
#     df_block = db.read_blocks()
#     if df_block is None:
#         raise Exception('Can not read blocks!')
    
#     df_block['number'] = df_block['number'].apply(int, base=16)
#     df_block['transactions'] = df_block['transactions'].apply(lambda x:[s.strip()[1:-1] for s in x[1:-1].split(',')])

#     return df_block


# def read_df_balance(block_number=None):
#     df_balance = db.read_balances(block_number)
#     if df_balance is None:
#         raise Exception(f'Balance Pool {block_number} does not found!')
    
#     return df_balance

# # Using filters
# # def listen(loop = True):

# #     current_block_number = int(eth.eth_blockNumber(), 16)
    
# #     # Subscribe new filters
# #     web3_url = random.choice(eth.FILTER_WEB3_URL_LIST)
# #     new_block_filter_id = eth.eth_newBlockFilter(web3_url=web3_url)
# #     new_pending_tx_filter_id = eth.eth_newPendingTransactionFilter(web3_url=web3_url)

# #     while loop:
# #         try:
# #             # Get current block number
# #             block_hash_list = eth.eth_getFilterChanges(new_block_filter_id, web3_url=web3_url)
# #             if len(block_hash_list):
# #                 block_number_list = [int(eth.eth_getBlockByHash(bn)['number'],16) for bn in block_hash_list]
# #                 current_block_number = max(block_number_list)
# #                 logging.info(f'Current Block: {current_block_number}')

# #             # Get update block list
# #             tx_hash_list = eth.eth_getFilterChanges(new_pending_tx_filter_id, web3_url=web3_url)
            
# #             tx_list = []
# #             logging.info(f'Block {current_block_number}: Downloading {len(tx_hash_list)} txs')
# #             # Download tx data in parallel
# #             with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
# #                 future_to_tx_hash = {}
# #                 ## Start creating download jobs ##
# #                 for tx_hash in random.sample(tx_hash_list, min(len(tx_hash_list), 25)):
# #                     future_to_tx_hash[executor.submit(eth.eth_getTransactionByHash, tx_hash, random.choice(eth.FILTER_WEB3_URL_LIST))]=tx_hash
# #                 for future in concurrent.futures.as_completed(future_to_tx_hash):
# #                     try:
# #                         tx_hash = future_to_tx_hash[future]
# #                         tx = future.result()
# #                         if not pd.isnull(tx):
# #                             tx_list.append(tx)
# #                     except Exception as exc:
# #                         logging.exception(exc)

# #             # Store tx data
# #             df_tx = pd.DataFrame(tx_list)
# #             df_tx['block_number_at_request'] = current_block_number
# #             if len(df_tx):
# #                 db.write_txs(df_tx, block_number=current_block_number)
# #                 logging.info(f"Block {current_block_number}: Wrote {len(df_tx)}({len(df_tx[pd.isnull(df_tx.blockHash)])} not mined)")

# #         except Exception as e:
# #             logging.exception(e)

# #             # Switch to new filters
# #             web3_url = random.choice(eth.FILTER_WEB3_URL_LIST)
# #             new_block_filter_id = eth.eth_newBlockFilter(web3_url=web3_url)
# #             new_pending_tx_filter_id = eth.eth_newPendingTransactionFilter(web3_url=web3_url)
    
# #         time.sleep(1)


# Using Mempool
def listen(loop, pools_dir):

    current_block_height = None
    
    while True:
        try:
            request_time = int(time.time())
            block_height_at_request = eth.eth_blockNumber(web3_url=random.choice(eth.INF_WEB3_URL_LIST))
            
            # Only request once for each
            if block_height_at_request == current_block_height:
                time.sleep(1)
                continue

            # This a new a block
            current_block_height = block_height_at_request
            tx_pool = eth.txpool_content(web3_url=random.choice(eth.QN_WEB3_URL_LIST))
            download_time = int(time.time())
            block_height_at_download = eth.eth_blockNumber(web3_url=random.choice(eth.INF_WEB3_URL_LIST))
            
            assert(block_height_at_download==block_height_at_request)

            tx_list = []
            for tx_hash in tx_pool['pending']:
                tx = tx_pool['pending'][tx_hash]
                tx = tx[list(tx.keys())[0]]
                tx['pool_type'] = 'pending'
                tx_list.append(tx)
            
            for tx_hash in tx_pool['queued']:
                # do not add duplicate transaction
                tx = tx_pool['queued'][tx_hash]
                tx = tx[list(tx.keys())[0]]
                tx['pool_type'] = 'queued'
                tx_list.append(tx)
    
            df_tx = pd.DataFrame(tx_list)
            df_tx['request_time'] = request_time
            df_tx['block_height_at_request'] = block_height_at_request
            df_tx['download_time'] = download_time
            df_tx['block_height_at_download'] = block_height_at_download
            
            # This pool blongs to the next block
            target_block_height = int(current_block_height, 16)+1 
            
            df_tx.to_csv(
                os.path.join(pools_dir, f"tx_block_{target_block_height}.csv.raw"),
                index=False
            )

            # Update seen list        
            logging.info(f'Downloaded {len(df_tx)} txs for {target_block_height}')
        except Exception as e:
            logging.exception(e)
            time.sleep(1)

        if not loop:
            break

    

    

# # def listen_eth_tx_pool():

# #     web3_url = random.choice(eth.QN_WEB3_URL_LIST)
# #     # create filter id
# #     tx_filter_id = eth.eth_newPendingTransactionFilter(web3_url)

# #     df_tx_pool = db.read_txs_from_tx_pool()
# #     write_header = False
# #     if df_tx_pool is not None:
# #         current_tx_hash_list = df_tx_pool['hash'].to_list()
# #     else:
# #         write_header = True
# #         current_tx_hash_list = []

# #     while True:

# #         try:

# #             request_time = int(time.time())
# #             block_height_at_request = eth.eth_blockNumber(web3_url=random.choice(eth.INF_WEB3_URL_LIST))
# #             try:
# #                 new_pending_tx_hash_list = eth.eth_getFilterChanges(tx_filter_id, web3_url)
# #             except Exception as e:
# #                 logging.error(e)
# #                 time.sleep(1)
# #                 continue


# #             new_tx_hash_list = []

# #             for tx_hash in new_pending_tx_hash_list:
# #                 if tx_hash not in current_tx_hash_list:
# #                     new_tx_hash_list.append(tx_hash)

            
# #             # write new transactions to db
# #             df = pd.DataFrame({'hash':new_tx_hash_list, 'request_time':request_time, 'block_height_at_request': block_height_at_request})
# #             db.write_txs_to_tx_pool(df, header=write_header)
# #             write_header = False

# #             logging.info(f"{len(new_tx_hash_list)} new transactions added to the pool")
            
# #             # put them in the download queue
# #             for tx_hash in new_tx_hash_list:
# #                 tx_hash_queue.put(tx_hash)


# #             # update current hash transaction list so we don't read it everytime
# #             current_tx_hash_list.extend(new_tx_hash_list)        
        
# #         except Exception as e:
# #             logging.exception(e)

# #         time.sleep(1)


# # def download_tx_by_hash(tx_hash=None):

# #     tx = None
# #     download_time = int(time.time())
# #     block_height_at_download = eth.eth_blockNumber(web3_url=random.choice(eth.INF_WEB3_URL_LIST))
# #     # First check with Infra
# #     try:
# #         tx = eth.eth_getTransactionByHash(tx_hash, web3_url=random.choice(eth.INF_WEB3_URL_LIST))
# #     except Exception as e:
# #         logging.exception(e)

# #     # # Then check with QN        
# #     # if tx is None:
# #     #     try:
# #     #         tx = eth.eth_getTransactionByHash(tx_hash, web3_url=random.choice(eth.QN_WEB3_URL_LIST)) 
# #     #         if tx is not None:
# #     #             print("Quick")   
# #     #     except Exception as e:
# #     #         logging.exception(e)
# #     #         time.sleep(1)

# #     # We might fetch it later
# #     if tx is None:
# #         tx_dict = {c:None if c != 'hash' else tx_hash for c in db.TX_COLUMNS}
# #     else:
# #         tx_dict = {c:tx[c] if c in tx else None for c in db.TX_COLUMNS}
    
# #     tx_dict['download_time'] = download_time
# #     tx_dict['block_height_at_download'] = block_height_at_download

# #     return tx_dict
    

# # def write_txs():

# #     tx_list = []
# #     while True:
# #         tx_list.append(tx_queue.get())
# #         if len(tx_list) >= WRITE_BATCH_SIZE:
# #             df = pd.DataFrame(tx_list)
# #             db.write_txs(df)
# #             logging.info(f"{len(df)} txs were checked ({len(df)-len(df.dropna())} were empty)")
# #             tx_list = []

# # def download_txs_in_pool(loop=False, read_from_queue=False):

# #     write_txs_thread = threading.Thread(target=write_txs)
# #     write_txs_thread.start()

# #     while True:
# #         try:
        
# #             tx_hash_list = []
# #             if not read_from_queue:
# #                 logging.info('Reading from File')    
# #                 ### Find list of transcation that need to be downloaded ###
# #                 df_tx_pool = db.read_txs_from_tx_pool()
# #                 if df_tx_pool is None:
# #                     raise Exception('TX Pool does not found!')
                
# #                 df_tx_pool = df_tx_pool.sort_values('request_time', ascending=True)

# #                 df_tx = db.read_txs()
# #                 if df_tx is None: # This is first time that we run the code
# #                     tx_hash_list = list(set(df_tx_pool['hash']))
# #                 else:
# #                     tx_hash_list = list(set(df_tx_pool['hash'])-set(df_tx['hash']))
# #             else:
# #                 logging.info('Reading from Queue')
# #                 while not tx_hash_queue.empty():
# #                     tx_hash_list.append(tx_hash_queue.get_nowait())
            

# #             # If there is not tx to download, sleep
# #             logging.info(f"downloading {len(tx_hash_list)} txs")
# #             if len(tx_hash_list) == 0:
# #                 time.sleep(1)
# #                 continue

# #             ### Download list of transctions via thread pool ###
# #             with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                
# #                 future_to_index = []
# #                 ## Start creating download jobs ##
# #                 for tx_hash in tx_hash_list:
# #                     future_to_index.append(executor.submit(download_tx_by_hash, tx_hash))

# #                 ## Write them to file when they are finished ##  
# #                 for future in concurrent.futures.as_completed(future_to_index):
# #                     try:
# #                         tx_queue.put(future.result())
# #                     except Exception as exc:
# #                         logging.exception(exc)
        

# #             ### Check if it only need to run once or mutiple times ###     
# #             if not loop:
# #                 break
            
# #         except Exception as e:
# #             logging.exception(e)
# #             time.sleep(1)


# def download_block(block_number):
#     block = eth.eth_getBlockByNumber(blockNumber=block_number, transaction_detail_flag=True)
#     block['receipts'] = []
#     for tx in block['transactions']:
#         block['receipts'].append(eth.eth_getTransactionReceipt(tx['hash']))
#     return block

# def download_blocks_in_pool(loop=False):

#     while True:
#         try:
#             block_number_list = []
#             for f in os.listdir(db.RAW_POOL_DIR):
#                 if f.startswith("tx_block_") and f.endswith(".csv"):
#                     block_number = int(f.split(".")[0].split("_")[-1])
#                     block_number_list.append(block_number)
#             block_number_list = sorted(block_number_list)
            
#             # find all file names for blocks
#             block_number_list = list(range(min(block_number_list)-1, max(block_number_list)+1))
            
#             df_block = db.read_blocks()
#             if df_block is not None:
#                 block_number_list = list(set(block_number_list)-set(list(df_block.number.apply(int, base=16))))

#             logging.info(f"downloading {len(block_number_list)} blocks")
#             with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                
#                 future_to_index = []
#                 # Start the load operations and mark each future with its URL
#                 for block_number in block_number_list:
#                     future_to_index.append(executor.submit(download_block, hex(block_number)))

#                 for future in concurrent.futures.as_completed(future_to_index):
#                     try:
#                         block = future.result()
                        
#                         db.write_blocks(pd.DataFrame([block]))

#                         logging.info(f"Block {int(block['number'], 16)} was downloaded with {len(block['transactions'])} txs")
#                     except Exception as exc:
#                         logging.exception(exc)
#         except Exception as e:
#             logging.exception(e)
        
#         if not loop:
#             break

#         time.sleep(10)


# def download_code(address, codes_dir):
#     account = {
#         'address': address,
#         'is_smart_contract': False,
#         'is_verified': False,
#         'contract_name': None,
#     }
    
#     # check code in the blockchain, if it exists, it means that it's a smart-contract
#     bytecode = eth.eth_getCode(address)

#     with open(os.path.join(codes_dir, f"{address}.bin-runtime"), 'w') as fp:
#         fp.write(bytecode)
#     account['is_smart_contract']= len(bytecode)>2

#     if account['is_smart_contract']:
#         try:
#             resp = eth.etherscan_contract_getsourcecode(address)
#             if resp['ABI'] != "Contract source code not verified":
#                 if resp is not None:
#                     account['is_verified'] = True
#                     account['contract_name'] = resp['ContractName']
#                 #writing the json
#                 with open(os.path.join(codes_dir, f"{address}.json"), 'w') as fp:
#                     json.dump(resp, fp)
                
#                 logging.info(f'Contract {account["contract_name"]}({account["address"]}) is downloaded!')

#             time.sleep(1) # reduce pressure on Etherscan API
            
#         except Exception as e:
#             logging.error(f"Faild to download the code for {address}: {str(e)}")
#             logging.exception(e)

#     with open(os.path.join(codes_dir, f"{address}.summary"), 'w') as fp:
#         json.dump(account, fp)

#     return account

# def download_nonce(address, block_number):

#     try:
#         return int(eth.eth_getTransactionCount(address, hex(block_number)), 16)
#     except Exception as e:
#         logging.exception(e)
    
#     return None

# def download_balance(address, block_number):
#     try:
#         return int(eth.eth_getBalance(address, hex(block_number)), 16)       
#     except Exception as e:
#         logging.exception(e)
    
#     return None

# # Generate current list of downloaded accounts
# def read_account_addresses(codes_path):
#     account_address_list = set([f_name.split(".")[0] for f_name in os.listdir(codes_path)])
#     return account_address_list

# def download_accounts_in_pool(block_number, pools_dir, codes_dir):

#     #####################################
#     ############ Download Code ##########
#     #####################################
#     # More I/O is better than More RAM in Unviersity Servers
#     try:
#         df_tx = pd.read_csv(os.path.join(pools_dir, f"tx_pool_{block_number}.csv"))
#         current_account_address_list = read_account_addresses(codes_dir)
#         all_accounts = set(df_tx['fromaddress'].unique()).union(df_tx['toaddress'].unique())
#         to_be_downloaded_account_address_list = all_accounts - current_account_address_list

#         # for debug
#         # account_address_list = ["0x0000000000771a79d0fc7f3b7fe270eb4498f20b"]
#         if len(to_be_downloaded_account_address_list) > 0:
#             logging.info(f"downloading {len(to_be_downloaded_account_address_list)} accounts for {block_number}")
#             with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
                
#                 future_to_index = {}
#                 # Start the load operations and mark each future with its URL
#                 for address in to_be_downloaded_account_address_list:
#                     future_to_index[executor.submit(download_code, address, codes_dir)] = address

#                 account_list = []   
#                 for future in concurrent.futures.as_completed(future_to_index):
#                     try:
#                         account = future.result()
#                     except Exception as exc:
#                         logging.exception(exc)
#     except Exception as e:
#         logging.exception(e)

#     #####################################
#     ### Download Balance and Nonce ######
#     #####################################
#     # try:
#     #     df_tx_list = []
#     #     for bn in block_number_list:
#     #         if bn <= block_number:
#     #             df_tx_list.append(read_raw_df_tx(bn))
#     #     df_tx = pd.concat(df_tx_list)
#     #     del df_tx_list
#     #     df_tx = df_tx.drop_duplicates('hash')
#     #     df_tx = df_tx[df_tx.blockHash != "blockHash"] # If headers store multiple times

#     #     if db.read_balances(block_number=block_number) == None:
#     #         # find all from accounts
#     #         df_tx_from_acc = df_tx.drop_duplicates('from')[['from']].copy()
#     #         logging.info(f"Downloading {len(df_tx_from_acc)} balances for block {block_number}")
#     #         df_tx_from_acc['balance'] = df_tx_from_acc['from'].parallel_apply(lambda x: download_balance(x, block_number))
#     #         df_tx_from_acc['nonce'] = df_tx_from_acc['from'].parallel_apply(lambda x: download_nonce(x, block_number))
#     #         db.write_balances(df_tx_from_acc, block_number=block_number, mode='w')

#     # except Exception as e:
#     #     logging.exception(e)


# # def generate_pool(block_number):

# #     try:
# #         df_tx_pool = read_df_tx_pool()
# #     except Exception as e:
# #         logging.error(e)
    
# #     df_block = read_df_block()

# #     logging.info(f'Generating tx pool for block {block_number}')

# #     seen_tx_hash_list = df_tx_pool[df_tx_pool.block_height_at_request<block_number]['hash'].unique()
# #     block_hash_list = df_block[df_block.number<block_number]['transactions'].apply(pd.Series).stack().reset_index(drop=True).unique()

# #     logging.info(f'Out of {len(seen_tx_hash_list)} txs seen, {len(np.intersect1d(seen_tx_hash_list, block_hash_list))} were mined.')
# #     pool_tx_hash_list = list(set(seen_tx_hash_list) - set(block_hash_list))
    
# #     row_list = []
# #     for row in db.itterate_txs():
# #         if row['hash'] in pool_tx_hash_list:
# #             row_list.append(row)

# #     df = pd.DataFrame(row_list)
# #     logging.info(f'Out of {len(df)} possible txs, {len(df["from"])-len(df["from"].dropna())} are missing.')

# #     db.write_txs(df, block_number=block_number)


# def process_tx(tx, df_account, block_number):


#     tx['is_smart_contract'] = False
#     tx['is_verified'] = False
#     tx['contract_name'] = None
#     tx['function_name'], tx['function_params'] = None, None
#     tx['from_balance'] = None
#     tx['estimate_gas'] = None

#     if tx.to in df_account.index and not pd.isnull(tx.to):
#         to_account = df_account.loc[tx.to]
#         tx['is_smart_contract'] = to_account.is_smart_contract
#         tx['is_verified'] = to_account.is_verified
#         tx['contract_name'] = to_account.contract_name
#         tx['function_name'], tx['function_params'] = sc.decode_tx_input(tx)

#     try:
#         tx['from_balance'] = eth.eth_getBalance(
#             tx['from'], 
#             block_number=hex(block_number-1), 
#             web3_url=random.choice(eth.QN_WEB3_URL_LIST)
#             ) 
#     except Exception as e:
#         logging.exception(e)
    
#     try:
#         tx['from_transaction_count'] = eth.eth_getTransactionCount(
#             tx['from'], 
#             block_number=hex(block_number-1), 
#             web3_url=random.choice(eth.QN_WEB3_URL_LIST)
#         ) 
#     except Exception as e:
#         logging.exception(e)
    
#     try:
#         tx['estimate_gas'] = eth.eth_estimateGas(
#                 {
#                 "from": tx['from'],
#                 "to": tx['to'],
#                 "gas": tx['gas'],
#                 "value": tx['value'],
#                 "data": tx['input']
#             },
#             hex(block_number-1),
#             web3_url=random.choice(eth.QN_WEB3_URL_LIST)
#         )

#     except Exception as e:
#         logging.exception(e)

#     return tx

# def prepare_tx_pool(block_number):

#     pool_path = os.path.join(db.TX_POOL_DIR, f"tx_pool_{block_number}.csv")
    
#     if os.path.exists(pool_path):
#         return

#     logging.info(f'Preparing pool for block {block_number}')

#     df_tx = read_raw_df_tx(block_number)

#     df_tx = df_tx.drop_duplicates('hash')
#     df_tx = df_tx[df_tx.blockHash != "blockHash"] # If headers store multiple times

#     logging.info(f"Transactions -> Total: {len(df_tx)}")

#     df_account = read_df_account().set_index('address')
#     df_tx = df_tx.parallel_apply(lambda tx: process_tx(tx, df_account, block_number), axis=1)

#     df_tx['from_in_degree'] = df_tx['from'].parallel_apply(lambda f: sum(df_tx['to']==f))
#     df_tx['from_out_degree'] = df_tx['from'].parallel_apply(lambda f: sum(df_tx['from']==f))

#     logging.info(f"Smart Contracts -> Total: {len(df_tx[df_tx.is_smart_contract == True].to.unique())}, Verified: {len(df_tx[df_tx.is_verified == True].to.unique())}")
#     logging.info(f"Function Calls -> Total: {len(df_tx[df_tx.is_smart_contract == True])}, Verified: {len(df_tx[df_tx.is_verified == True])}, Function Names: {df_tx['function_name'].dropna().value_counts(ascending=True).sort_values().head(3).to_dict()}")

#     df_tx.to_csv(
#         pool_path,
#         index=False,
#         mode='w',
#         header=True
#     )

    