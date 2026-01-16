import pandas as pd
import subprocess   
from time import time
from src.solve.extract_dependencies import clean_df
from ortools.sat.python import cp_model
import numpy as np
from collections import defaultdict
import random

try: 
    import gurobipy as gp
    from gurobipy import GRB
except:
    pass

SOLVE_VERBOSITY = 0


import sys
import networkx as nx
from pulp import *

import logging
logger = logging.getLogger(__name__)


def do_conflict(tx1, nbhd1, tx2, nbhd2):

    if len(set(nbhd1).intersection(set(nbhd2))) == 0:
        return False

    common_set = set(nbhd1).intersection(set(nbhd2))

    prefix1 = nbhd1[:nbhd1.index(tx1)]
    suffix1 = nbhd1[nbhd1.index(tx1) + 1:]

    prefix2 = nbhd2[:nbhd2.index(tx2)]
    suffix2 = nbhd2[nbhd2.index(tx2) + 1:]

    prefix1_common = [tx for tx in prefix1 if tx in common_set]
    prefix2_common = [tx for tx in prefix2 if tx in common_set]

    # check prefixes ordered by inclusion
    for i in range(min(len(prefix1_common), len(prefix2_common))):
        if prefix1_common[i] != prefix2_common[i]:
            return True

    prefix1_set = set(prefix1)
    suffix1_set = set(suffix1)
    prefix2_set = set(prefix2)
    suffix2_set = set(suffix2)

    for tx1_after in suffix1:
        if (tx1 in prefix2_set) and \
            (tx1_after in prefix2_set) and \
            (prefix2.index(tx1_after) < prefix2.index(tx1)):
            return True

    for tx2_after in suffix2:
        if (tx2 in prefix1_set) and \
            (tx2_after in prefix1_set) and \
            (prefix1.index(tx2_after) < prefix1.index(tx2)):
            return True
        
    return False


def create_ilp_model(block_number, df_tx, table_df, implication_pairs, conflict_pairs, tx_to_priority_fee_per_gas, dry_run=True):
    # Create the model
    if not dry_run:
        prob = LpProblem("KnapsackProblem", LpMaximize)
    else:
        prob = None
    
    hash_to_idx = dict()
    idx_to_hash = dict()
    row_uuid_to_idx = dict()
    idx_to_row_uuid = dict()
    row_uuid_idx_to_tx_idx = [] # list of tuples (row_uuid_idx, tx_idx)
    tx_idx_to_neighborhood = [] # list (tx_idx, [neighborhood_idxs])
    conflicting_pairs_idx = [] # list of tuples (tx1_idx, tx2_idx)
    implication_pairs_idx = [] # list of tuples (tx1_idx, tx2_idx)
    tx_implies_one_row_choosen = [] # list of tuples (tx_idx, [row_idxs])
    conflict_rows_idx = [] # list of tuples (row1_idx, row2_idx)
    row_uuid_idx_to_reward = [] # list of tuples (row_uuid_idx, reward)
    row_uuid_idx_to_gas = [] # list of tuples (row_uuid_idx, gas)

    data = {
        'hash_to_idx': hash_to_idx,
        'idx_to_hash': idx_to_hash,
        'row_uuid_to_idx': row_uuid_to_idx,
        'idx_to_row_uuid': idx_to_row_uuid,
        'row_uuid_idx_to_tx_idx': row_uuid_idx_to_tx_idx,
        'tx_idx_to_neighborhood': tx_idx_to_neighborhood, # TODO: should be row_idx_to_neighborhood
        'conflicting_pairs_idx': conflicting_pairs_idx,
        'implication_pairs_idx': implication_pairs_idx,
        'tx_implies_one_row_choosen': tx_implies_one_row_choosen,
        'conflict_rows_idx': conflict_rows_idx,
        'row_uuid_idx_to_reward': row_uuid_idx_to_reward,
        'row_uuid_idx_to_gas': row_uuid_idx_to_gas,
        'tx_idx_to_predicted_gas': [] 
    }

    for i in range(len(df_tx)):
        hash_to_idx[df_tx.iloc[i]['hash']] = i
        idx_to_hash[i] = df_tx.iloc[i]['hash']

    for i in range(len(table_df)):
        # we are making sure that the indices of the transactions do not overlap with the indices of the rows
        row_uuid_to_idx[table_df.iloc[i]['row_uuid']] = i + 1 + len(df_tx) 
        idx_to_row_uuid[i] = table_df.iloc[i]['row_uuid']

    for i in range(len(table_df)):
        row = table_df.iloc[i]
        tx_idx = hash_to_idx[row['tx']]
        row_uuid_idx = row_uuid_to_idx[row['row_uuid']]
        row_uuid_idx_to_tx_idx.append((row_uuid_idx, tx_idx))

    for i in range(len(table_df)):
        row = table_df.iloc[i]
        nbhd = row['neighborhood'].split(";")
        nbhd_idxs = [hash_to_idx[tx] for tx in nbhd]
        tx_idx = hash_to_idx[row['tx']]
        row_uuid_idx = row_uuid_to_idx[row['row_uuid']]

        tx_idx_to_neighborhood.append((row_uuid_idx, nbhd_idxs))

    for i in range(len(table_df)):
        row = table_df.iloc[i]
        tx_idx = hash_to_idx[row['tx']]
        data['tx_idx_to_predicted_gas'].append((tx_idx, row['gasUsed']))
    
    
    # Create binary variables for transactions
    tx_vars = LpVariable.dicts("tx",
                              df_tx['hash'],
                              cat='Binary')
    
    # Create binary variables for rows
    row_vars = LpVariable.dicts("row",
                               table_df['row_uuid'],
                               cat='Binary')


    for tx1, tx2 in conflict_pairs:
        tx1_idx = hash_to_idx[tx1]
        tx2_idx = hash_to_idx[tx2]
        conflicting_pairs_idx.append((tx1_idx, tx2_idx))

        if not dry_run:
            prob += tx_vars[tx1] + tx_vars[tx2] <= 1, f"conflict_{tx1}_{tx2}"
    
    for tx1, tx2 in implication_pairs:
        tx1_idx = hash_to_idx[tx1]
        tx2_idx = hash_to_idx[tx2]
        implication_pairs_idx.append((tx1_idx, tx2_idx))

        if not dry_run:
            prob += tx_vars[tx2] <= tx_vars[tx1], f"implication_{tx1}_{tx2}"
    

    for hash_val in df_tx['hash']:
        only_hash_val = table_df[table_df['tx'] == hash_val]
        
        # if row choosen, then at least one of the transactions must be choosen
        tx_idx = hash_to_idx[hash_val]
        row_idxs = [row_uuid_to_idx[row_uuid] for row_uuid in only_hash_val['row_uuid']]
        tx_implies_one_row_choosen.append((tx_idx, row_idxs))
        if not dry_run:
            prob += tx_vars[hash_val] <= lpSum(row_vars[r] for r in only_hash_val['row_uuid']), f"tx_{hash_val}_implies_rows"
            prob += lpSum(row_vars[r] for r in only_hash_val['row_uuid']) <= 1, f"tx_{hash_val}_implies_rows_single"



    # now iterate over pairs of rows and check if they are in conflict. If conflict, then the rows add a conflict constraint


    number_of_conflicts = 0
    number_of_pairs = len(table_df) * (len(table_df))
    current_iter = 0

    time_using_cpp = 0
    if SOLVE_VERBOSITY > 3:
        print("Finding conflict_rows...")
    if True:
        # location of the current file 
        path_to_solve = os.path.abspath(__file__)
        # find `find_all_conflicts.o` in the cwd
        path_to_find_all_conflicts = os.path.join(os.path.dirname(path_to_solve), "find_all_conflicting")

        # this needs to ensure the tmp file is removed
        try:
            random_suffix = random.randint(0, 2**256)
            path_to_tmp_file = os.path.join(os.path.dirname(path_to_solve), f"tmp_file_{random_suffix}.txt")
            # write the data to the file
            with open(path_to_tmp_file, "w") as f:
                f.write(f"{len(table_df)}\n")
                for i in range(len(table_df)):
                    row = table_df.iloc[i]
                    nbhd_splitted = row['neighborhood'].split(";")
                    nbhd_joined = " ".join(nbhd_splitted)
                    f.write(f"{row['tx']} {len(nbhd_splitted)} {nbhd_joined}\n")

            time_start = time()
            # call find_all_conflicting and read the output
            output = subprocess.check_output(["find_all_conflicting", path_to_tmp_file])
            output = output.decode("utf-8")
            # remove the tmp file
            os.remove(path_to_tmp_file)

            time_finish = time()
        finally:
            if os.path.exists(path_to_tmp_file):
                os.remove(path_to_tmp_file)

        time_using_cpp = time_finish - time_start

        # parse the output, the output is pairs of indices of rows that are in conflict
        lines = output.split("\n")

        if SOLVE_VERBOSITY > 3:
           print("Finding all conflict rows")
        conflict_rows = [(row_uuid_to_idx[table_df.iloc[int(pair[0])]['row_uuid']], 
                 row_uuid_to_idx[table_df.iloc[int(pair[1])]['row_uuid']])
                for line in lines 
                for pair in [line.split(" ")] 
                if len(line) > 0]
        number_of_conflicts = len(conflict_rows)

        if SOLVE_VERBOSITY > 3:
            print("Detected conflicts: ", number_of_conflicts)

        if False:
            for line_idx, line in enumerate(lines):
                if line_idx % 100000 == 0:
                    print(f"Progress adding lines: {line_idx}/{len(lines)}")
                if len(line) == 0:
                    continue
                pair = line.split(" ")
                i = int(pair[0])
                j = int(pair[1])
                row1 = table_df.iloc[i]
                row2 = table_df.iloc[j]
                
                row1_idx = row_uuid_to_idx[row1['row_uuid']]
                row2_idx = row_uuid_to_idx[row2['row_uuid']]
                conflict_rows.append((row1_idx, row2_idx))
                if not dry_run:
                    prob += row_vars[row1['row_uuid']] + row_vars[row2['row_uuid']] <= 1, f"conflict_{row1['row_uuid']}_{row2['row_uuid']}"
                number_of_conflicts += 1
        sys.stdout.flush()

    test_pars = []
    if False:
        time_start = time()
        # todo: maybe rewrite to pandarallel
        for i in range(len(table_df)):
            row1 = table_df.iloc[i]
            for j in range(len(table_df)):
                row2 = table_df.iloc[j]
                
                current_iter += 1
                if current_iter % 100000 == 0:
                    print(f"Progress: {current_iter}/{number_of_pairs}")
                if i >= j:
                    continue

                if do_conflict(row1['tx'], row1['neighborhood'].split(";"), row2['tx'], row2['neighborhood'].split(";")):
                    number_of_conflicts += 1
                    test_pars.append((i, j))
                    
                    row1_idx = row_uuid_to_idx[row1['row_uuid']]
                    row2_idx = row_uuid_to_idx[row2['row_uuid']]
                    conflict_rows.append((row1_idx, row2_idx))
                    if not dry_run:
                        prob += row_vars[row1['row_uuid']] + row_vars[row2['row_uuid']] <= 1, f"conflict_{row1['row_uuid']}_{row2['row_uuid']}"
        # check that test_pars is the same as the output of find_all_conflicting
        time_finish = time()
        time_using_python = time_finish - time_start

    if SOLVE_VERBOSITY > 3:
        print(f"conflict_rows done: {number_of_conflicts} conflicts")

    for row1_idx, row2_idx in conflict_rows:
        conflict_rows_idx.append((row1_idx, row2_idx))
    

    
    row_uuid_to_gas = {}
    for i in range(len(table_df)):
        row = table_df.iloc[i]
        row_uuid_idx = row_uuid_to_idx[row['row_uuid']]
        reward = row['gasUsed'] * tx_to_priority_fee_per_gas[row['tx']]
        row_uuid_idx_to_gas.append((row_uuid_idx, row['gasUsed']))
        row_uuid_idx_to_reward.append((row_uuid_idx, reward))

        row_uuid_to_gas[row['row_uuid']] = row['gasUsed']
    
    

    # Create objective function 

    row_uuid_to_reward = {}
    for i in range(len(table_df)):
        row = table_df.iloc[i]
        row_uuid_to_reward[row['row_uuid']] = row['gasUsed'] * tx_to_priority_fee_per_gas[row['tx']]

    # prob += lpSum(row_vars[r] * row_uuid_to_gas[r] for r in table_df['row_uuid']), "Total gas used"
    if not dry_run:
        prob += lpSum(row_vars[r] * row_uuid_to_reward[r] for r in table_df['row_uuid']), "Total reward"
    

    return prob, tx_vars, row_vars, data


