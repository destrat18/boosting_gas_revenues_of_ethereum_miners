import json 
import pandas as pd
import re 
import os

from time import sleep


def inject_hash_to_execution_log(vm_log_data, order_df, pool_df):
    """
    hardhat is unable to see the tx hash which we have in the order csv file 
    because the hash changes when impersonating the user
    so we need to inject the data post-mortem

    @param vm_log_data: json file with the vm log data
    @param order_df: pd dataframe with the order data
    @param pool_df: pd dataframe with the pool data
    """

    # discard tx in order_df that are not in the pool_df
    order_df_after_discarded = order_df[order_df['order'].isin(pool_df['hash'])]
    # log warnings for discarded tx
    for i, row in order_df.iterrows():
        if row['order'] not in pool_df['hash'].to_list():
            print(f"current python file: {__file__}")
            print(f"Warning: tx {row['order']} is not in the pool_df")
    order_df = order_df_after_discarded

    # Build dictionary mapping hash to (from, to)
    txHash_to_from_to = {}
    for i, row in pool_df.iterrows():
        txHash_to_from_to[row['hash']] = (row['from'], row['to'])
    
    # we must take into account that some tx might not get executed 
    # due to internal errors, so we need to allign two lists
    # in the best possible way if one of the lists might have
    # some values missing. We doing it using two pointers
    pointer_vm_log_data = 0
    pointer_order_df = 0

    while pointer_vm_log_data < len(vm_log_data) and pointer_order_df < len(order_df):
        # Correct DataFrame indexing using .iloc
        current_hash = order_df.iloc[pointer_order_df]["order"]

        current_from = txHash_to_from_to[current_hash][0]
        current_to = txHash_to_from_to[current_hash][1]
        
        if (vm_log_data[pointer_vm_log_data]["transaction"]["logs"][0]["data"]["caller"] == current_from and 
            vm_log_data[pointer_vm_log_data]["transaction"]["logs"][0]["data"]["to"] == current_to):
            
            vm_log_data[pointer_vm_log_data]["hash"] = current_hash
            pointer_vm_log_data += 1
            pointer_order_df += 1
        else:
            pointer_order_df += 1

    if pointer_vm_log_data != len(vm_log_data):
        # TODO
        # print("TODO: handle the case when the vm_log_data was not fully processed")
        return
        # raise Exception("The vm_log_data was not fully processed")
        #print the data that was not processed
        
    

    


def inject_csv_field_to_execution_log(vm_log_data_with_hash, df, field_name_to_inject, how_tx_hash_is_called_in_df):
    tx_hash_to_field = {}
    for i, row in df.iterrows():
        tx_hash_to_field[row[how_tx_hash_is_called_in_df]] = row[field_name_to_inject]


    # print(tx_hash_to_field)
    # sleep(100)
    for tx in vm_log_data_with_hash:
        tx_hash = tx["hash"]
        if tx_hash in tx_hash_to_field:
            tx[field_name_to_inject] = tx_hash_to_field[tx_hash]
        else:
            print("the case")
            tx[field_name_to_inject] = None



def inject_hash(vm_log_path, order_csv_path, pool_csv_path):

    # read the files, use inject_hash_to_execution_log to inject the hash into the vm_log_data and rewrite the file 
    with open(vm_log_path, "r") as f:
        vm_log_data = json.load(f)
    
    order_df = pd.read_csv(order_csv_path)
    pool_df = pd.read_csv(pool_csv_path)

    inject_hash_to_execution_log(vm_log_data, order_df, pool_df)

    with open(vm_log_path, "w") as f:
        json.dump(vm_log_data, f, indent=4)


def preprocess_vm_logs(vm_log_path, report_csv_path, order_csv_path, pool_csv_path):
    # first read the vm_log 
    with open(vm_log_path, "r") as f:
        vm_log_data = json.load(f)

    # read the report csv
    report_df = pd.read_csv(report_csv_path)

    # read the order csv
    order_df = pd.read_csv(order_csv_path)

    # read the pool csv
    pool_df = pd.read_csv(pool_csv_path)

    # inject the hash into the vm_log_data
    inject_hash_to_execution_log(vm_log_data, order_df, pool_df)

    # inject block_number, effectiveGasPrice, gasUsed, from, to, from_after_balance from the report_df
    
    print(report_df.columns)


    # inject is_smart_contract from the pool dataframe 
    inject_csv_field_to_execution_log(vm_log_data, pool_df, "is_smart_contract", "hash")

    inject_csv_field_to_execution_log(vm_log_data, report_df, "gasUsed", "realHash")
    inject_csv_field_to_execution_log(vm_log_data, report_df, "effectiveGasPrice", "realHash")
    inject_csv_field_to_execution_log(vm_log_data, report_df, "from", "realHash")
    inject_csv_field_to_execution_log(vm_log_data, report_df, "block_number", "realHash")

    # write the vm_log_data back to the file
    with open(vm_log_path, "w") as f:
        json.dump(vm_log_data, f, indent=4)

    





def prepocess_all_vm_logs(pool_csv_path, logs_dir):
    # Extract pool number from pool_csv_path
    pool_number = re.search(r'tx_pool_(\d+)\.csv', pool_csv_path).group(1)
    
    # Get all files in logs directory
    logs_files = os.listdir(logs_dir)
    
    # Find corresponding files for this pool
    for log_file in logs_files:
        if log_file.endswith('.log') and f'tx_pool_{pool_number}' in log_file:
            base_name = log_file[:-4]  # Remove .log extension
            
            # Construct all necessary paths
            log_path = os.path.join(logs_dir, log_file)
            order_csv_path = os.path.join(logs_dir, f"{base_name}.csv")
            report_csv_path = os.path.join(logs_dir, f"{base_name}_exec.csv")
            
            # Check if all required files exist
            if not os.path.exists(order_csv_path):
                print(f"Order CSV not found for {log_file}")
                continue
                
            if not os.path.exists(report_csv_path):
                print(f"Report CSV not found for {log_file}")
                continue
            
            try:
                preprocess_vm_logs(log_path, report_csv_path, order_csv_path, pool_csv_path)
                print(f"Successfully processed {log_file}")
            except Exception as e:
                print(f"Error processing {log_file}: {str(e)}")



if __name__ == "__main__":
    path_to_pool = None
    path_to_order = None
    path_to_log = None
    path_to_report = None

    # inject_hash(path_to_log, path_to_order, path_to_pool)
    prepocess_all_vm_logs(path_to_pool, None)