import os
import pandas as pd 
import json
import re

from src.analyze.parse_vm_logs import get_read_write_pay_lists

import logging 
logger = logging.getLogger(__name__)

import hashlib

def hash_tuple_list(tuple_list):
    if len(tuple_list) == 0:
        tuple_list = [("")]

    hasher = hashlib.sha256()

    # 1. Convert each tuple to tuple of strings
    string_tuples = []
    for t in tuple_list:
        string_tuple = tuple(str(item) for item in t)
        string_tuples.append(string_tuple)
    
    # 2. Sort tuples
    string_tuples.sort()
    
    # 3. Create hash incrementally
    for t in string_tuples:
        # Update hash with joined tuple elements
        hasher.update("_".join(t).encode())
    
    return hasher.hexdigest()





def aggregate_vm_logs(vm_logs_list) -> pd.DataFrame:
    """
    aggregate the vm logs from different runs, returns a single dataframe

    @param path_to_logs_folder_or_file: path to the folder with vm_log_blockid_orderid.json files 

    @return: a dataframe with the following columns: block_number, order, hash, op, a, b, value
    where op is one of R, W, P (read, write, pay)
    if op is R or W, then a and b are contract and storage, value is the stored or read value
    if op is P, then a and b are addresses, value is the value transferred
    """



    
    rows = []
    for log in vm_logs_list:
        print(f"Processing {log}")
        with open(log, "r") as f:
            json_data = json.load(f)
        print(len(json_data))

        base_name = os.path.basename(log)
        base_name_no_ext = os.path.splitext(base_name)[0]

        block_id = None
        unique_name = None
        # check if of the form vm_log_{block_id}_{unique_name}
        if re.match(r"vm_log_\d+_\w+", base_name_no_ext):
            block_id = base_name_no_ext.split("_")[2]
            unique_name = base_name_no_ext.split("_")[3]
        elif re.match(r"vm_log_\w+", base_name_no_ext): # the old form without block_id
            unique_name = base_name_no_ext.split("_")[2]
            logger.warning(f"Block id not found in the name of the file {log}")            

        for tx in json_data:
            tx_hash = tx['hash']
            logs = tx['transaction']['logs']
            r, w, p = get_read_write_pay_lists(logs)

            r_hash = hash_tuple_list(r)
            w_hash = hash_tuple_list(w)
            p_hash = hash_tuple_list(p)
            rwp_hash = hashlib.sha256(("" + r_hash + w_hash + p_hash).encode()).hexdigest()
            rwp_hash = str(rwp_hash)[:10]
            
            for a, b, value, idx in r:
                rows.append([block_id, unique_name, tx_hash, "R", a, b, value, idx, rwp_hash])
            
            for a, b, value, idx in w:
                rows.append([block_id, unique_name, tx_hash, "W", a, b, value, idx, rwp_hash])
            
            for a, b, value, idx in p:
                rows.append([block_id, unique_name, tx_hash, "P", a, b, value, idx, rwp_hash])

    return pd.DataFrame(rows, columns=["block_number", "order", "hash", "op", "a", "b", "value", "idx", "trace_hash"])