def constraints_to_csv(block_number, data):
    """takes data, returns a csv file with constraints"""

    if SOLVE_VERBOSITY > 3:
        print("Creating constraints csv")
    
    df = pd.DataFrame(columns=['block_number', 'constraint_type', 'a', 'b'])
    
    for a, b in data['hash_to_idx'].items():
        new_row = pd.DataFrame({
            'block_number': [block_number], 
            'constraint_type': ['hash_to_idx'], 
            'a': [a],
            'b': [b]
        })
        df = pd.concat([df, new_row], ignore_index=True)
        
    for a, b in data['row_uuid_to_idx'].items():
        new_row = pd.DataFrame({
            'block_number': [block_number], 
            'constraint_type': ['row_vars'], 
            'a': [a], 
            'b': [b]
        })
        df = pd.concat([df, new_row], ignore_index=True)

    for a, b in data['row_uuid_idx_to_tx_idx']:
        new_row = pd.DataFrame({
            'block_number': [block_number],
            'constraint_type': ['row_uuid_idx_to_tx_idx'], 
            'a': [a], 
            'b': [b]
        })
        df = pd.concat([df, new_row], ignore_index=True)
        
    for a, b in data['tx_idx_to_neighborhood']:
        new_row = pd.DataFrame({
            'block_number': [block_number],
            'constraint_type': ['tx_idx_to_neighborhood'], 
            'a': [a], 
            'b': [";".join([str(x) for x in b])]
        })
        df = pd.concat([df, new_row], ignore_index=True)

    for a, b in data['conflicting_pairs_idx']:
        new_row = pd.DataFrame({
            'block_number': [block_number],
            'constraint_type': ['conflicting_pairs_idx'], 
            'a': [a], 
            'b': [b]
        })
        df = pd.concat([df, new_row], ignore_index=True)
        
    for a, b in data['implication_pairs_idx']:
        new_row = pd.DataFrame({
            'block_number': [block_number],
            'constraint_type': ['implication_pairs_idx'], 
            'a': [a], 
            'b': [b]
        })
        df = pd.concat([df, new_row], ignore_index=True)
        
    for a, b in data['tx_implies_one_row_choosen']:
        new_row = pd.DataFrame({
            'block_number': [block_number],
            'constraint_type': ['tx_implies_one_row_choosen'], 
            'a': [a], 
            'b': [";".join([str(x) for x in b])]
        })
        df = pd.concat([df, new_row], ignore_index=True)
        
    for a, b in data['conflict_rows_idx']:
        new_row = pd.DataFrame({
            'block_number': [block_number],
            'constraint_type': ['conflict_rows_idx'], 
            'a': [a], 
            'b': [b]
        })
        df = pd.concat([df, new_row], ignore_index=True)
        
    for a, b in data['row_uuid_idx_to_reward']:
        new_row = pd.DataFrame({
            'block_number': [block_number],
            'constraint_type': ['row_uuid_idx_to_reward'], 
            'a': [a], 
            'b': [b]
        })
        df = pd.concat([df, new_row], ignore_index=True)
    
    for a, b in data['row_uuid_idx_to_gas']:
        new_row = pd.DataFrame({
            'block_number': [block_number],
            'constraint_type': ['row_uuid_idx_to_gas'],
            'a': [a],
            'b': [b]
        })
        df = pd.concat([df, new_row], ignore_index=True)

    for a, b in data['tx_idx_to_predicted_gas']:
        new_row = pd.DataFrame({
            'block_number': [block_number],
            'constraint_type': ['tx_idx_to_predicted_gas'],
            'a': [a],
            'b': [b]
        })
        df = pd.concat([df, new_row], ignore_index=True)

    
    return df


def constraints_to_csv_2(block_number, data):
    """takes data, returns a csv file with constraints"""
    
    # Initialize lists to store all rows
    rows = []
    
    # Process dictionaries
    dict_mappings = {
        'hash_to_idx': 'hash_to_idx',
        'row_uuid_to_idx': 'row_vars'
    }
    
    for key, constraint_type in dict_mappings.items():
        for a, b in data[key].items():
            rows.append({
                'block_number': block_number,
                'constraint_type': constraint_type,
                'a': a,
                'b': b
            })
    
    # Process simple tuple lists
    tuple_mappings = {
        'row_uuid_idx_to_tx_idx': 'row_uuid_idx_to_tx_idx',
        'conflicting_pairs_idx': 'conflicting_pairs_idx',
        'implication_pairs_idx': 'implication_pairs_idx',
        'conflict_rows_idx': 'conflict_rows_idx',
        'row_uuid_idx_to_reward': 'row_uuid_idx_to_reward',
        'row_uuid_idx_to_gas': 'row_uuid_idx_to_gas',
        'tx_idx_to_predicted_gas': 'tx_idx_to_predicted_gas' 
    }
    
    for key, constraint_type in tuple_mappings.items():
        for a, b in data[key]:
            rows.append({
                'block_number': block_number,
                'constraint_type': constraint_type,
                'a': a,
                'b': b
            })
    
    # Process lists with array values
    array_mappings = {
        'tx_idx_to_neighborhood': 'tx_idx_to_neighborhood',
        'tx_implies_one_row_choosen': 'tx_implies_one_row_choosen'
    }
    

    for key, constraint_type in array_mappings.items():
        for a, b in data[key]:
            rows.append({
                'block_number': block_number,
                'constraint_type': constraint_type,
                'a': a,
                'b': ";".join(str(x) for x in b)
            })
    
    # Create DataFrame from all rows at once
    df = pd.DataFrame(rows)
    
    return df


def build_and_solve_ilp(constraints_df):
    """Build and solve ILP model from constraints DataFrame"""
    prob = LpProblem("BlockBuilding", LpMaximize)
    
    # Initialize variables
    tx_vars = {}
    row_vars = {}
    
    # Get unique block number
    block_number = constraints_df['block_number'].iloc[0]
    
    # Process hash_to_idx mappings
    hash_to_idx = {}
    idx_to_hash = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'hash_to_idx'].iterrows():
        hash_to_idx[row['a']] = int(row['b'])
        idx_to_hash[int(row['b'])] = row['a']
        tx_vars[row['a']] = LpVariable(f"tx_{row['a']}", cat='Binary')
    
    # Process row_vars mappings
    row_uuid_to_idx = {}
    idx_to_row_uuid = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_vars'].iterrows():
        row_uuid_to_idx[row['a']] = int(row['b'])
        idx_to_row_uuid[int(row['b'])] = row['a']
        row_vars[row['a']] = LpVariable(f"row_{row['a']}", cat='Binary')

    # Map rows to transactions
    row_to_tx = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_tx_idx'].iterrows():
        row_idx = int(row['a'])
        tx_idx = int(row['b'])
        row_uuid = idx_to_row_uuid[row_idx]
        tx_hash = idx_to_hash[tx_idx]
        row_to_tx[row_uuid] = tx_hash

    # For each row, if it's selected, its transaction must be selected
    for row_uuid, tx_hash in row_to_tx.items():
        prob += row_vars[row_uuid] <= tx_vars[tx_hash], f"row_implies_tx_{row_uuid}"

    # For each transaction, if it's selected, exactly one of its rows must be selected
    tx_to_rows = {}
    for row_uuid, tx_hash in row_to_tx.items():
        if tx_hash not in tx_to_rows:
            tx_to_rows[tx_hash] = []
        tx_to_rows[tx_hash].append(row_uuid)

    for tx_hash, row_uuids in tx_to_rows.items():
        # If tx is selected, exactly one row must be selected
        prob += lpSum(row_vars[r] for r in row_uuids) == tx_vars[tx_hash], f"tx_implies_one_row_{tx_hash}"
    
    # Process conflicting_pairs_idx
    for _, row in constraints_df[constraints_df['constraint_type'] == 'conflicting_pairs_idx'].iterrows():
        tx1 = idx_to_hash[int(row['a'])]
        tx2 = idx_to_hash[int(row['b'])]
        prob += tx_vars[tx1] + tx_vars[tx2] <= 1, f"conflict_{tx1}_{tx2}"
    
    # Process implication_pairs_idx
    key_implies_some_of_values = dict()
    for _, row in constraints_df[constraints_df['constraint_type'] == 'implication_pairs_idx'].iterrows():
        if int(row['b']) not in key_implies_some_of_values:
            key_implies_some_of_values[int(row['b'])] = set()
        key_implies_some_of_values[int(row['b'])].add(int(row['a']))

    for key, values in key_implies_some_of_values.items():
        prob += key <= lpSum(tx_vars[a] for a in values), f"implication_{idx_to_hash[key]}_some_of_{values}"

    # for _, row in constraints_df[constraints_df['constraint_type'] == 'implication_pairs_idx'].iterrows():
    #     tx1 = idx_to_hash[int(row['a'])]
    #     tx2 = idx_to_hash[int(row['b'])]
    #     prob += tx_vars[tx2] <= tx_vars[tx1], f"implication_{tx1}_{tx2}"

    
    
    # Process conflict_rows_idx
    for _, row in constraints_df[constraints_df['constraint_type'] == 'conflict_rows_idx'].iterrows():
        row1_uuid = idx_to_row_uuid[int(row['a'])]
        row2_uuid = idx_to_row_uuid[int(row['b'])]
        prob += row_vars[row1_uuid] + row_vars[row2_uuid] <= 1, f"conflict_{row1_uuid}_{row2_uuid}"
    
    # Process row_uuid_idx_to_reward for objective function
    rewards = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_reward'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        reward = float(row['b'])
        rewards[row_uuid] = reward

    # gas_rewards = {}
    # for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_gas'].iterrows():
    #     row_uuid = idx_to_row_uuid[int(row['a'])]
    #     gas = float(row['b'])
    #     gas_rewards[row_uuid] = gas
    
    # Set objective function
    prob += lpSum(row_vars[r] * rewards[r] for r in rewards.keys())
    
    # Solve the problem
    prob.solve()
    
    return prob, tx_vars, row_vars, idx_to_hash, idx_to_row_uuid


def compare_gas_usage(prob, tx_vars, row_vars, constraints_df, df_tx):
    """
    Compare gas usage between solution and real block, printing a table
    """
    # Get mapping from idx to hash and row_uuid
    idx_to_hash = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'hash_to_idx'].iterrows():
        idx_to_hash[int(row['b'])] = row['a']
    
    idx_to_row_uuid = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_vars'].iterrows():
        idx_to_row_uuid[int(row['b'])] = row['a']
    
    # Get row to tx mapping
    row_to_tx = {}
    tx_to_row = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_tx_idx'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        tx_hash = idx_to_hash[int(row['b'])]
        row_to_tx[row_uuid] = tx_hash
        tx_to_row[tx_hash] = row_uuid

    # Collect our solution txs and their gas usage
    our_gas = {}
    for row_uuid, var in row_vars.items():
        if var.value() == 1:
            tx_hash = row_to_tx[row_uuid]
            # Find gas usage in df_tx
            tx_row = df_tx[df_tx['hash'] == tx_hash]
            if not tx_row.empty:
                our_gas[tx_hash] = tx_row.iloc[0]['gasused']
    
    # Collect real block gas usage
    real_gas = {}
    for _, row in df_tx.iterrows():
        tx_hash = row['hash']
        gas = row['gasused']
        if gas > 0:  # Only include positive gas usage for real block
            real_gas[tx_hash] = gas

    # Process all transactions from both our solution and real block
    processed_txs = set(our_gas.keys()) | set(real_gas.keys())

    # Prepare data for printing
    rows_both_positive = []
    rows_only_our = []
    rows_only_real = []
    
    total_real = 0
    total_our = 0
    
    for tx in processed_txs:
        real_usage = real_gas.get(tx, 0)
        our_usage = our_gas.get(tx, 0)

        if real_usage > 0 or our_usage > 0:
            diff = our_usage - real_usage
            row_data = {
                'tx': tx,
                'real_usage': real_usage,
                'our_usage': our_usage,
                'diff': diff
            }
            
            if tx in real_gas and tx in our_gas:
                rows_both_positive.append(row_data)
            elif tx in our_gas:
                rows_only_our.append(row_data)
            else:
                rows_only_real.append(row_data)
            
            total_real += real_usage
            total_our += our_usage

    # Sort all groups by delta
    rows_both_positive.sort(key=lambda x: x['diff'], reverse=True)
    rows_only_our.sort(key=lambda x: x['diff'], reverse=True)
    rows_only_real.sort(key=lambda x: x['diff'], reverse=True)

    print("\nGas Usage Comparison:")
    print(f"{'Transaction Hash':<66} {'Real Gas':>15} {'Our Gas':>15} {'Diff':>15}")
    print("-" * 113)
    
    # Print transactions with both gas usage
    if rows_both_positive:
        print(f"{'Present in both blocks:':<113}")
        print("-" * 113)
        for row in rows_both_positive:
            print(f"{row['tx']:<66} {row['real_usage']:>15} {row['our_usage']:>15} {row['diff']:>15}")

    # Print separator if needed
    if rows_both_positive and rows_only_our:
        print("-" * 113)

    # Print transactions only in our block
    if rows_only_our:
        print(f"{'Only in our block:':<113}")
        print("-" * 113)
        for row in rows_only_our:
            print(f"{row['tx']:<66} {row['real_usage']:>15} {row['our_usage']:>15} {row['diff']:>15}")

    # Print separator if needed
    if rows_only_our and rows_only_real:
        print("-" * 113)

    # Print transactions only in real block
    if rows_only_real:
        print(f"{'Only in real block:':<113}")
        print("-" * 113)
        for row in rows_only_real:
            print(f"{row['tx']:<66} {row['real_usage']:>15} {row['our_usage']:>15} {row['diff']:>15}")

    # Print totals
    print("=" * 113)
    print(f"{'TOTAL':<66} {total_real:>15} {total_our:>15} {total_our - total_real:>15}")
    if total_real > 0:
        print(f"{'RELATIVE DIFFERENCE':<66} {'':<15} {'':<15} {((total_our/total_real)-1)*100:>14.2f}%")
    else:
        print(f"{'RELATIVE DIFFERENCE':<66} {'':<15} {'':<15} {'inf':>14}")

    return {
        'total_real_gas': total_real,
        'total_our_gas': total_our,
        'difference': (total_our/total_real)-1 if total_real > 0 else float('inf')
    }



