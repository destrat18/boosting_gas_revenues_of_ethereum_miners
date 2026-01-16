import os, threading, time, sys
import argparse, random, math, uuid
from web3 import Web3, HTTPProvider
import numpy as np
import pandas as pd
import itertools
from decimal import Decimal

from src.algorithm.sampling.block_sampling import sample_from_array_of_arrays

import logging
logger = logging.getLogger(__name__)

###
#   The purpose of this code is to generate list of orders for a given pool
#   For now we want to try
###


def validate_order(df_tx, order_list):
    return True

def generate_shuffle_orders_for_smart_contract(df_tx, query_count, smart_contract_addr):
    df_tx_sc = df_tx[df_tx['to']==smart_contract_addr]
    tx_hash_list = list(df_tx_sc['hash'])
    
    if query_count > math.factorial(len(tx_hash_list)):
        # TODO what to do if the number of queries was bigger than the number of permutations
        return []

    order_list = []
    while len(order_list) < query_count:
        tx_hash_list = list(np.random.permutation(tx_hash_list))
        if tx_hash_list not in order_list:
            order_list.append(tx_hash_list)
    
    return order_list


def generate_orders_for_pool(df_tx, block_number, n_query):
    """The purpose of this function to generate a list of transaction orders and give each order a unique ID 

    Args:
        df_tx (DataFrame): DataFrame of transactions

    Returns:
        DataFrame: list of transaction orders
    """
    
    sc_addr_list = df_tx[df_tx['is_smart_contract']].groupby(['to']).count()[['hash']].sort_values('hash', ascending=False).reset_index()['to'] 
    
    # TODO: Instead of each smart-contract, generate it for all of them
    # TODO: Debugging just for top 5 scs
    for smart_contract_addr in sc_addr_list[:5]:
        sc_tx_orders = generate_shuffle_orders_for_smart_contract(df_tx, n_query, smart_contract_addr)
        # We give each order a unique name so later we can find its exections
        yield f"tx_pool_{block_number}_{smart_contract_addr}_{str(uuid.uuid4()).split('-')[0]}", sc_tx_orders
    

def take_contintous_prefix(arr):
    """takes a list and returns a prefix of it that is continous"""
    for i in range(1, len(arr)):
        if not (arr[i] == arr[i-1] or arr[i] == arr[i-1] + 1):
            return arr[:i]
    return arr

def clean_df(df_tx):
    df_tx = df_tx[df_tx['is_valid']]

    # we are interested in all transactions, even in externally owned accounts
    # df_tx = df_tx[df_tx['is_smart_contract']]

    # cast nonce, from_nonce to int
    df_tx['nonce'] = df_tx['nonce'].apply(Decimal)
    df_tx['from_nonce'] = df_tx['from_nonce'].apply(Decimal)

    # gather all nonces of the sender, accumulate in all_outgoing_nonces
    df_tx['all_outgoing_nonces'] = df_tx['from'].apply(lambda x: list(df_tx[df_tx['from']==x]['nonce']))
    df_tx['all_outgoing_nonces'] = df_tx['all_outgoing_nonces'].apply(lambda x: [int(i) for i in x]).apply(lambda x: sorted(x))
    
    # remove transactions with empty nonces
    df_tx = df_tx[df_tx['all_outgoing_nonces'].apply(lambda x: len(x) > 0)]
    
    # take continous prefix of the list
    df_tx['continous_nonces'] = df_tx['all_outgoing_nonces'].apply(take_contintous_prefix)
    df_tx['first_nonce'] = df_tx['continous_nonces'].apply(lambda x: x[0] if len(x) > 0 else -1)
    df_tx['last_nonce'] = df_tx['continous_nonces'].apply(lambda x: x[-1] if len(x) > 0 else -1)

    # drop transactions with 'from_nonce' + 1 != 'first_nonce'
    df_tx = df_tx[df_tx['from_nonce'] + 1 == df_tx['first_nonce']]

    # drop transactions falling outside of the continous prefix
    df_tx = df_tx[df_tx['nonce'] >= df_tx['first_nonce']]
    df_tx = df_tx[df_tx['nonce'] <= df_tx['last_nonce']]

    return df_tx


def extract_nonce_seq(df_tx):
    """for each account return dict of list tuples (nonce, tx_hash), the list is sorted first by nonce and then by tx_hash"""
    nonce_seq_dict = {}

    for account in df_tx['from'].unique():
        df_account = df_tx[df_tx['from']==account]
        nonce_seq_dict[account] = list(zip(df_account['nonce'], df_account['hash']))
        nonce_seq_dict[account].sort(key=lambda x: (x[0], x[1]))

    return nonce_seq_dict
    



