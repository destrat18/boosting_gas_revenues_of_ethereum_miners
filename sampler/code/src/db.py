# import os, json
# import pandas as pd

# TX_COLUMNS = "blockHash,blockNumber,from,gas,gasPrice,maxFeePerGas,maxPriorityFeePerGas,hash,input,nonce,to,transactionIndex,value,type,accessList,chainId,request_time,block_height_at_request".split(",")

# # NEED TO CHANGE THIS LATER, NEED TO USD SQLITE

# DATA_DIR = "data"

# # CODE DATA
# # CODE_DIR = "data/code"
# # if not os.path.exists(CODE_DIR):
# #     os.mkdir(CODE_DIR)

# # # Raw DATA
# # RAW_POOL_DIR = "data/raw_pool"
# # if not os.path.exists(RAW_POOL_DIR):
# #     os.mkdir(RAW_POOL_DIR)
# # RAW_TX_BLOCK_POOL_PATH = os.path.join(RAW_POOL_DIR,"tx_block_{}.csv")
# # BALANCE_BLOCK_POOL_PATH = os.path.join(RAW_POOL_DIR,"balance_block_{}.csv")


# # # Prepared DATA
# # TX_POOL_DIR = "data/tx_pool"
# # if not os.path.exists(TX_POOL_DIR):
# #     os.mkdir(TX_POOL_DIR)


# BLOCK_PATH = "data/block.csv"
# ACCOUNT_PATH = "data/account.csv"
    
# def read_raw_df_tx(block_number):
#     if os.path.exists(RAW_TX_BLOCK_POOL_PATH.format(block_number)):
#         return pd.read_csv(RAW_TX_BLOCK_POOL_PATH.format(block_number), low_memory=False)
#     return None


# def write_raw_df_tx(df_tx: pd.DataFrame, block_number = None, mode='a'):
    
#     p = RAW_TX_BLOCK_POOL_PATH.format(block_number)
#     df_tx.to_csv(
#         p,
#         index=False,
#         mode=mode,
#         header=not os.path.exists(p) or mode=='w'
#     )

# def read_balances(block_number):
#     if os.path.exists(BALANCE_BLOCK_POOL_PATH.format(block_number)):
#         return pd.read_csv(BALANCE_BLOCK_POOL_PATH.format(block_number), low_memory=False)
#     return None

# def write_balances(df_tx: pd.DataFrame, block_number = None, mode='a'):
    
#     p = BALANCE_BLOCK_POOL_PATH.format(block_number)
#     df_tx.to_csv(
#         p,
#         index=False,
#         mode=mode,
#         header=not os.path.exists(p) or mode=='w'
#     )

# def read_blocks():
#     if os.path.exists(BLOCK_PATH):
#         return pd.read_csv(BLOCK_PATH)
#     return None

# def write_blocks(df_tx: pd.DataFrame):
    
#     df_tx.to_csv(
#         BLOCK_PATH,
#         index=False,
#         mode='a',
#         header=not os.path.exists(BLOCK_PATH)
#     )

# def read_accounts():
#     if os.path.exists(ACCOUNT_PATH):
#         return pd.read_csv(ACCOUNT_PATH)
#     return None

# def write_accounts(df_tx: pd.DataFrame):
    
#     df_tx.to_csv(
#         ACCOUNT_PATH,
#         index=False,
#         mode='a',
#         header=not os.path.exists(ACCOUNT_PATH)
#     )