class SolverI: 
    """interface for the solver"""
    def __init__(self):
        pass 
    
    def new_bool_var(self, name):
        """creates a fresh boolean variable with a new index"""
        pass
    
    def sum_list_leq_var(self, var_list, var):
        """creates a new constraint sum(var_list) <= var"""
        pass
    def sum_list_geq_var(self, var_list, var):
        """creates a new constraint sum(var_list) >= var"""
        pass
    def sum_list_eq_var(self, var_list, var):
        """creates a new constraint sum(var_list) == var"""
        pass


    def sum_list_leq_val(self, var_list, var):
        """creates a new constraint sum(var_list) <= var"""
        pass
    def sum_list_geq_val(self, var_list, var):
        """creates a new constraint sum(var_list) >= var"""
        pass
    def sum_list_eq_val(self, var_list, var):
        """creates a new constraint sum(var_list) == var"""
        pass

    def maximize_sum_list(self, var_list, coeff_list):
        """maximizes the sum of the variables in the list"""
        pass

    def solve(self):
        """solves the problem, returns 'OPTIMAL', 'INFEASIBLE', or 'UNKNOWN'"""
        pass

    def value(self, var):
        """returns the value of the variable"""
        pass


    
class OrToolsSolver(SolverI):
    class WrappedVar:
        def __init__(self, var, solver, name=""):
            self._var = var
            self._solver = solver
            self.name = name
        
        def value(self):
            return self._solver.Value(self._var)
        
        def Value(self):
            return self._solver.Value(self._var)

    def __init__(self):
        self.model = cp_model.CpModel()
        self.solver = cp_model.CpSolver()
        self.variables = {}
        self.wrapped_variables = {}
        self.obj_direction = None
        self.obj_terms = []
        
    def new_bool_var(self, name):
        var = self.model.NewBoolVar(name)
        self.variables[name] = var
        wrapped_var = self.WrappedVar(var, self.solver, name=name)
        self.wrapped_variables[name] = wrapped_var
        return wrapped_var
    
    def sum_list_leq_var(self, var_list, var):
        if SOLVE_VERBOSITY > 10:
            print(f"sum_list_leq_var: sum({[v.name for v in var_list]}) <= {var.name}")
        sum_terms = [v._var for v in var_list]
        self.model.Add(sum(sum_terms) <= var._var)
    
    def sum_list_geq_var(self, var_list, var):
        if SOLVE_VERBOSITY > 10:
            print(f"sum_list_geq_var: sum({[v.name for v in var_list]}) >= {var.name}")
        sum_terms = [v._var for v in var_list]
        self.model.Add(sum(sum_terms) >= var._var)
    
    def sum_list_eq_var(self, var_list, var):
        if SOLVE_VERBOSITY > 10:
            print(f"sum_list_eq_var: sum({[v.name for v in var_list]}) == {var.name}")
        sum_terms = [v._var for v in var_list]
        self.model.Add(sum(sum_terms) == var._var)
    
    def sum_list_leq_val(self, var_list, val):
        if SOLVE_VERBOSITY > 10:
            print(f"sum_list_leq_val: sum({[v.name for v in var_list]}) <= {val}")
        sum_terms = [v._var for v in var_list]
        self.model.Add(sum(sum_terms) <= val)
    
    def sum_list_geq_val(self, var_list, val):
        if SOLVE_VERBOSITY > 10:
            print(f"sum_list_geq_val: sum({[v.name for v in var_list]}) >= {val}")
        sum_terms = [v._var for v in var_list]
        self.model.Add(sum(sum_terms) >= val)
    
    def sum_list_eq_val(self, var_list, val):
        if SOLVE_VERBOSITY > 10:
            print(f"sum_list_eq_val: sum({[v.name for v in var_list]}) == {val}")
        sum_terms = [v._var for v in var_list]
        self.model.Add(sum(sum_terms) == val)
    
    def maximize_sum_list(self, var_list, coeff_list):
        if SOLVE_VERBOSITY > 10:
            zipped_to_print = list(zip(var_list, coeff_list))
            print("expression:" + " + ".join([f"{v.name} * {c}" for v, c in zipped_to_print]))
        self.obj_direction = "max"
        self.obj_terms = [v._var * c for v, c in zip(var_list, coeff_list)]
        self.model.Maximize(sum(self.obj_terms))
    
    def solve(self):
        status = self.solver.Solve(self.model)
        if status == cp_model.OPTIMAL:
            logger.info(f"Objective Value OrTools: {self.solver.ObjectiveValue()}")
            total = 0
            for var, coeff in zip(self.wrapped_variables.values(), self.obj_terms):
                val = self.solver.Value(var._var)
                if val == 1:
                    total += coeff
            return "OPTIMAL"
        elif status == cp_model.INFEASIBLE:
            return "INFEASIBLE"
        else:
            return "UNKNOWN"
    
    def value(self, var):
        return var.value()



class GurobiSolver(SolverI):
    class WrappedVar:
        def __init__(self, var, solver):
            self._var = var
            self._solver = solver
        
        def value(self):
            try:
                return self._var.X  # Gurobi stores solution in .X
            except AttributeError:
                return None
        
        def Value(self):
            return self.value()

    def __init__(self):
        self.model = gp.Model("problem")
        self.model.setParam('OutputFlag', 0)
        self.model.setParam('MIPGap', 0)
        self.model.setParam('ConcurrentJobs', 10)

        self.variables = {}
        self.wrapped_variables = {}
        self.obj_terms = []  # Store the objective terms
        
    def new_bool_var(self, name):
        var = self.model.addVar(vtype=GRB.BINARY, name=name)  
        self.variables[name] = var
        wrapped_var = self.WrappedVar(var, self)
        self.wrapped_variables[name] = wrapped_var
        return wrapped_var
    
    def sum_list_leq_var(self, var_list, var):
        sum_terms = [v._var for v in var_list]
        self.model.addConstr(gp.quicksum(sum_terms) <= var._var)
    
    def sum_list_geq_var(self, var_list, var):
        sum_terms = [v._var for v in var_list]
        self.model.addConstr(gp.quicksum(sum_terms) >= var._var)
    
    def sum_list_eq_var(self, var_list, var):
        sum_terms = [v._var for v in var_list]
        self.model.addConstr(gp.quicksum(sum_terms) == var._var)
    
    def sum_list_leq_val(self, var_list, val):
        sum_terms = [v._var for v in var_list]
        self.model.addConstr(gp.quicksum(sum_terms) <= val)
    
    def sum_list_geq_val(self, var_list, val):
        sum_terms = [v._var for v in var_list]
        self.model.addConstr(gp.quicksum(sum_terms) >= val)
    
    def sum_list_eq_val(self, var_list, val):
        sum_terms = [v._var for v in var_list]
        self.model.addConstr(gp.quicksum(sum_terms) == val)
    
    def maximize_sum_list(self, var_list, coeff_list):
        self.obj_terms = list(zip(var_list, coeff_list))
        # Create objective without any scaling
        obj_expr = gp.quicksum(v._var * float(c) for v, c in zip(var_list, coeff_list))
        self.model.setObjective(obj_expr, GRB.MAXIMIZE)
    
    def solve(self):
        try:
            self.model.optimize()
            
            if self.model.Status == GRB.OPTIMAL:
                # Calculate objective manually
                obj_val = sum(c for var, c in self.obj_terms if self.value(var) == 1)
                
                # Store the actual objective value
                self.objective_value = obj_val
                return "OPTIMAL"
            elif self.model.Status == GRB.INFEASIBLE:
                return "INFEASIBLE"
            else:
                return "UNKNOWN"
                
        except gp.GurobiError:
            return "UNKNOWN"
    
    def value(self, var):
        try:
            val = var._var.X
            # Since we're using binary variables, round to 0 or 1
            return round(val)
        except AttributeError:
            return None



class CplexSolver(SolverI):
    class WrappedVar:
        def __init__(self, var_name, solver):
            self._var = var_name  # Store variable name
            self._solver = solver
        
        def value(self):
            return self._solver.get_value(self._var)
        
        def Value(self):
            return self.value()

    def __init__(self):
        self.model = cplex.Cplex()
        self.model.set_results_stream(None)  # Suppress output
        self.model.set_warning_stream(None)
        self.variables = {}  # name -> index
        self.wrapped_variables = {}  # name -> WrappedVar
        self.obj_terms = []
        self.solution = None
        
    def new_bool_var(self, name):
        # Add binary variable to CPLEX model
        var_index = self.model.variables.get_num()
        self.model.variables.add(
            types=[self.model.variables.type.binary],
            names=[name]
        )
        self.variables[name] = var_index
        wrapped_var = self.WrappedVar(name, self)
        self.wrapped_variables[name] = wrapped_var
        return wrapped_var
    
    def sum_list_leq_var(self, var_list, var):
        # sum(var_list) <= var
        constraint_vars = [v._var for v in var_list] + [var._var]
        coefficients = [1.0] * len(var_list) + [-1.0]
        self.model.linear_constraints.add(
            lin_expr=[cplex.SparsePair(constraint_vars, coefficients)],
            senses=["L"],
            rhs=[0.0]
        )
    
    def sum_list_geq_var(self, var_list, var):
        # sum(var_list) >= var
        constraint_vars = [v._var for v in var_list] + [var._var]
        coefficients = [1.0] * len(var_list) + [-1.0]
        self.model.linear_constraints.add(
            lin_expr=[cplex.SparsePair(constraint_vars, coefficients)],
            senses=["G"],
            rhs=[0.0]
        )
    
    def sum_list_eq_var(self, var_list, var):
        # sum(var_list) == var
        constraint_vars = [v._var for v in var_list] + [var._var]
        coefficients = [1.0] * len(var_list) + [-1.0]
        self.model.linear_constraints.add(
            lin_expr=[cplex.SparsePair(constraint_vars, coefficients)],
            senses=["E"],
            rhs=[0.0]
        )
    
    def sum_list_leq_val(self, var_list, val):
        # sum(var_list) <= val
        constraint_vars = [v._var for v in var_list]
        coefficients = [1.0] * len(var_list)
        self.model.linear_constraints.add(
            lin_expr=[cplex.SparsePair(constraint_vars, coefficients)],
            senses=["L"],
            rhs=[float(val)]
        )
    
    def sum_list_geq_val(self, var_list, val):
        # sum(var_list) >= val
        constraint_vars = [v._var for v in var_list]
        coefficients = [1.0] * len(var_list)
        self.model.linear_constraints.add(
            lin_expr=[cplex.SparsePair(constraint_vars, coefficients)],
            senses=["G"],
            rhs=[float(val)]
        )
    
    def sum_list_eq_val(self, var_list, val):
        # sum(var_list) == val
        constraint_vars = [v._var for v in var_list]
        coefficients = [1.0] * len(var_list)
        self.model.linear_constraints.add(
            lin_expr=[cplex.SparsePair(constraint_vars, coefficients)],
            senses=["E"],
            rhs=[float(val)]
        )
    
    def maximize_sum_list(self, var_list, coeff_list):
        # Store objective terms for verification
        self.obj_terms = list(zip(var_list, coeff_list))
        
        # Set objective in CPLEX model
        var_names = [v._var for v in var_list]
        self.model.objective.set_sense(self.model.objective.sense.maximize)
        self.model.objective.set_linear(zip(var_names, [float(c) for c in coeff_list]))
    
    def solve(self):
        try:
            self.model.solve()
            
            if self.model.solution.get_status() == self.model.solution.status.optimal:
                # Calculate objective manually to verify
                obj_val = sum(c for var, c in self.obj_terms if self.value(var) == 1)
                print(f">>>>>>>>> Objective Value CPLEX:", obj_val)
                print(f"CPLEX internal objective value: {self.model.solution.get_objective_value()}")
                self.solution = self.model.solution
                return "OPTIMAL"
            elif self.model.solution.get_status() == self.model.solution.status.infeasible:
                return "INFEASIBLE"
            else:
                return "UNKNOWN"
                
        except CplexError as e:
            print(f"CPLEX Error: {str(e)}")
            return "UNKNOWN"
    
    def get_value(self, var_name):
        if self.solution is None:
            return None
        try:
            val = self.solution.get_values(var_name)
            return round(val)  # Round to nearest integer since we're using binary variables
        except CplexError:
            return None
    
    def value(self, var):
        return self.get_value(var._var)



