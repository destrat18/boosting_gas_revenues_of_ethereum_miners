import pandas as pd
import logging, os
import argparse
import os

import logging
logger = logging.getLogger(__name__)


def record_WW(hash1, hash2, hash_to_writes, edges):
    if hash1 in hash_to_writes and hash2 in hash_to_writes:
        writes1 = set(hash_to_writes[hash1])
        writes2 = set(hash_to_writes[hash2])

        if len(writes1.intersection(writes2)) > 0:
            if hash1 not in edges:
                edges[hash1] = dict()
            
            edges[hash1][hash2] = dict()
            edges[hash1][hash2]['type'] = 'WW'
            edges[hash1][hash2]['data'] = writes1.intersection(writes2)

    return edges


def record_RW(hash1, hash2, hash_to_reads, hash_to_writes, edges):
    if hash1 in hash_to_reads and hash2 in hash_to_writes:
        reads1 = set(hash_to_reads[hash1])
        writes2 = set(hash_to_writes[hash2])

        if len(reads1.intersection(writes2)) > 0:
            if hash1 not in edges:
                edges[hash1] = dict()
            
            edges[hash1][hash2] = dict()
            edges[hash1][hash2]['type'] = 'RW'
            edges[hash1][hash2]['data'] = reads1.intersection(writes2)

    return edges


def record_GENERIC(hash1, hash2, edges):
    """generic dependency"""
    if hash1 not in edges:
        edges[hash1] = dict()
    
    edges[hash1][hash2] = dict()
    edges[hash1][hash2]['type'] = 'GENERIC'
    edges[hash1][hash2]['data'] = [("0x0", "0x0")]

    return edges

def detect_dependencies(df_logs, df_stats, block_number=None):

    hash_to_reads = dict() 
    hash_to_writes = dict()
    hash_to_pays = dict()

    if df_logs is not None:
        # todo: can we always use df_stats?
        all_hashes = df_logs['hash'].unique()
    else: 
        all_hashes = df_stats['hash'].unique()

    interesting_hashes = df_stats[df_stats['spread'] > 0]['hash'].unique()

    hash_to_spread = dict(zip(df_stats['hash'], df_stats['spread']))

    logger.info(f"Block{block_number} Total txs: {len(all_hashes)}, interesting txs: {len(interesting_hashes)}")

    if df_logs is not None:
        for index, row in df_logs.iterrows():
            hash = row['hash']
            op = row['op']
            a = row['a'] # contract address if R/W
            b = row['b'] # storage slot if R/W
            value = row['value'] 

            if op == 'R':
                if hash not in hash_to_reads:
                    hash_to_reads[hash] = []
                hash_to_reads[hash].append((a, b))
            elif op == 'W':
                if hash not in hash_to_writes:
                    hash_to_writes[hash] = []
                hash_to_writes[hash].append((a, b))
            elif op == 'P':
                if hash not in hash_to_pays:
                    hash_to_pays[hash] = []
                hash_to_pays[hash].append((b))
    else: 
        pass # no logs

    edges = dict()
    recorded = set()

    if df_logs is not None:
        for i in range(len(interesting_hashes)):
            for j in range(len(all_hashes)):
                hash1 = interesting_hashes[i]
                hash2 = all_hashes[j]

                if hash1 != hash2:
                    if not ((hash1, hash2) in recorded):

                        edges = record_WW(hash1, hash2, hash_to_writes, edges)
                        edges = record_RW(hash1, hash2, hash_to_reads, hash_to_writes, edges)

                        recorded.add((hash1, hash2))
                        recorded.add((hash2, hash1))
    else:
        for i in range(len(interesting_hashes)):
            for j in range(len(all_hashes)):
                hash1 = interesting_hashes[i]
                hash2 = all_hashes[j]

                if hash1 != hash2:
                    if not ((hash1, hash2) in recorded):
                        edges = record_GENERIC(hash1, hash2, edges)
                        recorded.add((hash1, hash2))
                        recorded.add((hash2, hash1))

    ans = {
        "edges": edges,
        "interesting_hashes": interesting_hashes,
        "hash_to_spread": hash_to_spread
    }
    return ans


def main( 
        full_path_to_pool_folder,
        block_number,
        full_path_to_aggregate_folder,
        full_path_to_store_folder
        ):
    
    path_to_aggregate_logs = os.path.join(full_path_to_aggregate_folder, f"aggregated_vm_logs_{block_number}.csv.gz")
    path_to_aggregate_stats = os.path.join(full_path_to_aggregate_folder, f"aggregated_stats_{block_number}.csv.gz")

    path_to_save = os.path.join(full_path_to_store_folder, f"dependencies_{block_number}.csv.gz")

    if os.path.exists(path_to_aggregate_logs):
        df_logs = pd.read_csv(path_to_aggregate_logs)
        if len(df_logs) == 0:
            df_logs = None
    else: 
        df_logs = None

    try: 
        df_stats = pd.read_csv(path_to_aggregate_stats, compression='gzip')
    except Exception as e:
        df_stats = pd.read_csv(path_to_aggregate_stats)

    # if df_logs is empty, save empty csv and return
    if len(df_stats) == 0: 
        pd.DataFrame(columns=['tx_hash_1', 'tx_hash_2', 'dep', 'tx1_interesting', 'tx2_interesting', 'data']).to_csv(path_to_save, index=False, compression='gzip' if path_to_save.endswith(".gz") else None)
        return

    data = detect_dependencies(df_logs, df_stats, block_number)
    edges = data['edges']
    interesting_hashes = data['interesting_hashes']

    edges_list = []
    for tx1 in edges:
        for tx2 in edges[tx1]:
            tx1_interesting = 1 if tx1 in interesting_hashes else 0
            tx2_interesting = 1 if tx2 in interesting_hashes else 0

            edges_list.append(
                {
                    'tx_hash_1': tx1, 
                    'tx_hash_2': tx2, 
                    'dep': edges[tx1][tx2]['type'],
                    'tx1_interesting': tx1_interesting,
                    'tx2_interesting': tx2_interesting,
                    'data': ";".join(set(str(contract_address[0]) for contract_address in edges[tx1][tx2]['data']))
                }
            )

    df_edges = pd.DataFrame(edges_list)

    # what to do with files with 0 dependencies?
    # print(f"The number of dependencies: {len(df_edges)}")
    logging.info(f"The number of dependencies: {len(df_edges)}")
    
    df_edges.to_csv(path_to_save, index=False, compression='gzip' if path_to_save.endswith(".gz") else None)

    

if __name__== "__main__":
    main(
        ".",
        21810011,
        "data",
        "data"
    )