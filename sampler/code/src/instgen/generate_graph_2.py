import argparse
import logging, time, re
import pandas as pd
import threading, os, random
from pandarallel import pandarallel
from src import eth
from ast import literal_eval
import json
from dataclasses import dataclass
from dataclasses import field
from enum import Enum
import unittest
import re 
import matplotlib.pyplot as plt
import os
import sys
from parse_vm_logs import get_read_write_pay_lists
import networkx as nx


debug_pair = ('0xdac17f958d2ee523a2206206994597c13d831ec7', '0xb8732ddd487b88226333eace74fceb8e642694b545dae3176a01bb1a07d4c920')
debug_hash = "0x5e0527b674452c8610f93377dfc1c97919e94afc0c5ed68113420773f63f7b60"


@dataclass
class EdgeType(Enum):
    READ_OR_WRITE = 1
    
    PAYS_TO = 2
    PAYS_TO_REV = 3

    NONCE_DEPEND_ON = 4
    NONCE_DEPEND_ON_REV = 5

    CREATES = 6
    CREATES_REV = 7


@dataclass
class SimpleEdgeType:
    RW = 1
    PAY = 2

@dataclass
class Transaction: 
    hash: str
    from_balance: str 
    from_nonce: int
    nonce: int
    is_smart_contract: bool
    to: str
    curblocknumber: int
    reads_from: set = field(default_factory=set)
    writes_to: set = field(default_factory=set)

    # interesting addresses 
    reads_from_not_unique: set = field(default_factory=set)
    writes_to_not_unique: set = field(default_factory=set)

    pays_to: set = field(default_factory=set)
    gas_usages: dict = field(default_factory=dict)

    def __str__(self):
        return f"Transaction(hash={self.hash}, from_balance={self.from_balance}, from_nonce={self.from_nonce}, nonce={self.nonce}, is_smart_contract={self.is_smart_contract}, to={self.to}, curblocknumber={self.curblocknumber}, reads_from_not_unique={self.reads_from_not_unique}, writes_to_not_unique={self.writes_to_not_unique}, pays_to={self.pays_to}, gas_usages={self.gas_usages})"