def build_and_solve_ilp_2(constraints_df):
    """Build and solve ILP model using OR-Tools CP-SAT solver"""
    model = cp_model.CpModel()
    solver = cp_model.CpSolver()
    
    # Initialize variables dictionaries (we'll store OR-Tools vars here)
    tx_vars_ortools = {}
    row_vars_ortools = {}
    
    # Also create PuLP-compatible dictionaries for return value compatibility
    tx_vars = {}
    row_vars = {}
    
    # Get unique block number
    block_number = constraints_df['block_number'].iloc[0]
    
    # Process hash_to_idx mappings
    hash_to_idx = {}
    idx_to_hash = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'hash_to_idx'].iterrows():
        hash_to_idx[row['a']] = int(row['b'])
        idx_to_hash[int(row['b'])] = row['a']
        tx_vars_ortools[row['a']] = model.NewBoolVar(f"tx_{row['a']}")
        tx_vars[row['a']] = tx_vars_ortools[row['a']]  # Store for compatibility
    
    # Process row_vars mappings
    row_uuid_to_idx = {}
    idx_to_row_uuid = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_vars'].iterrows():
        row_uuid_to_idx[row['a']] = int(row['b'])
        idx_to_row_uuid[int(row['b'])] = row['a']
        row_vars_ortools[row['a']] = model.NewBoolVar(f"row_{row['a']}")
        row_vars[row['a']] = row_vars_ortools[row['a']]  # Store for compatibility

    # Map rows to transactions
    row_to_tx = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_tx_idx'].iterrows():
        row_idx = int(row['a'])
        tx_idx = int(row['b'])
        row_uuid = idx_to_row_uuid[row_idx]
        tx_hash = idx_to_hash[tx_idx]
        row_to_tx[row_uuid] = tx_hash

    # For each row, if it's selected, its transaction must be selected
    for row_uuid, tx_hash in row_to_tx.items():
        model.Add(row_vars_ortools[row_uuid] <= tx_vars_ortools[tx_hash])

    # For each transaction, if it's selected, exactly one of its rows must be selected
    tx_to_rows = {}
    for row_uuid, tx_hash in row_to_tx.items():
        if tx_hash not in tx_to_rows:
            tx_to_rows[tx_hash] = []
        tx_to_rows[tx_hash].append(row_uuid)

    for tx_hash, row_uuids in tx_to_rows.items():
        # If tx is selected, exactly one row must be selected
        model.Add(sum(row_vars_ortools[r] for r in row_uuids) == tx_vars_ortools[tx_hash])
    
    # Process conflicting_pairs_idx
    for _, row in constraints_df[constraints_df['constraint_type'] == 'conflicting_pairs_idx'].iterrows():
        tx1 = idx_to_hash[int(row['a'])]
        tx2 = idx_to_hash[int(row['b'])]
        model.Add(tx_vars_ortools[tx1] + tx_vars_ortools[tx2] <= 1)
    
    # Process implication_pairs_idx
    key_implies_some_of_values = dict()
    for _, row in constraints_df[constraints_df['constraint_type'] == 'implication_pairs_idx'].iterrows():
        # if int(row['a']) not in key_implies_some_of_values:
        #     key_implies_some_of_values[int(row['a'])] = set()
        # key_implies_some_of_values[int(row['a'])].add(int(row['b']))
        if int(row['b']) not in key_implies_some_of_values:
            key_implies_some_of_values[int(row['b'])] = []
        key_implies_some_of_values[int(row['b'])].append(int(row['a']))

    for key, values in key_implies_some_of_values.items():
        # prob += key <= lpSum(tx_vars[a] for a in values), f"implication_{idx_to_hash[key]}_some_of_{values}"
        model.Add(sum(tx_vars_ortools[idx_to_hash[a]] for a in values) >= tx_vars_ortools[idx_to_hash[key]])

    # Process conflict_rows_idx
    for _, row in constraints_df[constraints_df['constraint_type'] == 'conflict_rows_idx'].iterrows():
        row1_uuid = idx_to_row_uuid[int(row['a'])]
        row2_uuid = idx_to_row_uuid[int(row['b'])]
        model.Add(row_vars_ortools[row1_uuid] + row_vars_ortools[row2_uuid] <= 1)
    
    # Process row_uuid_idx_to_reward for objective function
    rewards = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_reward'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        reward = float(row['b'])
        rewards[row_uuid] = reward

    # set gas bounds 
    # for each row, we take the gas prediciton 
    # the sum of choosen rows should not give more than 30_000_000 gas
    row_uuid_to_gas = {}
    overall_gas_terms = []
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_gas'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        gas = float(row['b'])
        row_uuid_to_gas[row_uuid] = int(gas)
        overall_gas_terms.append(row_uuid_to_gas[row_uuid] * row_vars_ortools[row_uuid])
    model.Add(sum(overall_gas_terms) <= 30_000_000)

    # Set objective function
    objective_terms = []
    for row_uuid, reward in rewards.items():
        # OR-Tools requires integer coefficients, so we'll scale up
        scaled_reward = int(reward)
        objective_terms.append(scaled_reward * row_vars_ortools[row_uuid])
    model.Maximize(sum(objective_terms))
    
    # Solve the problem
    status = solver.Solve(model)

    # Create a PuLP-compatible problem object for return value compatibility
    class DummyProblem:
        def __init__(self, status, objective):
            self.status = status
            self._objective = objective
        
        @property
        def objective(self):
            return self._objective

    # Calculate objective value
    objective_value = 0
    if status == cp_model.OPTIMAL:
        for row_uuid, reward in rewards.items():
            if solver.Value(row_vars_ortools[row_uuid]) == 1:
                objective_value += reward

    prob = DummyProblem(status, objective_value)

    # Wrap the OR-Tools variables in a PuLP-compatible interface
    class WrappedVar:
        def __init__(self, var, solver):
            self._var = var
            self._solver = solver
        
        def value(self):
            return self._solver.Value(self._var)

    # Wrap all variables for compatibility
    for tx_hash in tx_vars:
        tx_vars[tx_hash] = WrappedVar(tx_vars_ortools[tx_hash], solver)
    for row_uuid in row_vars:
        row_vars[row_uuid] = WrappedVar(row_vars_ortools[row_uuid], solver)

    return prob, tx_vars, row_vars, idx_to_hash, idx_to_row_uuid



def build_and_solve_ilp_3(constraints_df, solver):
    """Build and solve ILP model using provided solver implementing SolverI interface"""
    # Initialize variables dictionaries
    tx_vars = {}
    row_vars = {}
    
    # Get unique block number
    block_number = constraints_df['block_number'].iloc[0]
    
    # Process hash_to_idx mappings
    hash_to_idx = {}
    idx_to_hash = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'hash_to_idx'].iterrows():
        hash_to_idx[row['a']] = int(row['b'])
        idx_to_hash[int(row['b'])] = row['a']
        tx_vars[row['a']] = solver.new_bool_var(f"tx_{row['a']}")
    
    # Process row_vars mappings
    row_uuid_to_idx = {}
    idx_to_row_uuid = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_vars'].iterrows():
        row_uuid_to_idx[row['a']] = int(row['b'])
        idx_to_row_uuid[int(row['b'])] = row['a']
        row_vars[row['a']] = solver.new_bool_var(f"row_{row['a']}")

    # Map rows to transactions
    row_to_tx = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_tx_idx'].iterrows():
        row_idx = int(row['a'])
        tx_idx = int(row['b'])
        row_uuid = idx_to_row_uuid[row_idx]
        tx_hash = idx_to_hash[tx_idx]
        row_to_tx[row_uuid] = tx_hash

    # For each row, if it's selected, its transaction must be selected
    for row_uuid, tx_hash in row_to_tx.items():
        solver.sum_list_leq_var([row_vars[row_uuid]], tx_vars[tx_hash])

    # For each transaction, if it's selected, exactly one of its rows must be selected
    tx_to_rows = {}
    for row_uuid, tx_hash in row_to_tx.items():
        if tx_hash not in tx_to_rows:
            tx_to_rows[tx_hash] = []
        tx_to_rows[tx_hash].append(row_uuid)

    for tx_hash, row_uuids in tx_to_rows.items():
        # If tx is selected, exactly one row must be selected
        solver.sum_list_eq_var([row_vars[r] for r in row_uuids], tx_vars[tx_hash])
    
    # Process conflicting_pairs_idx
    for _, row in constraints_df[constraints_df['constraint_type'] == 'conflicting_pairs_idx'].iterrows():
        tx1 = idx_to_hash[int(row['a'])]
        tx2 = idx_to_hash[int(row['b'])]
        solver.sum_list_leq_val([tx_vars[tx1], tx_vars[tx2]], 1)
    
    # Process implication_pairs_idx
    key_implies_some_of_values = dict()
    for _, row in constraints_df[constraints_df['constraint_type'] == 'implication_pairs_idx'].iterrows():
        if int(row['b']) not in key_implies_some_of_values:
            key_implies_some_of_values[int(row['b'])] = []
        key_implies_some_of_values[int(row['b'])].append(int(row['a']))

    for key, values in key_implies_some_of_values.items():
        solver.sum_list_geq_var([tx_vars[idx_to_hash[a]] for a in values], tx_vars[idx_to_hash[key]])

    # Process conflict_rows_idx
    for _, row in constraints_df[constraints_df['constraint_type'] == 'conflict_rows_idx'].iterrows():
        row1_uuid = idx_to_row_uuid[int(row['a'])]
        row2_uuid = idx_to_row_uuid[int(row['b'])]
        solver.sum_list_leq_val([row_vars[row1_uuid], row_vars[row2_uuid]], 1)
    
    # Process row_uuid_idx_to_reward for objective function
    rewards = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_reward'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        reward = float(row['b'])
        rewards[row_uuid] = reward

    # Set gas bounds
    row_uuid_to_gas = {}
    gas_constrained_vars = []
    gas_coefficients = []
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_gas'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        gas = float(row['b'])
        row_uuid_to_gas[row_uuid] = int(gas)
        gas_constrained_vars.append(row_vars[row_uuid])
        gas_coefficients.append(row_uuid_to_gas[row_uuid])
    
    solver.sum_list_leq_val(gas_constrained_vars, 30_000_000)

    # Set objective function
    objective_vars = []
    objective_coeffs = []
    for row_uuid, reward in rewards.items():
        scaled_reward = int(reward)
        objective_vars.append(row_vars[row_uuid])
        objective_coeffs.append(scaled_reward)
    solver.maximize_sum_list(objective_vars, objective_coeffs)
    
    
    # Solve the problem
    status = solver.solve()

    # Create a problem object for return value compatibility
    class DummyProblem:
        def __init__(self, status, objective):
            self.status = status
            self._objective = objective
        
        @property
        def objective(self):
            return self._objective

    # Calculate objective value
    objective_value = 0
    if status == "OPTIMAL":
        for row_uuid, reward in rewards.items():
            if solver.value(row_vars[row_uuid]) == 1:
                objective_value += reward

    prob = DummyProblem(status, objective_value)

    return prob, tx_vars, row_vars, idx_to_hash, idx_to_row_uuid



