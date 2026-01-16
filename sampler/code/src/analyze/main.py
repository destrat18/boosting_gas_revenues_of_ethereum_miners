# gather stats about gas price differences
# gather 

import os
import json 
import argparse
import re
import warnings
import hashlib

import numpy as np 
import pandas as pd

from decimal import Decimal

from src.analyze.aggregate_vm_logs import aggregate_vm_logs
from src.analyze.aggregate_stats import aggregate_stats



import logging
logger = logging.getLogger(__name__)



def is_vm_log_file(path):
    just_file_name = os.path.basename(path)
    return \
        just_file_name.startswith("vm_log") and \
        just_file_name.endswith(".json") and \
        just_file_name.count("_") == 3 and \
        os.path.isfile(path)


def get_vm_log_files(path_to_folder):
    return [os.path.join(path_to_folder, f) 
            for f in os.listdir(path_to_folder) 
            if is_vm_log_file(os.path.join(path_to_folder, f))]


def is_stats_file(path):
    just_file_name = os.path.basename(path)
    return \
        just_file_name.startswith("stats") and \
        (just_file_name.endswith(".csv") or just_file_name.endswith(".csv.gz")) and \
        os.path.isfile(path)


def get_stats_files(path_to_folder):
    return [os.path.join(path_to_folder, f) 
            for f in os.listdir(path_to_folder) 
            if is_stats_file(os.path.join(path_to_folder, f))]

def add_tip_values(stats_aggregated, path_to_pool_file):
    df_tx = pd.read_csv(path_to_pool_file, compression='gzip', dtype='str').set_index('hash')

    df_tx['tip'] = df_tx.apply(
        lambda row: min(Decimal(row['maxFeePerGas']) - Decimal(row['block_baseFeePerGas']), Decimal(row['maxPriorityFeePerGas'])) 
        if row['type'] in [2.0, '0x2', 2, '2'] 
        else 0,
        axis=1
    )
    df_tx = df_tx[['tip']]

    stats_aggregated = stats_aggregated.merge(df_tx, left_on='hash', right_on='hash')

    return stats_aggregated

def main(
        path_to_executions, 
        block_id,
        path_to_where_to_save,
        path_to_pool_file):
    
    is_folder_given = os.path.isdir(path_to_executions)

    vm_logs = []
    stats_files = []

    if is_folder_given:
        vm_logs = get_vm_log_files(path_to_executions)
        stats_files = get_stats_files(path_to_executions)
    else:
        if is_vm_log_file(path_to_executions):
            vm_logs = [path_to_executions]
        if is_stats_file(path_to_executions):
            stats_files = [path_to_executions]



    logs_aggregated = aggregate_vm_logs(vm_logs)
    logs_aggregated_name = f"aggregated_vm_logs_{block_id}.csv.gz"
    logs_aggregated_path = os.path.join(path_to_where_to_save, logs_aggregated_name)
    logs_aggregated.to_csv(logs_aggregated_path, index=False, compression='gzip' if logs_aggregated_name.endswith(".gz") else None)

    logs_hash_order_trace_hash_subtable = logs_aggregated[["hash", "order", "trace_hash"]].drop_duplicates()

    stats_aggregated = aggregate_stats(stats_files)

    if len(stats_aggregated) > 0:

        # insert a new colum: spread 
        def spread(series):
            return str(max([int(x) for x in series]) - min([int(x) for x in series]))
        stats_aggregated['spread'] = stats_aggregated \
            .groupby('hash')['fee'] \
            .transform(lambda x: spread(x))
        
        def max_gas_used(series):
            return str(max([int(x) for x in series]))
        stats_aggregated['max_gas_used'] = stats_aggregated \
            .groupby('hash')['gasUsed'] \
            .transform(lambda x: max_gas_used(x))
        
        def min_gas_used(series):
            return str(min([int(x) for x in series]))
        stats_aggregated['min_gas_used'] = stats_aggregated \
            .groupby('hash')['gasUsed'] \
            .transform(lambda x: min_gas_used(x))

    
    # join on ("hash", "order") to add trace_hash to the stats

    stats_aggregated = pd.merge(
        stats_aggregated,
        logs_hash_order_trace_hash_subtable,
        on=["hash", "order"],
        how="left"
    )
    

    stats_aggregated = stats_aggregated.sort_values(
        by=["hash","fee"]
    )

    if 'tip' not in stats_aggregated.columns:
        stats_aggregated = add_tip_values(stats_aggregated, path_to_pool_file)

    stats_aggregated_name = f"aggregated_stats_{block_id}.csv.gz"
    stats_aggregated_path = os.path.join(path_to_where_to_save, stats_aggregated_name)
    stats_aggregated.to_csv(stats_aggregated_path, index=False, compression='gzip' if stats_aggregated_name.endswith(".gz") else None)