def add_all_vertices(graph: nx.DiGraph, path_to_exec_folder: os.PathLike, path_to_pool_csv: os.PathLike) -> None:

    SKIPPED_ADDRESSES = {
                        "0xdac17f958d2ee523a2206206994597c13d831ec7", # TetherToken 
                         "0xffce734921212e9e5b1831725c5159044d5ed347", # UniswapV2Pair
                         "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2", # WETH
                         "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48", # FiatTokenProxy
                        #  "0xd3f18f03ebe9b36fd3b273d27aa8909d1522d2c7", # KamalaWalrus (WALRUS)
                         "0x3fc91a3afd70395cd496c647d5a6cc9d4b2b7fad", # universal router 
                        }


    # very annoying part, need to extract

    pool_df = pd.read_csv(path_to_pool_csv)

    files = os.listdir(path_to_exec_folder)
    order_files = []
    execution_files = []
    vm_log_files = []
    unique_ids = set()
    for file in files:
        # Parse unique ID using regex
        unique_id_match = re.search(r'allContracts_([a-f0-9]+)(?:_exec)?\.(?:csv|log)$', file)
        if unique_id_match:
            unique_id = unique_id_match.group(1)
            unique_ids.add(unique_id)
            
            # Categorize files based on their type
            if file.endswith('_exec.csv'):
                execution_files.append((unique_id, file))
            elif file.endswith('.csv'):
                order_files.append((unique_id, file))
            elif file.endswith('.log'):
                vm_log_files.append((unique_id, file))


    unique_tx_hashes = set()
    # read arbitrary order and add all entries from the column order to the unique_tx_hashes
    for unique_id, order_file in order_files:
        order_df = pd.read_csv(os.path.join(path_to_exec_folder, order_file))
        if 'order' in order_df.columns:
            unique_tx_hashes.update(order_df['order'].values)

    
    # now create a vertex for each unique_tx_hash
    # Create a vertex for each unique transaction hash

    node_hash_to_vertex = {}

    for tx_hash in unique_tx_hashes:
        transaction = Transaction(
            hash=tx_hash,
            from_balance="",  # Will be populated later
            from_nonce=0,     # Will be populated later
            nonce=0,          # Will be populated later
            is_smart_contract=False,  # Will be determined later
            to="",            # Will be populated later
            curblocknumber=0  # Will be populated later
        )
        graph.add_node(tx_hash, data=transaction)
        node_hash_to_vertex[tx_hash] = transaction


    # now read the pool csv and update is_smart_contract, from_nonce, from_balance, to, curblocknumber, nonce for each vertex

    for i, pool_file in pool_df.iterrows():
        tx_hash = pool_file['hash']
        if tx_hash in node_hash_to_vertex:
            node = node_hash_to_vertex[tx_hash]
            node.is_smart_contract = pool_file['is_smart_contract']
            node.from_balance = int(pool_file['from_balance'])
            node.from_nonce = int(pool_file['from_nonce'])
            node.to = pool_file['to']
            node.curblocknumber = int(pool_file['curblocknumber'])
            node.nonce = int(pool_file['nonce'])


    hash_to_read_list = {tx_hash: set() for tx_hash in unique_tx_hashes}
    hash_to_write_list = {tx_hash: set() for tx_hash in unique_tx_hashes}
    hash_to_pay_list = {tx_hash: set() for tx_hash in unique_tx_hashes}


    for exec_log_file in vm_log_files:
        # read json 
        with open(os.path.join(path_to_exec_folder, exec_log_file[1]), "r") as f:
            transactions = json.load(f)
        
        for tx in transactions:
            tx_hash = tx["hash"]
            calls = tx["transaction"]["logs"]
            read_list, write_list, pay_list = get_read_write_pay_lists(calls)

            
            hash_to_read_list[tx_hash].update(read_list)
            hash_to_write_list[tx_hash].update(write_list)
            hash_to_pay_list[tx_hash].update(pay_list)



    read_and_write_list = {}
    for tx_hash in unique_tx_hashes:
        # Count mentions in read list
        for addr in hash_to_read_list[tx_hash]:
            read_and_write_list[addr] = read_and_write_list.get(addr, 0) + 1
        
        # Count mentions in write list
        for addr in hash_to_write_list[tx_hash]:
            read_and_write_list[addr] = read_and_write_list.get(addr, 0) + 1


    for tx_hash in unique_tx_hashes:
        node = node_hash_to_vertex[tx_hash]
        node.reads_from = hash_to_read_list[tx_hash]
        node.writes_to = hash_to_write_list[tx_hash]
        node.pays_to = hash_to_pay_list[tx_hash]

    # now let's clean the read lists and write lists from entries that are unique

    # Get addresses that appear more than once
    non_unique_addresses = {addr for addr, count in read_and_write_list.items() if count > 1}

    # sort read_and_write_list by value
    read_and_write_list_sorted = sorted(read_and_write_list.items(), key=lambda x: x[1], reverse=True)
    with open("read_and_write_list_sorted.txt", "w") as f:
        for item in read_and_write_list_sorted:
            f.write(f"{item[0]}: {item[1]}\n")

    # Update the not_unique sets for each transaction
    for tx_hash in unique_tx_hashes:
        node = node_hash_to_vertex[tx_hash]
        node.reads_from_not_unique = node.reads_from.intersection(non_unique_addresses)
        node.writes_to_not_unique = node.writes_to.intersection(non_unique_addresses)

        if tx_hash == debug_hash and (debug_pair in node.reads_from_not_unique or debug_pair in node.writes_to_not_unique):
            print(f"Transaction {tx_hash} reads from {debug_pair} and writes to {debug_pair}")
            exit(1)

    # # let's print all the nodes
    # for node in graph.nodes(data=True):
    #     print(node)
    #     print("=====================================")


    # for each parirs of edges, if there is a common address, add an edge between the two nodes
    hashes_seen = set()
    for tx_hash_1 in unique_tx_hashes:
        hashes_seen.add(tx_hash_1)

        read_and_write_list_1 = set()
        read_and_write_list_1.update(node_hash_to_vertex[tx_hash_1].reads_from_not_unique)
        read_and_write_list_1.update(node_hash_to_vertex[tx_hash_1].writes_to_not_unique)    

        for tx_hash_2 in unique_tx_hashes:
            if tx_hash_2 in hashes_seen:
                continue
            
            read_and_write_list_2 = set()
            read_and_write_list_2.update(node_hash_to_vertex[tx_hash_2].reads_from_not_unique)
            read_and_write_list_2.update(node_hash_to_vertex[tx_hash_2].writes_to_not_unique)    

            common_read_write = node_hash_to_vertex[tx_hash_1].reads_from_not_unique.intersection(node_hash_to_vertex[tx_hash_2].writes_to_not_unique)
            common_write_read = node_hash_to_vertex[tx_hash_1].writes_to_not_unique.intersection(node_hash_to_vertex[tx_hash_2].reads_from_not_unique)
            common_write_write = node_hash_to_vertex[tx_hash_1].writes_to_not_unique.intersection(node_hash_to_vertex[tx_hash_2].writes_to_not_unique)            
            common_addresses = read_and_write_list_1.intersection(read_and_write_list_2)


            # remove the skipped addresses from the common read-write, common write-read, common write-write
            sets_to_clean = [common_addresses, common_read_write, common_write_read, common_write_write]
            cleaned_setes = []
            for i, s in enumerate(sets_to_clean):
                s_cleaned = set()
                for item in s:
                    (addr, mem) = item
                    if addr not in SKIPPED_ADDRESSES:
                        s_cleaned.add(item)

                sets_to_clean[i].clear()
                sets_to_clean[i].update(s_cleaned)


            

            if common_read_write or common_write_read or common_write_write:
                # print("Common addresses for ", tx_hash_1, tx_hash_2, common_addresses)
                if common_read_write: 
                    print(f"Common read-write: {tx_hash_1} -- {tx_hash_2} on {common_read_write}")
                if common_write_read:
                    print(f"Common write-read: {tx_hash_1} -- {tx_hash_2} on {common_write_read}")
                if common_write_write:
                    print(f"Common write-write: {tx_hash_1} -- {tx_hash_2} on {common_write_write}")
                graph.add_edge(tx_hash_1, tx_hash_2, data=SimpleEdgeType.RW)
        

    # find the number of connected components

    print(f"Number of connected components: {nx.number_connected_components(graph)}")


    # find treewidth of the graph

    tw = nx.approximation.treewidth_min_degree(graph)
    print(f"Treewidth of the graph: {tw}")


    # find maximum degree of the graph
    max_deg = max(dict(graph.degree()).values())
    print(f"Maximum degree of the graph: {max_deg}")


    # find the connected components
    connected_components = list(nx.connected_components(graph))
    # sort by the size of the connected components
    connected_components.sort(key=lambda x: len(x), reverse=True)
    print("Connected components: ")
    for i, component in enumerate(connected_components):
        print(f"Component {i}: {len(component)} nodes")   
        #print ; separated list of hashes
        hashes_in_component = []
        for node in component:
            hashes_in_component.append(node)
        print(";".join(hashes_in_component))


    # visualize the graph
    nx.draw_spring(graph, with_labels=False, node_size=1)
    plt.show()

    
    
 




if __name__ == "__main__":
    # add arguments for tha path to the exec folder and the path to the pool csv

    parser = argparse.ArgumentParser(description='Generate graph from execution logs')
    parser.add_argument('--pool_path', type=str, help='Path to the execution folder')
    parser.add_argument('--exec_folder_path', type=str, help='Path to the pool csv')
    args = parser.parse_args()

    # create a directed graph
    # graph = nx.DiGraph()

    u_graph = nx.Graph()

    add_all_vertices(u_graph, args.exec_folder_path, args.pool_path)