def build_and_solve_ilp_4(
        constraints_df, 
        solver, 
        table_df, 
        max_remove_cycle_iterations=100, 
        block_number=None,
        include_only_txs=[]):
    """Build and solve ILP model using provided solver implementing SolverI interface
    Unlike build_and_solve_ilp_3, makes sure that no cycles are present in the graph
    """


    pure_solving_time = 0

    # Initialize variables dictionaries
    tx_vars = {}
    row_vars = {}
    
    # Get unique block number
    block_number = constraints_df['block_number'].iloc[0]
    
    # Process hash_to_idx mappings
    hash_to_idx = {}
    idx_to_hash = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'hash_to_idx'].iterrows():
        hash_to_idx[row['a']] = int(row['b'])
        idx_to_hash[int(row['b'])] = row['a']
        tx_vars[row['a']] = solver.new_bool_var(f"tx_{row['a']}")

    debug_tx = "0x6d80a81100dc622be15473cdc86828bf2a257e69b27334cf74bf5e5bafa3bce2"
    debug_tx_var = tx_vars[debug_tx] if debug_tx in tx_vars else None
    
    # Process row_vars mappings
    row_uuid_to_idx = {}
    idx_to_row_uuid = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_vars'].iterrows():
        row_uuid_to_idx[row['a']] = int(row['b'])
        idx_to_row_uuid[int(row['b'])] = row['a']
        row_vars[row['a']] = solver.new_bool_var(f"row_{row['a']}")


    debug_row_uuid = "422ae017"
    debug_row_var = row_vars[debug_row_uuid] if debug_row_uuid in row_vars else None


    # Map rows to transactions
    row_to_tx = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_tx_idx'].iterrows():
        row_idx = int(row['a'])
        tx_idx = int(row['b'])
        row_uuid = idx_to_row_uuid[row_idx]
        tx_hash = idx_to_hash[tx_idx]
        row_to_tx[row_uuid] = tx_hash


    for _, row in constraints_df[constraints_df['constraint_type'] == 'tx_idx_to_neighborhood'].iterrows():
        row_idx = int(row['a'])
        row_uuid = idx_to_row_uuid[row_idx]
        tx_hash = row_to_tx[row_uuid]

        neighborhood_tx_idx = row['b'].split(";")
        neighborhood_tx_idx = [int(a) for a in neighborhood_tx_idx]
        neighborhood_tx_hash = [idx_to_hash[int(tx_idx)] for tx_idx in neighborhood_tx_idx]
        
        tx_index = neighborhood_tx_hash.index(tx_hash)
        row_var = row_vars[row_uuid]

        # print("=====================================")
        # print(f"tx_hash: {tx_hash}")
        # print(f"neighborhood_tx_hash: {neighborhood_tx_hash}")
        # print(f"tx_index: {tx_index}")
        # print(f"neighborhood_tx_idx: {neighborhood_tx_idx}")
        # print(f"row_uuid: {row_uuid}")
        # print(f"row_var: {row_var}")
        


        # now add the constraints neighborhood[i] >= row_var for all i < tx_index
        for i in range(tx_index + 1):
            tx_i = tx_vars[neighborhood_tx_hash[i]]
            solver.sum_list_geq_var([tx_i], row_var)
        #     print(f"adding constraint {neighborhood_tx_hash[i]} >= {row_uuid}")
        # print("=====================================")



    # For each transaction, if it's selected, exactly one of its rows must be selected
    tx_to_rows = {}
    for row_uuid, tx_hash in row_to_tx.items():
        if tx_hash not in tx_to_rows:
            tx_to_rows[tx_hash] = []
        tx_to_rows[tx_hash].append(row_uuid)


    # print("THIS ROWS:", tx_to_rows[debug_tx])  

    for tx_hash, row_uuids in tx_to_rows.items():
        # If tx is selected, exactly one row must be selected
        # if tx_hash == debug_tx:
        #     print(f"THIS VERY SPECIAL: {row_uuids} == {tx_hash}")

        solver.sum_list_eq_var([row_vars[r] for r in row_uuids], tx_vars[tx_hash])
    
    # Process conflicting_pairs_idx
    for _, row in constraints_df[constraints_df['constraint_type'] == 'conflicting_pairs_idx'].iterrows():
        tx1 = idx_to_hash[int(row['a'])]
        tx2 = idx_to_hash[int(row['b'])]

        if SOLVE_VERBOSITY > 4:
            print(f"Conflicting: {tx1} -- {tx2}")
        solver.sum_list_leq_val([tx_vars[tx1], tx_vars[tx2]], 1)

        # if tx1 == debug_tx or tx2 == debug_tx:
        #     print(f"THIS VERY SPECIAL TX CONFLICT: {tx1} -- {tx2}")
    
    # Process implication_pairs_idx
    key_implies_some_of_values = dict()
    for _, row in constraints_df[constraints_df['constraint_type'] == 'implication_pairs_idx'].iterrows():
        if int(row['b']) not in key_implies_some_of_values:
            key_implies_some_of_values[int(row['b'])] = []
        key_implies_some_of_values[int(row['b'])].append(int(row['a']))


    for key, values in key_implies_some_of_values.items():
        key_hashes = [idx_to_hash[a] for a in values]
        key_vars = [tx_vars[h] for h in key_hashes]
        value_hash = idx_to_hash[key]
        value_var = tx_vars[value_hash]
        solver.sum_list_geq_var(key_vars, value_var)

        key_decoded = idx_to_hash[key]
        value_decoded = [idx_to_hash[a] for a in values]
        # print(f"KEY = {key_decoded} VALUE = {value_decoded}")

        # if debug_tx in key_hashes or value_hash == debug_tx:
        #     print(f"THIS VERY SPECIAL IMPLICATION: {key_hashes} >= {value_hash}")
        

    # Process conflict_rows_idx
    for _, row in constraints_df[constraints_df['constraint_type'] == 'conflict_rows_idx'].iterrows():
        row1_uuid = idx_to_row_uuid[int(row['a'])]
        row2_uuid = idx_to_row_uuid[int(row['b'])]
        solver.sum_list_leq_val([row_vars[row1_uuid], row_vars[row2_uuid]], 1)

        # if row1_uuid == debug_row_uuid or row2_uuid == debug_row_uuid:
        #     print(f"THIS VERY SPECIAL ROW CONFLICT: {row1_uuid} -- {row2_uuid}")
    
    # Process row_uuid_idx_to_reward for objective function
    rewards = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_reward'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        reward = float(row['b'])
        rewards[row_uuid] = reward



    # Set gas bounds
    row_uuid_to_gas = {}
    gas_constrained_vars = []
    gas_coefficients = []
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_gas'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        gas = float(row['b'])
        row_uuid_to_gas[row_uuid] = int(gas)
        gas_constrained_vars.append(row_vars[row_uuid])
        gas_coefficients.append(row_uuid_to_gas[row_uuid])
    
    solver.sum_list_leq_val(gas_constrained_vars, 30_000_000)

    # all_tx_vars = list(tx_vars.values())
    # # for testing, add them all to sum to 0
    # solver.sum_list_leq_val(all_tx_vars, 0)

    # Set objective function
    objective_vars = []
    objective_coeffs = []
    for row_uuid, reward in rewards.items():
        scaled_reward = int(reward)
        objective_vars.append(row_vars[row_uuid])
        # if row_uuid == debug_row_uuid:
        #     print(f"THIS VERY SPECIAL ROW REWARD: {row_uuid} -- {scaled_reward}")

        objective_coeffs.append(scaled_reward)
    solver.maximize_sum_list(objective_vars, objective_coeffs)
    
    # now if include_only_tx is not empty, we should add constraints to include only those txs
    if len(include_only_txs) > 0:
        for tx in tx_vars:
            if tx not in include_only_txs:
                solver.sum_list_eq_val([tx_vars[tx]], 0)
                # if tx == debug_tx:
                #     print(f"THIS VERY SPECIAL EQ 0: {tx}")
    
    # Solve the problem
    time_start = time()
    status = solver.solve()
    pure_solving_time = time() - time_start

    chosen_tx_hash_to_chosen_row_uuid = {}
    chosen_row_uuid_to_chosen_tx_hash = {}
    for row_uuid, tx_hash in row_to_tx.items():
        if solver.value(row_vars[row_uuid]) == 1:
            chosen_tx_hash_to_chosen_row_uuid[tx_hash] = row_uuid
            chosen_row_uuid_to_chosen_tx_hash[row_uuid] = tx_hash


    # print("THIS VERY SPECIAL:", debug_tx_var.value())
    # print("THIS VERY SPECIAL ROW:", debug_row_var.value())
    G = build_graph(tx_vars, row_vars, constraints_df, table_df)

    # check if there is a cycle
    remove_cycle_iterations = 0
    while not nx.is_directed_acyclic_graph(G):
        # print(">>>>>>>>>>>>>>>>>>>>>>>>>> REMOVING CYCLES")
        logger.info(f"For block: {block_number} we have cycles, removing iter: {remove_cycle_iterations}")
        # 1. find all cycles and record them 
        simple_cycles = list(nx.simple_cycles(G))

        for cycle in simple_cycles:
            shorten_names = [str(tx_elem)[:8] for tx_elem in cycle]
            logger.info(f"Block: {block_number} Cycle: {shorten_names}")

        # now we need to ask the solver to remove the cycles by setting that sum of all vertices along
        # the cycle should be less than the number of vertices in the cycle - 1
        simple_cycles_vars = []
        for cycle in simple_cycles:    
            cycle_vars = [row_vars[chosen_tx_hash_to_chosen_row_uuid[tx_hash]] for tx_hash in cycle]
            simple_cycles_vars.append(cycle_vars)

        for cycles in simple_cycles_vars:
            cycle_count = len(cycles)
            solver.sum_list_leq_val(cycles, cycle_count - 1)

        # solve the problem again 
        resolve_start_time = time()
        status = solver.solve()
        pure_solving_time += time() - resolve_start_time

        chosen_tx_hash_to_chosen_row_uuid = {}
        chosen_row_uuid_to_chosen_tx_hash = {}
        for row_uuid, tx_hash in row_to_tx.items():
            if solver.value(row_vars[row_uuid]) == 1:
                chosen_tx_hash_to_chosen_row_uuid[tx_hash] = row_uuid
                chosen_row_uuid_to_chosen_tx_hash[row_uuid] = tx_hash


        G = build_graph(tx_vars, row_vars, constraints_df, table_df)

        remove_cycle_iterations += 1

        # if we have tried too many times, we should break
        if remove_cycle_iterations > max_remove_cycle_iterations:
            logger.error(f"For block: {block_number} after {max_remove_cycle_iterations} iterations, we still have cycles")
            break
    
    logger.info(f"For block: {block_number} pure solving time: {pure_solving_time}")

    # Create a problem object for return value compatibility
    class DummyProblem:
        def __init__(self, status, objective):
            self.status = status
            self._objective = objective
        
        @property
        def objective(self):
            return self._objective

    # Calculate objective value
    objective_value = 0
    if status == "OPTIMAL":
        for row_uuid, reward in rewards.items():
            if solver.value(row_vars[row_uuid]) == 1:
                objective_value += reward

    prob = DummyProblem(status, objective_value)

    return prob, tx_vars, row_vars, idx_to_hash, idx_to_row_uuid


def print_solution(prob, tx_vars, row_vars, constraints_df, block_number=None):
    """Print solution details"""
    print(f"Status for block: {block_number}: {LpStatus[prob.status]}")
    print(f"Objective value for block: {block_number}: {value(prob.objective)}")
    

    selected_tx_cnt = sum([1 for tx, var in tx_vars.items() if value(var) == 1])
    selected_row_cnt = sum([1 for row_uuid, var in row_vars.items() if value(var) == 1])

    print(f"ASSERT: {selected_tx_cnt} == {selected_row_cnt}")
    if selected_tx_cnt != selected_row_cnt:
        print(f"ERRRRRROOOOOOORRRRRR for block: {block_number}!!!!!!!!")
 
    print(f"\nSelected transactions for block {block_number}:")
    for tx, var in tx_vars.items():
        if value(var) == 1:

            print(f"  {tx}")
    
    print(f"\nSelected rows for block: {block_number}:")
    for row_uuid, var in row_vars.items():
        if value(var) == 1:
            print(f"  {row_uuid}")


def print_solution_2(prob, tx_vars, row_vars, constraints_df, block_number=None):
    """Print solution details"""
    if prob.status == cp_model.OPTIMAL:
        status_str = "Optimal"
    elif prob.status == cp_model.FEASIBLE:
        status_str = "Feasible"
    else:
        status_str = "No solution found"
    
    print(f"Status: {prob.status} for block: {block_number}")
    print(f"Objective value: {prob.objective} for block: {block_number}")
    
    print(f"\nSelected transactions: for block {block_number}:")
    for tx, var in tx_vars.items():
        if var.value() == 1:
            print(f"{tx}", end=";")
    
    print(f"\nSelected rows: for block {block_number}:")
    for row_uuid, var in row_vars.items():
        if var.value() == 1:
            print(f"{row_uuid}", end=";")


def solve_ilp(prob):
    # Solve the problem
    status = prob.solve()
    return status