def generate_orders_for_pool_2(df_tx, block_number, query_count, debug_print=False):
    # step 1: clean df
    df_tx = clean_df(df_tx)
    nonce_seq_dict = extract_nonce_seq(df_tx)

    # print number of entries in the dict
    if debug_print:
        for k, v in nonce_seq_dict.items():
            print(k, len(v))

    # step 2: group elements with the same nonce together in one list: [1, 1, 2, 3] -> [[1, 1], [2], [3]]
    nonce_seq_dict_grouped = {}
    for account, nonce_seq in nonce_seq_dict.items():
        nonce_seq_dict_grouped[account] = []
        for k, g in itertools.groupby(nonce_seq, key=lambda x: x[0]):
            nonce_seq_dict_grouped[account].append(list(g))

    if debug_print:
        for k, v in nonce_seq_dict_grouped.items():
            print(k, v)

    # step 2: flatted the dict 
    nonce_seq_dict_flatted = []
    for account, nonce_seq in nonce_seq_dict_grouped.items():
        nonce_seq_dict_flatted.append((account, nonce_seq))

    # create array of profiles
    profiles = []
    for account, nonce_seq in nonce_seq_dict_flatted:
        profile = []
        for same_nonce_txs in nonce_seq:
            profile.append(len(same_nonce_txs))
        profiles.append(profile)
    

    # shuffle the profiles using the combinatorial tools 

    for sample_num in range(query_count):

        sample_encoded = sample_from_array_of_arrays(profiles)
        
        tx_hash_list = []

        # each sample is a triple of (array_idx, nonce_idx, idx_within_same_nonce)
        for i, nonce_idx, idx_within_same_nonce in sample_encoded:
            from_addr = nonce_seq_dict_flatted[i][0]
            nonce = nonce_seq_dict_flatted[i][1][nonce_idx][0][0]
            tx_hash = nonce_seq_dict_flatted[i][1][nonce_idx][idx_within_same_nonce][1]
            tx_hash_list.append(tx_hash)
        yield f"tx_pool_{block_number}_allContracts_{str(uuid.uuid4()).split('-')[0]}", tx_hash_list      



if __name__== "__main__":
    
    logging.basicConfig(level=logging.INFO)

    parser = argparse.ArgumentParser(
        prog='Mega Miners',
        description='Increase ethereum miners revenue'
        )
    
    parser.add_argument("--archives-dir", help="Path to archives data", type=str, default="data/archives")
    parser.add_argument("--pools-dir", help="Path to pools data", type=str, default="data/pools")
    parser.add_argument("--codes-dir", help="Path to pools data", type=str, default="data/codes")
    parser.add_argument("--block-number", help="block number", type=int, default=None)
    parser.add_argument("--n-quries", help="The number of queries", type=int, default=None)
    parser.add_argument("--output", help="Output directory", type=str, default="data/orders")
    
    
    args = parser.parse_args()
    
    # Read the transaction pool
    df_tx = pd.read_csv(os.path.join(args.pools_dir, f"tx_pool_{args.block_number}.csv"))
    
    args.output = os.path.join(args.output, f"tx_block_{args.block_number}")
    os.makedirs(args.output, exist_ok=True)
    
    if False:
        # call the clean_df function
        generate_orders_for_pool_2(df_tx, args.block_number, 1)

    if True:
        # TODO FOR DEBUG
        # mid5_sc_addr_list = df_tx[df_tx['is_smart_contract']]['to'].value_counts().iloc[10:20].index
        # df_tx = df_tx[df_tx.to.isin(mid5_sc_addr_list)]

        df_tx = df_tx[df_tx['is_valid']]
        df_tx = df_tx[df_tx['from_nonce']+1<=df_tx['nonce']] # TODO: ask S.F. is it correct. I think we should search among all txs with same from, and then choose minimum nonce, and then verify this condition 
            
            
        for order_name, orders in generate_orders_for_pool_2(
                df_tx,
                args.block_number,
                args.n_quries,
            ):
            pd.DataFrame({'block_number': args.block_number, "order": orders}).to_csv(
                os.path.join(args.output, f"{order_name}.csv"),
                index=False
            )

        # print(df_tx.head())    