def compare_rewards(prob, tx_vars, row_vars, constraints_df, df_tx, tx_to_priority_fee_per_gas, block_number):
    """
    Compare rewards between solution and real block, printing a table of fees
    """
    # Get mapping from idx to hash and row_uuid
    idx_to_hash = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'hash_to_idx'].iterrows():
        idx_to_hash[int(row['b'])] = row['a']
    
    idx_to_row_uuid = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_vars'].iterrows():
        idx_to_row_uuid[int(row['b'])] = row['a']
    
    # Get row to tx mapping
    row_to_tx = {}
    tx_to_row = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_tx_idx'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        tx_hash = idx_to_hash[int(row['b'])]
        row_to_tx[row_uuid] = tx_hash
        tx_to_row[tx_hash] = row_uuid

    # Get row rewards
    row_to_reward = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_reward'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        reward = float(row['b'])
        row_to_reward[row_uuid] = reward

    # Collect our solution fees
    our_fees = {}
    for row_uuid, var in row_vars.items():
        if var.value() == 1:
            tx_hash = row_to_tx[row_uuid]
            our_fees[tx_hash] = row_to_reward[row_uuid]
    
    # Collect real block fees
    real_fees = {}
    for _, row in df_tx.iterrows():
        tx_hash = row['hash']
        if tx_hash in tx_to_priority_fee_per_gas:
            real_fees[tx_hash] = row['gasused'] * tx_to_priority_fee_per_gas[tx_hash]

    # Process all transactions from both our solution and real block
    processed_txs = set(our_fees.keys()) | set(real_fees.keys())

    # Prepare data for printing
    rows_both_positive = []
    rows_only_our = []
    rows_only_real = []
    
    total_real = 0
    total_our = 0
    
    for tx in processed_txs:
        real_fee = real_fees.get(tx, 0)
        if real_fee <= 0:
            real_fee = 0
        our_fee = our_fees.get(tx, 0)
        if our_fee <= 0:
            our_fee = 0

        if real_fee > 0 or our_fee > 0:
            diff = our_fee - real_fee
            row_data = {
                'tx': tx,
                'real_fee': real_fee,
                'our_fee': our_fee,
                'diff': diff
            }
            
            if real_fee > 0 and our_fee > 0:
                rows_both_positive.append(row_data)
            elif real_fee == 0:
                rows_only_our.append(row_data)
            else:  # our_fee == 0
                rows_only_real.append(row_data)
            
            total_real += real_fee
            total_our += our_fee

    # Sort all groups by delta
    rows_both_positive.sort(key=lambda x: x['diff'], reverse=True)
    rows_only_our.sort(key=lambda x: x['diff'], reverse=True)
    rows_only_real.sort(key=lambda x: x['diff'], reverse=True)

    print(f"\nFee Comparison for Block {block_number}:")
    print(f"{'Transaction Hash':<66} {'Real Fee':>15} {'Our Fee':>15} {'Diff':>15}")
    print("-" * 113)
    
    # Print transactions with both fees positive
    if rows_both_positive:
        print(f"{'Both fees positive:':<113}")
        print("-" * 113)
        for row in rows_both_positive:
            print(f"{row['tx']:<66} {row['real_fee']:>15.2f} {row['our_fee']:>15.2f} {row['diff']:>15.2f}")

    # Print separator if needed
    if rows_both_positive and rows_only_our:
        print("-" * 113)

    # Print transactions with only our fee
    if rows_only_our:
        print(f"{'Only our fee positive:':<113}")
        print("-" * 113)
        for row in rows_only_our:
            print(f"{row['tx']:<66} {row['real_fee']:>15.2f} {row['our_fee']:>15.2f} {row['diff']:>15.2f}")

    # Print separator if needed
    if rows_only_our and rows_only_real:
        print("-" * 113)

    # Print transactions with only real fee
    if rows_only_real:
        print(f"{'Only real fee positive:':<113}")
        print("-" * 113)
        for row in rows_only_real:
            print(f"{row['tx']:<66} {row['real_fee']:>15.2f} {row['our_fee']:>15.2f} {row['diff']:>15.2f}")

    # Print totals
    print("=" * 113)
    print(f"{'TOTAL':<66} {total_real:>15.2f} {total_our:>15.2f} {total_our - total_real:>15.2f}")
    if total_real > 0:
        print(f"{'RELATIVE IMPROVEMENT':<66} {'':<15} {'':<15} {((total_our/total_real)-1)*100:>14.2f}%")
    else:
        print(f"{'RELATIVE IMPROVEMENT':<66} {'':<15} {'':<15} {'inf':>14}")

    return {
        'total_real_fee': total_real,
        'total_our_fee': total_our,
        'improvement': (total_our/total_real)-1 if total_real > 0 else float('inf')
    }

def compare_rewards_2(prob, tx_vars, row_vars, constraints_df, df_tx, tx_to_priority_fee_per_gas, block_number):
    """
    Compare rewards and gas usage between solution and real block
    """
    # Get mapping from idx to hash and row_uuid
    idx_to_hash = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'hash_to_idx'].iterrows():
        idx_to_hash[int(row['b'])] = row['a']
    
    idx_to_row_uuid = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_vars'].iterrows():
        idx_to_row_uuid[int(row['b'])] = row['a']
    
    # Get row to tx mapping
    row_to_tx = {}
    tx_to_row = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_tx_idx'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        tx_hash = idx_to_hash[int(row['b'])]
        row_to_tx[row_uuid] = tx_hash
        tx_to_row[tx_hash] = row_uuid

    # Get row rewards
    row_to_reward = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_reward'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        reward = float(row['b'])
        row_to_reward[row_uuid] = reward

    row_to_gas = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_gas'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        gas = float(row['b'])
        row_to_gas[row_uuid] = gas

    tx_to_predicted_gas = {}
    for tx, row in tx_to_row.items():
        tx_to_predicted_gas[tx] = row_to_gas[row]
    

    # Initialize dictionaries before using them
    our_fees = {}
    our_gas = {}
    real_fees = {}
    real_gas = {}

    # Collect our solution fees and gas
    for row_uuid, var in row_vars.items():
        if var.value() == 1:
            tx_hash = row_to_tx[row_uuid]
            our_fees[tx_hash] = row_to_reward[row_uuid]
            our_gas[tx_hash] = tx_to_predicted_gas.get(tx_hash, 0)
    
    # Collect real block fees and gas
    for _, row in df_tx.iterrows():
        tx_hash = row['hash']
        real_gas[tx_hash] = row['gasused']
        if tx_hash in tx_to_priority_fee_per_gas:
            real_fees[tx_hash] = row['gasused'] * tx_to_priority_fee_per_gas[tx_hash]

    # Now process all transactions
    processed_txs = set(our_fees.keys()) | set(real_fees.keys())

    # Prepare data for printing
    rows_both_positive = []
    rows_only_our = []
    rows_only_real = []
    
    total_real_fee = 0
    total_our_fee = 0
    total_real_gas = 0
    total_our_gas = 0
    
    for tx in processed_txs:
        real_fee = real_fees.get(tx, 0)
        if real_fee <= 0:
            real_fee = 0
        our_fee = our_fees.get(tx, 0)
        if our_fee <= 0:
            our_fee = 0

        real_gas_usage = real_gas.get(tx, 0)
        our_gas_usage = our_gas.get(tx, 0)
        gas_diff = our_gas_usage - real_gas_usage

        # If gas usage is the same, treat fee difference as zero
        fee_diff = our_fee - real_fee if gas_diff != 0 else 0

        if real_fee > 0 or our_fee > 0:
            row_data = {
                'tx': tx,
                'real_fee': real_fee,
                'our_fee': our_fee,
                'fee_diff': fee_diff,
                'real_gas': real_gas_usage,
                'our_gas': our_gas_usage,
                'gas_diff': gas_diff,
                'sort_key': (gas_diff, fee_diff)  # Tuple for sorting
            }
            
            if real_fee > 0 and our_fee > 0:
                rows_both_positive.append(row_data)
            elif real_fee == 0:
                rows_only_our.append(row_data)
            else:  # our_fee == 0
                rows_only_real.append(row_data)
            
            total_real_fee += real_fee
            total_our_fee += our_fee
            total_real_gas += real_gas_usage
            total_our_gas += our_gas_usage

    # Sort all groups by gas difference first, then fee difference (if gas difference is non-zero)
    rows_both_positive.sort(key=lambda x: x['sort_key'], reverse=True)
    rows_only_our.sort(key=lambda x: x['sort_key'], reverse=True)
    rows_only_real.sort(key=lambda x: x['sort_key'], reverse=True)

    print(f"\nFee and Gas Comparison for Block {block_number}:")
    print(f"{'Transaction Hash':<66} {'Real Fee':>15} {'Our Fee':>15} {'Fee Diff':>15} {'Real Gas':>15} {'Pred Gas':>15} {'Gas Diff':>15}")
    print("-" * 160)
    
    # Print transactions with both fees positive
    if rows_both_positive:
        print(f"{'Both fees positive:':<160}")
        print("-" * 160)
        for row in rows_both_positive:
            print(f"{row['tx']:<66} {row['real_fee']:>15.2f} {row['our_fee']:>15.2f} {row['fee_diff']:>15.2f} "
                  f"{row['real_gas']:>15} {row['our_gas']:>15} {row['gas_diff']:>15}")

    # Print separator if needed
    if rows_both_positive and rows_only_our:
        print("-" * 158)

    # Print transactions with only our fee
    if rows_only_our:
        print(f"{'Only our fee positive:':<160}")
        print("-" * 160)
        for row in rows_only_our:
            print(f"{row['tx']:<66} {row['real_fee']:>15.2f} {row['our_fee']:>15.2f} {row['fee_diff']:>15.2f} "
                  f"{row['real_gas']:>15} {row['our_gas']:>15} {row['gas_diff']:>15}")

    # Print separator if needed
    if rows_only_our and rows_only_real:
        print("-" * 160)

    # Print transactions with only real fee
    if rows_only_real:
        print(f"{'Only real fee positive:':<160}")
        print("-" * 160)
        for row in rows_only_real:
            print(f"{row['tx']:<66} {row['real_fee']:>15.2f} {row['our_fee']:>15.2f} {row['fee_diff']:>15.2f} "
                  f"{row['real_gas']:>15} {row['our_gas']:>15} {row['gas_diff']:>15}")

    # Print totals
    print("=" * 160)
    print(f"{'TOTAL':<66} {total_real_fee:>15.2f} {total_our_fee:>15.2f} {total_our_fee - total_real_fee:>15.2f} "
          f"{total_real_gas:>15} {total_our_gas:>15} {total_our_gas - total_real_gas:>15}")
    
    if total_real_fee > 0:
        fee_improvement = ((total_our_fee/total_real_fee)-1)*100
    else:
        fee_improvement = float('inf')
        
    if total_real_gas > 0:
        gas_difference = ((total_our_gas/total_real_gas)-1)*100
    else:
        gas_difference = float('inf')

    print(f"{'RELATIVE IMPROVEMENT':<66} {'':<15} {'':<15} {fee_improvement:>14.2f}% "
          f"{'':<15} {'':<15} {gas_difference:>14.2f}%")

    return {
        'total_real_fee': total_real_fee,
        'total_our_fee': total_our_fee,
        'fee_improvement': fee_improvement,
        'total_real_gas': total_real_gas,
        'total_our_gas': total_our_gas,
        'gas_difference': gas_difference
    }


def postorder(tx_vars, row_vars, constraints_df, table_df, block_number=None, include_only_txs=[]):
    # print("Inside Postorder")
    # print("selected txs derived from the row_vars")

    selected_tx_counter = 0
    
    if SOLVE_VERBOSITY > 3:
        print(f"Selected keys for block: {block_number}")

    for key, value in tx_vars.items():
        if value.value() >= 1:
            if SOLVE_VERBOSITY > 3:
                print(key)
            selected_tx_counter += 1

    if SOLVE_VERBOSITY > 3:
        print(f"Non-selected keys for block: {block_number}")
        for key, value in tx_vars.items():
            if value.value() <= 0 and (key in include_only_txs or len(include_only_txs) == 0):
                print(key)

    
    # Get mapping from idx to hash and row_uuid
    idx_to_hash = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'hash_to_idx'].iterrows():
        idx_to_hash[int(row['b'])] = row['a']
    
    idx_to_row_uuid = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_vars'].iterrows():
        idx_to_row_uuid[int(row['b'])] = row['a']
    
    # Get row to tx mapping and neighborhoods
    row_to_tx = {}
    row_to_neighborhood = {}
    
    # Map rows to their transactions
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_tx_idx'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        tx_hash = idx_to_hash[int(row['b'])]
        row_to_tx[row_uuid] = tx_hash

    # todo: use build_graph function for graph creation
    G = nx.DiGraph()
    # we are actually don't care about exact value, just the positive value or not
    ref_count = defaultdict(int)


    tx_to_predicted_gas = {}
    # todo: modify here
    # print("selected txs derived from the row_vars")
    for row_uuid, value in row_vars.items():
        if value.value() == 1:
            # now print gasused for the given chosen row 
            tx_row = table_df[table_df['row_uuid'] == row_uuid]
            predicted_gasUsed = tx_row.iloc[0]['gasUsed']
            
            if SOLVE_VERBOSITY > 3:
                print(f"{row_uuid} -> {row_to_tx[row_uuid]} -> {predicted_gasUsed}")
            
            tx_to_predicted_gas[row_to_tx[row_uuid]] = predicted_gasUsed
            # add the node to the graph for the case of isolated nodes
            G.add_node(row_to_tx[row_uuid])
    
    # Get neighborhoods for selected rows
    row_to_neighborhood = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'tx_idx_to_neighborhood'].iterrows():
        row_idx = int(row['a'])
        row_uuid = idx_to_row_uuid[row_idx]
        
        neighborhood_tx_idx = row['b'].split(";")
        neighborhood_tx_idx = [int(a) for a in neighborhood_tx_idx]
        neighborhood_tx_hash = [idx_to_hash[int(tx_idx)] for tx_idx in neighborhood_tx_idx]
        row_to_neighborhood[row_uuid] = neighborhood_tx_hash


        
    
    # Collect selected rows and their transactions
    selected_rows = set()
    selected_txs = set()
    
    for row_uuid, var in row_vars.items():
        if var.value() == 1:
            selected_rows.add(row_uuid)
            selected_txs.add(row_to_tx[row_uuid])
    

    # Add implication edges (nonce dependencies)
    for _, row in constraints_df[constraints_df['constraint_type'] == 'implication_pairs_idx'].iterrows():
        tx1_idx = int(row['a'])
        tx2_idx = int(row['b'])
        tx1_hash = idx_to_hash[tx1_idx]
        tx2_hash = idx_to_hash[tx2_idx]

        
        # Only add edge if both transactions are selected
        if tx1_hash in selected_txs and tx2_hash in selected_txs:
            G.add_edge(tx2_hash, tx1_hash)
        elif tx1_hash in selected_txs and tx2_hash not in selected_txs:
            # it is potentially fine if we have many imlications, only one need to be satisfied
            # a -> b_1, a -> b_2 means that before a should be either b_1 or b_2
            # todo: check that at least one of the implications is satisfied
            pass 

    # check conflicting pairs are not included
    for _, row in constraints_df[constraints_df['constraint_type'] == 'conflicting_pairs_idx'].iterrows():
        tx1_idx = int(row['a'])
        tx2_idx = int(row['b'])
        tx1_hash = idx_to_hash[tx1_idx]
        tx2_hash = idx_to_hash[tx2_idx]

        if tx1_hash in selected_txs and tx2_hash in selected_txs:
            print(f"postorder ERROR: {tx1_hash} and {tx2_hash} are conflicting")
            raise Exception(f"postorder ERROR: {tx1_hash} and {tx2_hash} are conflicting")

    # Create a directed graph for selected transactions


    for row_uuid in selected_rows:
        tx = row_to_tx[row_uuid]
        neighborhood = row_to_neighborhood[row_uuid]
        
        # Find position of transaction in neighborhood
        tx_index = neighborhood.index(tx)
        
        # Add edges for the prefix and update reference counts
        for i in range(1, tx_index + 1):
            G.add_edge(neighborhood[i], neighborhood[i-1])

        for i in range(tx_index + 1):
            ref_count[neighborhood[i]] += 1

    for row_uuid in selected_rows:
        tx = row_to_tx[row_uuid]
        neighborhood = row_to_neighborhood[row_uuid]
        tx_index = neighborhood.index(tx)
        for i in range(tx_index + 1, len(neighborhood)):
            # add edge if the source has positive reference count
            if ref_count[neighborhood[i]] > 0:
                G.add_edge(neighborhood[i], neighborhood[tx_index])
            
    is_valid = True
    order = []
    try:
        # Try to get a topological sort
        order = list(nx.topological_sort(G))
        # reverse the order 
        order = order[::-1]
        # print(f"Number of nodes: {G.number_of_nodes()}")
        # print(f"Selected transactions: {selected_tx_counter}")
        # print(f"List length: {len(order)}")
        is_valid = True
    except nx.NetworkXUnfeasible:
        # Graph has cycles
        is_valid = False
        # record the cycle
        order = [tx for tx in nx.simple_cycles(G)][0]
        
    # # Verify that all selected transactions are in the order
    # if is_valid:
    #     if set(order) != selected_txs:
    #         is_valid = False
    #         order = []
    # else: 
    #     # get a cycle
    #     cycle = nx.find_cycle(G)
    #     order = [node for node, _ in cycle]
    
    
    return is_valid, order, G, tx_to_predicted_gas  # Added G to return value for debugging


def build_graph(tx_vars, row_vars, constraints_df, table_df):

    selected_tx_counter = 0
    
    if SOLVE_VERBOSITY > 3:
        print("Selected keys:")

    for key, value in tx_vars.items():
        if value.value() == 1:
            if SOLVE_VERBOSITY > 3:
                print(key)
            selected_tx_counter += 1

    # Get mapping from idx to hash and row_uuid
    idx_to_hash = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'hash_to_idx'].iterrows():
        idx_to_hash[int(row['b'])] = row['a']
    
    idx_to_row_uuid = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_vars'].iterrows():
        idx_to_row_uuid[int(row['b'])] = row['a']
    
    # Get row to tx mapping and neighborhoods
    row_to_tx = {}
    row_to_neighborhood = {}
    
    # Map rows to their transactions
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_tx_idx'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        tx_hash = idx_to_hash[int(row['b'])]
        row_to_tx[row_uuid] = tx_hash

    G = nx.DiGraph()
    # we are actually don't care about exact value, just the positive value or not
    ref_count = defaultdict(int)


    tx_to_predicted_gas = {}
    # todo: modify here
    # print("selected txs derived from the row_vars")

    node_set = set()

    for row_uuid, value in row_vars.items():
        if value.value() == 1:
            # now print gasused for the given chosen row 
            tx_row = table_df[table_df['row_uuid'] == row_uuid]
            predicted_gasUsed = tx_row.iloc[0]['gasUsed']
            
            if SOLVE_VERBOSITY > 3:
                print(f"{row_uuid} -> {row_to_tx[row_uuid]} -> {predicted_gasUsed}")
            
            tx_to_predicted_gas[row_to_tx[row_uuid]] = predicted_gasUsed
            # add the node to the graph for the case of isolated nodes
            G.add_node(row_to_tx[row_uuid])
            node_set.add(row_to_tx[row_uuid])
    
    # Get neighborhoods for selected rows
    row_to_neighborhood = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'tx_idx_to_neighborhood'].iterrows():
        row_idx = int(row['a'])
        row_uuid = idx_to_row_uuid[row_idx]
        
        neighborhood_tx_idx = row['b'].split(";")
        neighborhood_tx_idx = [int(a) for a in neighborhood_tx_idx]
        neighborhood_tx_hash = [idx_to_hash[int(tx_idx)] for tx_idx in neighborhood_tx_idx]
        row_to_neighborhood[row_uuid] = neighborhood_tx_hash


    # Collect selected rows and their transactions
    selected_rows = set()
    selected_txs = set()
    
    for row_uuid, var in row_vars.items():
        if var.value() == 1:
            selected_rows.add(row_uuid)
            selected_txs.add(row_to_tx[row_uuid])
    

    # Add implication edges (nonce dependencies)
    for _, row in constraints_df[constraints_df['constraint_type'] == 'implication_pairs_idx'].iterrows():
        tx1_idx = int(row['a'])
        tx2_idx = int(row['b'])
        tx1_hash = idx_to_hash[tx1_idx]
        tx2_hash = idx_to_hash[tx2_idx]

        
        # Only add edge if both transactions are selected
        if tx1_hash in selected_txs and tx2_hash in selected_txs:
            if tx1_hash not in node_set:
                logger.error(f"tx1_hash: {tx1_hash} is not in the node set")
            if tx2_hash not in node_set:
                logger.error(f"tx2_hash: {tx2_hash} is not in the node set")
            G.add_edge(tx2_hash, tx1_hash)
        elif tx1_hash in selected_txs and tx2_hash not in selected_txs:
            # it is potentially fine if we have many imlications, only one need to be satisfied
            # a -> b_1, a -> b_2 means that before a should be either b_1 or b_2
            # todo: check that at least one of the implications is satisfied
            pass 

    # check conflicting pairs are not included
    for _, row in constraints_df[constraints_df['constraint_type'] == 'conflicting_pairs_idx'].iterrows():
        tx1_idx = int(row['a'])
        tx2_idx = int(row['b'])
        tx1_hash = idx_to_hash[tx1_idx]
        tx2_hash = idx_to_hash[tx2_idx]

        if tx1_hash in selected_txs and tx2_hash in selected_txs:
            print(f"postorder ERROR: {tx1_hash} and {tx2_hash} are conflicting")
            raise Exception(f"postorder ERROR: {tx1_hash} and {tx2_hash} are conflicting")

    # Create a directed graph for selected transactions


    for row_uuid in selected_rows:
        tx = row_to_tx[row_uuid]
        neighborhood = row_to_neighborhood[row_uuid]
        
        # Find position of transaction in neighborhood
        tx_index = neighborhood.index(tx)
        
        # Add edges for the prefix and update reference counts
        for i in range(1, tx_index + 1):
            if neighborhood[i] not in node_set:
                logger.error(f"neighborhood[i]: {neighborhood[i]} is not in the node set")
            if neighborhood[i-1] not in node_set:
                logger.error(f"neighborhood[i-1]: {neighborhood[i-1]} is not in the node set")
            G.add_edge(neighborhood[i], neighborhood[i-1])

        for i in range(tx_index + 1):
            ref_count[neighborhood[i]] += 1

    for row_uuid in selected_rows:
        tx = row_to_tx[row_uuid]
        neighborhood = row_to_neighborhood[row_uuid]
        tx_index = neighborhood.index(tx)
        for i in range(tx_index + 1, len(neighborhood)):
            # add edge if the source has positive reference count
            if ref_count[neighborhood[i]] > 0:
                G.add_edge(neighborhood[i], neighborhood[tx_index])
    
    return G



def create_solution_df(block_number, order, tx_vars, row_vars, constraints_df, tx_to_predicted_gas):
    """
    Create solution DataFrame with columns: block_id, tx_hash, predictedGas, predictedFee
    Args:
        block_number: Block number
        order: List of transactions in topological order
        tx_vars, row_vars: Variables from the ILP solution
        constraints_df: DataFrame with constraints
    Returns:
        DataFrame with columns: block_id, tx_hash, predictedGas, predictedFee
    """
    # Get mapping from idx to hash and row_uuid
    idx_to_hash = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'hash_to_idx'].iterrows():
        idx_to_hash[int(row['b'])] = row['a']
    
    idx_to_row_uuid = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_vars'].iterrows():
        idx_to_row_uuid[int(row['b'])] = row['a']
    
    # Get row to tx mapping
    row_to_tx = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_tx_idx'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        tx_hash = idx_to_hash[int(row['b'])]
        row_to_tx[row_uuid] = tx_hash
    
    # Get selected rows and their gas predictions
    tx_to_predicted_gas = {}
    tx_to_selected_row = {}
    tx_to_fee = {}
    
    # First get gas predictions for all transactions
    # for _, row in constraints_df[constraints_df['constraint_type'] == 'tx_idx_to_predicted_gas'].iterrows():
    #     tx_hash = idx_to_hash[int(row['a'])]
    #     predicted_gas = int(row['b'])
    #     tx_to_predicted_gas[tx_hash] = predicted_gas
    
    # now based on the selected rows, can generate the gas predictions
    row_to_gas = {}
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_gas'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        gas = float(row['b'])
        row_to_gas[row_uuid] = gas

    for row_uuid, var in row_vars.items():
        if var.value() == 1:
            tx_hash = row_to_tx[row_uuid]
            tx_to_predicted_gas[tx_hash] = row_to_gas[row_uuid]
    
    for tx_hash in tx_vars:
        if tx_hash not in tx_to_predicted_gas:
            tx_to_predicted_gas[tx_hash] = 0
    

    # Get rewards (fees) for selected rows and 
    for _, row in constraints_df[constraints_df['constraint_type'] == 'row_uuid_idx_to_reward'].iterrows():
        row_uuid = idx_to_row_uuid[int(row['a'])]
        if row_vars[row_uuid].value() == 1:  # Only consider selected rows
            tx_hash = row_to_tx[row_uuid]
            fee = float(row['b'])
            tx_to_fee[tx_hash] = fee
            tx_to_selected_row[tx_hash] = row_uuid
    
    # Create solution rows following the order
    solution_rows = []

    # todo: fix this logic
    for tx_hash in order:
        if tx_hash in tx_to_fee:  # Only include selected transactions

            proposed_gas = tx_to_predicted_gas.get(tx_hash, 0)

            solution_rows.append({
                'block_number': block_number,
                'order': tx_hash,
                'predictedGas': proposed_gas,
                'predictedFee': tx_to_fee[tx_hash]
            })
        else: 
            solution_rows.append({
                'block_number': block_number,
                'order': tx_hash,
                'predictedGas': 0,
                'predictedFee': 0
            })
    
    return pd.DataFrame(solution_rows)


def main(
        block_number,
        path_to_pool_file,
        path_to_table_file, 
        path_to_aggregated_stats,
        tx_to_priority_fee_per_gas,
        where_to_save_instance,
        where_to_save_solution_file,
        exclude_txs = [],
        include_only_txs = [] # in case we want to solve only for a subset of transactions
):
    # aggregated_stats_csv = pd.read_csv(path_to_aggregated_stats)

    # hash_to_order_to_fee = {}
    # for i in range(len(aggregated_stats_csv)):
    #     row = aggregated_stats_csv.iloc[i]
    #     if hash_to_order_to_fee[row['hash']] is None:
    #         hash_to_order_to_fee[row['hash']] = {}
    #     hash_to_order_to_fee[row['hash']][row['order']] = row['fee'] // 10**10
    
    
    # 1: read the pool file
    df_tx = pd.read_csv(path_to_pool_file, compression='gzip' if path_to_pool_file.endswith('gz') else None)

    tx_to_gasused = {}
    for i in range(len(df_tx)):
        row = df_tx.iloc[i]
        tx_to_gasused[row['hash']] = row['gasused']
    
    # read table file
    df_table = pd.read_csv(path_to_table_file, compression='gzip' if path_to_table_file.endswith('gz') else None)
    # columns: block_id,tx,neighborhood,gasUsed,trainScore,testScore,isPresentInTrainData,order,row_uuid

    # 2: clean the pool file
    df_tx = clean_df(df_tx)

    # ['detecttime', 'hash', 'status', 'region', 'reorg', 'replace',
    #    'curblocknumber', 'failurereason', 'blockspending', 'timepending',
    #    'nonce', 'gas', 'gasPrice', 'value', 'to', 'from', 'input', 'network',
    #    'type', 'maxPriorityFeePerGas', 'maxFeePerGas', 'basefeepergas',
    #    'dropreason', 'rejectionreason', 'stuck', 'gasused', 'detect_date',
    #    'blobversionedhashes', 'maxfeeperblobgas', 'block_baseFeePerGas',
    #    'is_smart_contract', 'is_verified', 'contract_name', 'function_name',
    #    'function_params', 'estimate_gas', 'from_balance', 'from_nonce',
    #    'is_valid', 'all_outgoing_nonces', 'continous_nonces', 'first_nonce',
    #    'last_nonce']

    # df_tx = df_tx[['hash', 'nonce', 'from', 'to', 'value', 'gas', 'gasPrice', 'is_valid', 'from_nonce', 'all_outgoing_nonces', 'continous_nonces', 'first_nonce', 'last_nonce']]

    if False:
        print("="*80)
        print(df_tx.columns)
        for i in range(len(df_tx)):
            row = df_tx.iloc[i]
            print(list(row))

    from_address_to_previous_nonce = {}
    for i in range(len(df_tx)):
        row = df_tx.iloc[i]
        if row['from'] not in from_address_to_previous_nonce:
            from_address_to_previous_nonce[row['from']] = row['from_nonce']
        else: 
            # assert data consistency
            assert from_address_to_previous_nonce[row['from']] == row['from_nonce']


    from_address_to_tx_nonce_pairs = {}
    for i in range(len(df_tx)):
        row = df_tx.iloc[i]
        if row['from'] not in from_address_to_tx_nonce_pairs:
            from_address_to_tx_nonce_pairs[row['from']] = []
        from_address_to_tx_nonce_pairs[row['from']].append((row['hash'], row['nonce']))
    # sort by nonce within each address
    for k in from_address_to_tx_nonce_pairs:
        from_address_to_tx_nonce_pairs[k] = sorted(from_address_to_tx_nonce_pairs[k], key=lambda x: x[1])
        # assert that the first nonce is from_nonce + 1
        if not (from_address_to_tx_nonce_pairs[k][0][1] == from_address_to_previous_nonce[k] + 1):
            print("ERROR: ", k, from_address_to_tx_nonce_pairs[k][0][1], from_address_to_previous_nonce[k])
            assert False

    implication_pairs = []
    conflict_pairs = []
    # for each address, for each pair, add the implications of the form nonce -> nonce - 1


    for addr_cnt, addr in enumerate(from_address_to_tx_nonce_pairs):        
        list_of_tx_nonce_pairs = from_address_to_tx_nonce_pairs[addr]
        n = len(list_of_tx_nonce_pairs)

        # print(f"Processing address {addr_cnt + 1}/{len(from_address_to_tx_nonce_pairs)}")
        # print(f"Complexity: {n * (n - 1) / 2}")
        complexity_counter = 0

        for i in range(n):
            for j in range(i + 1, n):
                complexity_counter += 1
                if complexity_counter % 100000 == 0:
                    print(f"Progress: {complexity_counter}/{n * (n - 1) / 2}")

                nonce_a = list_of_tx_nonce_pairs[i][1]
                tx_a = list_of_tx_nonce_pairs[i][0]

                nonce_b = list_of_tx_nonce_pairs[j][1]
                tx_b = list_of_tx_nonce_pairs[j][0]

                if nonce_a == nonce_b:
                    conflict_pairs.append((tx_a, tx_b))
                elif nonce_a + 1 == nonce_b:
                    implication_pairs.append((tx_a, tx_b))
                elif nonce_b + 1 == nonce_a:
                    implication_pairs.append((tx_b, tx_a))
                else:
                    pass 

    # clean 
    implication_pairs = list(set(implication_pairs))
    conflict_pairs = list(set(conflict_pairs))

    if False:
        print("="*80)
        print("Implication pairs")
        for a, b in implication_pairs:
            print(a, b)
        print("="*80)

        print("Conflict pairs")
        for a, b in conflict_pairs:
            print(a, b)
        print("="*80)


    # read the table 

    table_df = pd.read_csv(path_to_table_file, compression='gzip' if path_to_table_file.endswith('gz') else None)  
    # drop duplicates based on (tx, neighborhood, gasUsed)
    len_before = len(table_df)
    table_df = table_df.drop_duplicates(subset=['tx', 'neighborhood', 'gasUsed'], keep='first')
    len_after = len(table_df)

    def limit_rows_for_tx(table_df, tx, THRESHOLD):
        # Handle both cases: string "none" and None
        tx_rows = table_df[
            (table_df['tx'] == tx) & 
            ((table_df['order'] == 'none') | (table_df['order'].isna()))
        ]
        
        if len(tx_rows) > THRESHOLD:
            # Get indices of rows to keep
            indices_to_keep = tx_rows.sample(n=THRESHOLD, random_state=42).index
            # Drop extra rows
            table_df = table_df.drop(tx_rows.index.difference(indices_to_keep))
        
        return table_df

    THRESHOLD = 200
    # for tx with row['order'] == none which has more than THRESHOLD rows, keep random THRESHOLD rows
    for tx in table_df['tx'].unique():
        table_df = limit_rows_for_tx(table_df, tx, THRESHOLD)


    hash_in_tables = set(table_df['tx'].values)

    missing_in_table = set(df_tx['hash'].values) - hash_in_tables


    if len(missing_in_table) > 0:
        logger.warning(f"Missing in table: {len(missing_in_table)}")
        for h in missing_in_table:
            logger.warning(h)

    # assert len(missing_in_table) == 0
    
    main_vars = set()

    # create a tx_TXID variable for each tx

    for i in range(len(df_tx)):
        row = df_tx.iloc[i]
        main_vars.add(f"tx_{row['hash']}")

    # for each row, create a variable row_ROW_UUID
    for i in range(len(table_df)):
        row = table_df.iloc[i]
        main_vars.add(f"row_{row['row_uuid']}")


    # print("="*80)
    # print("formulating constraints")
    prob, tx_vars, row_vars, data = create_ilp_model(block_number, df_tx, table_df, implication_pairs, conflict_pairs, tx_to_priority_fee_per_gas)
    # save constraints to csv at where_to_save_instance/constraints_{block_number}.csv
    constraints_df = constraints_to_csv_2(block_number, data)
    print(f"Saving constraints to {where_to_save_instance}/constraints_{block_number}.csv.gz")
    constraints_df.to_csv(f"{where_to_save_instance}/constraints_{block_number}.csv.gz", index=False, compression='gzip')


    # now build and solve the ILP model
    time_coinor_end = 0
    time_coinor_start = 0
    time_or_tools_end = 0
    time_or_tools_start = 0

    if False:
        time_coinor_start = time()
        prob, tx_vars, row_vars, idx_to_hash, idx_to_row_uuid = build_and_solve_ilp(constraints_df)
        # print_solution(prob, tx_vars, row_vars, constraints_df)
        time_coinor_end = time()
        compare_rewards_2(prob, tx_vars, row_vars, constraints_df, df_tx, tx_to_priority_fee_per_gas, block_number)
        print("Coinor done for block", block_number)

    if True:
        time_or_tools_start = time()
        coinOrSolver = OrToolsSolver()
        prob, tx_vars, row_vars, idx_to_hash, idx_to_row_uuid = build_and_solve_ilp_4(
            constraints_df, 
            coinOrSolver, 
            table_df, 
            block_number=block_number,
            include_only_txs=include_only_txs,
        )
        time_or_tools_end = time()

        # time_gurobi_start = time()
        # gurobiSolver = GurobiSolver()
        # prob, tx_vars, row_vars, idx_to_hash, idx_to_row_uuid = build_and_solve_ilp_3(constraints_df, gurobiSolver)
        # print(f"Gurobi value: {prob.objective}")
        # time_gurobi_end = time()

        logger.info(f"OrTools-time-to-solve: {time_or_tools_end - time_or_tools_start}")
        # print(f"Time Gurobi: {time_gurobi_end - time_gurobi_start}")


        # prob, tx_vars, row_vars, idx_to_hash, idx_to_row_uuid = build_and_solve_ilp_2(constraints_df)


        is_valid, order, G, tx_to_predicted_gas = postorder(tx_vars, row_vars, constraints_df, table_df, block_number, include_only_txs=include_only_txs)
        if is_valid:
            solution_df = create_solution_df(block_number, order, tx_vars, row_vars, constraints_df, tx_to_predicted_gas)
            
            solution_df.to_csv(where_to_save_solution_file, index=False, compression='gzip' if where_to_save_solution_file.endswith('gz') else None)

            # print("Solution DataFrame created with shape:", solution_df.shape)
        else:
            # print the cycle
            logger.error("Cycle detected block: {block_number}")
            logger.error(str(order))
            # TODO:
            # at this point, we should add the constraint to break the cycle and
            # resolve the ILP again. 
            # raise Exception("Error: Graph has cycles")
            logger.error(f"block-id: {block_number} Graph has cycles")

            has_cycle = True
            iter_cnt =  0
            while has_cycle:
                iter_cnt += 1
                logger.error(f"Resolving the cycle, iteration {iter_cnt}")
                cycle = nx.find_cycle(G)
                edge = cycle[0]
                a, b = edge
                # remove the edge 
                G.remove_edge(a, b)
                has_cycle = not nx.is_directed_acyclic_graph(G)
            order = list(nx.topological_sort(G))
            order = order[::-1]
            is_valid = True
            solution_df = create_solution_df(block_number, order, tx_vars, row_vars, constraints_df, tx_to_predicted_gas)            
            logger.error(f"saving flawed solution to {where_to_save_solution_file}")
            
            solution_df.to_csv(where_to_save_solution_file, index=False, compression='gzip' if where_to_save_solution_file.endswith('gz') else None)



        # print(f"Length of order: {len(order)}")
        # print(f"Order: {order}")
        if SOLVE_VERBOSITY > 1:
            print_solution_2(prob, tx_vars, row_vars, constraints_df, block_number=block_number)
        time_or_tools_end = time()
        # compare_rewards_2(prob, tx_vars, row_vars, constraints_df, df_tx, tx_to_priority_fee_per_gas, block_number)
        logger.info(f"OR-Tools done for block: {block_number} with objective: {prob.objective}")


    # print(f"Time Coinor: {time_coinor_end - time_coinor_start}")
    # print(f"Time OR-Tools: {time_or_tools_end - time_or_tools_start}")
    # print(f"Time difference: {time_coinor_end - time_coinor_start - time_or_tools_end + time_or_tools_start}")

    # compare_gas_usage(prob, tx_vars, row_vars, constraints_df, df_tx)




    

