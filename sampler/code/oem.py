#! /usr/bin/env python

import os
import sys
import time
import argparse
import json
import subprocess
import pandas as pd
from copy import copy
from pprint import pprint
from web3 import Web3

from src.logger_config import setup_logger
import logging

logger = setup_logger()
# logger.setLevel(logging.DEBUG)
logging.getLogger('networkx').setLevel(logging.CRITICAL)
logging.getLogger('networkx.backend').setLevel(logging.CRITICAL)



# high-level commands 
from src.test.sayhi import say_hi
from src.ordgen.main import main as ordgen_main
from src.preprocess.main import main as preprocess_main
from src.report.report import main as report_main
from src.exec.main import main as exec_main
from src.analyze.main import main as aggregate_main
from src.analyze.post_aggregate import main as post_aggregate_main
from src.download.main import main as download_main
from src.detect_dependencies.main import main as detect_dependencies_main
from src.detect_dependencies.visualize_dependencies import main as visualize_dependencies_main
from src.exec.priority_main import main as priority_exec_main
from src.exec.main_w_anvil import main as exec_w_anvil_main
from src import eth
from src.exec import eth_async


from src.create_tables.main import main as create_tables_main
# # TODO: remove this
# def create_tables_main(*args, **kwargs):
#     pass

from src.solve.main import main as solve_main

# automatically running hardhat servers
from src.hardhat_node import HardhatEnvironment


OEM_VERBOSITY = 0

############################################
# Constants
############################################

OEM = r""" $$$$$$\  $$$$$$$$\ $$\      $$\
$$  __$$\ $$  _____|$$$\    $$$ |
$$ /  $$ |$$ |      $$$$\  $$$$ |
$$ |  $$ |$$$$$\    $$\$$\$$ $$ |
$$ |  $$ |$$  __|   $$ \$$$  $$ |
$$ |  $$ |$$ |      $$ |\$  /$$ |
 $$$$$$  |$$$$$$$$\ $$ | \_/ $$ |
 \______/ \________|\__|     \__|
"""


DEFAULT_CONFIG_JSON = json.loads('''{
    "preprocess": {
        "pandarallel_workers": 6
    },
    "ordgen": {
        "num_permutations": 100,
        "max_permutations": 1000
    },
    "exec": {
        "engine": "hardhat",
        "max_workers": 4,
        "max_retry": 3
    },
    "instgen": {
        "heuristics": [
            {
                "ignore_small_gas_changes": {
                    "n_wei": 1000
                }
            }
        ]
    }}''')

DEFAULT_CONFIG = json.dumps(DEFAULT_CONFIG_JSON, indent=4)

HELP_STRING = f"""
Welcome to 

{OEM}

oem is a research tool. Its main objective is to find the 
optimal transaction orderings within one block optimizing
the total fees payed to by the users.  

Usage: oem.py cmd parameters
"""


HELP_STRING = f"""
Welcome to
{OEM}

Currently supported commands are:
- ls: list all pool files in the given path
    Example: ./oem.py ls 1h -p data_local
- preprocess: preprocess the pool files in the given path
    Example: ./oem.py preprocess 1h -p data_local
- ordgen: generate orders for the pool files in the given path
    Example: ./oem.py ordgen 1h -p data_local
- exec: execute the orders, get vm_logs and stats 
    Example: ./oem.py exec 1h -p data_locals -hhp 1234-1234
- aggregate: aggregate the vm logs and stats
    Example: ./oem.py aggregate 1h -p data_local
"""



DEFAULT_HARDHAT_CONFIG = r"""
/** @type import('hardhat/config').HardhatUserConfig */

require("hardhat-tracer");

module.exports = {
  solidity: "0.8.25",
  networks:{
    hardhat:{
      throwOnTransactionFailures: false,
      throwOnCallFailures: false,
      chainId: 1,
      mining: {
        mempool: {
          order: "fifo"
        }
      },
      accounts: {
        count: 2
      }
    }
  }
};
"""


############################################
# File and Directory Management
############################################


def set_data_home(args):
    # find the "-p" key and set the data home
    for i, arg in enumerate(args):
        if arg == '-p':
            # check if i + 1 is a valid index
            if i + 1 >= len(args):
                raise ValueError("No path provided after -p")
            try:
                logger.debug(f"Setting data home to {os.path.abspath(args[i+1])}")
                os.environ['OEM_DATA_ROOT'] = os.path.abspath(args[i+1])
            except:
                print(f"Error setting data home to {args[i+1]}")
                sys.exit(1)


def get_data_home():
    data_home = os.environ.get('OEM_DATA_ROOT')
    # log the data home
    logger.debug(f"Data Home: {data_home}")

    if data_home is None:
        data_home = os.path.join(os.getcwd(), 'data')
    return data_home


def ensure_hardhat_config():
    data_home = get_data_home()
    hardhat_config_path = os.path.join(data_home, 'hardhat.config.js')
    if not os.path.exists(hardhat_config_path):
        with open(hardhat_config_path, 'w') as f:
            f.write(DEFAULT_HARDHAT_CONFIG)
    return hardhat_config_path


def ensure_home_data_structure():
    data_home = get_data_home()
    ensure_dir_exists(data_home)
    ensure_hardhat_config()
    ensure_dir_exists(os.path.join(data_home, 'pools'))
    ensure_dir_exists(os.path.join(data_home, 'codes'))
    ensure_dir_exists(os.path.join(data_home, 'orders'))
    ensure_dir_exists(os.path.join(data_home, 'executions'))
    ensure_dir_exists(os.path.join(data_home, 'instances'))
    ensure_dir_exists(os.path.join(data_home, 'solutions'))
    ensure_dir_exists(os.path.join(data_home, 'reports'))
    ensure_dir_exists(os.path.join(data_home, 'aggregate'))
    ensure_dir_exists(os.path.join(data_home, 'dependency_graphs'))
    ensure_dir_exists(os.path.join(data_home, 'archives'))
    ensure_dir_exists(os.path.join(data_home, 'images'))
    ensure_dir_exists(os.path.join(data_home, 'logs'))
    ensure_dir_exists(os.path.join(data_home, 'tables'))
    ensure_dir_exists(os.path.join(data_home, 'priority_executions'))
    



def ensure_dir_exists(path):
    try:
        os.makedirs(path, exist_ok=True)
        return True
    except (OSError, PermissionError) as e:
        print(f"Error creating directory {path}: {str(e)}")
        return False


def is_pool_raw_file(filename):
    return filename.startswith('tx_pool_') and filename.endswith("csv.raw.gz")

def is_pool_processed_file(filename):
    return filename.startswith('tx_pool_') and filename.endswith(".csv.gz")


def get_pool_files(args, mode):
    """
    returns either raw or processed pool files
    if mode is 'raw' then it returns the raw files
    if mode is 'processed' then it returns the processed files
    """

    if mode == 'raw':
        is_pool_file = is_pool_raw_file
    elif mode == 'processed':
        is_pool_file = is_pool_processed_file
    else:
        raise ValueError(f"Unrecognized mode {mode}, should be 'raw' or 'processed'")
    
    if len(args) == 0:
        raise ValueError("No path to pool file provided")
    
    recursive = False
    if args[0] in ['-r', '--recursive']:
        recursive = True
        path = args[1]
    else:
        recursive = False
        path = args[0]
        
    data_home = get_data_home()
    search_path = os.path.join(data_home, 'pools', path)

    if not os.path.exists(search_path):
        raise ValueError(f"Path {search_path} does not exist")
    
    pool_files = []
    if recursive:
        for root, _, files in os.walk(search_path):
            matching_files = [f for f in files if is_pool_file(f)]
            if matching_files:
                rel_path = os.path.relpath(root, os.path.join(data_home, 'pools'))
                pool_files.extend((rel_path, f) for f in matching_files)
    else:
        files = os.listdir(search_path)
        matching_files = [f for f in files if is_pool_file(f)]
        pool_files.extend((path, f) for f in matching_files)
    
    return pool_files


def get_raw_pool_files(args):
    return get_pool_files(args, 'raw')

def get_processed_pool_files(args):
    return get_pool_files(args, 'processed')



def ensure_config_file(path_to_pool):
    data_home = get_data_home()
    config_path = os.path.join(data_home, 'pools', path_to_pool, 'config.json')
    if not os.path.exists(config_path):
        with open(config_path, 'w') as f:
            f.write(DEFAULT_CONFIG)
    return config_path


def get_config(args):
    return DEFAULT_CONFIG_JSON


def ensure_corresponding_path(path_to_pool_file, folder_name):
    data_home = get_data_home()
    path = os.path.join(data_home, folder_name, path_to_pool_file)
    
    path, filename = os.path.split(path)

    # remove the last extension
    # filename = str(filename).split('.')
    # if len(filename) > 1:
    #     filename = ''.join(filename[:-1])
    # else:
    #     filename = filename

    if filename.endswith('.csv'):
        filename = filename[:-4]
    elif filename.endswith('.csv.gz'):
        filename = filename[:-7]
    else: 
        filename = filename


    # create the folder
    path = os.path.join(get_data_home(), folder_name, path, filename)
    ensure_dir_exists(path)
    return path

def get_corresponding_path(path_to_pool_file, folder_name):
    return ensure_corresponding_path(path_to_pool_file, folder_name)
    



############################################
# Functions implementing the commands
############################################


def ls_command(args):
    """
    List all pool files (tx_pool_BLOCKID.json) in the given path.
    
    Args:
        args (list): Command line arguments after 'ls'
    """
  
    raw_pool_files = get_raw_pool_files(args)
    processed_pool_files = get_processed_pool_files(args)

    print("Raw Pool Files:")
    for rel_path, filename in raw_pool_files:
        print(os.path.join(rel_path, filename))

    print("Processed Pool Files:")
    for rel_path, filename in processed_pool_files:
        print(os.path.join(rel_path, filename))


def preprocess_step(args, config_json):
    pool_files = get_raw_pool_files(args)
    for rel_path, filename in pool_files:
        block_number = int(filename.split('_')[2].split('.')[0])
        full_path_to_folder = os.path.join(get_data_home(), 'pools', rel_path)
        full_path_to_raw_file = os.path.join(full_path_to_folder, filename)
        full_path_to_summary_folder = os.path.join(get_data_home(), 'codes')

        logger.info(f"Preparing pool file {full_path_to_raw_file}, saving to {full_path_to_folder}")
        
        if "-f" in args or "--force" in args:
            force_to_update = True
        else:
            force_to_update = False
        
        # get the corresponding path
        preprocess_main(
            full_path_to_raw_file, 
            block_number, 
            full_path_to_folder, 
            full_path_to_summary_folder,
            config_json["preprocess"],
            force_to_update=force_to_update 
        )


def download_step(args):

    path = None 
    block_number = None
    number_of_blocks = 1
    block_number_last = None
    look_back = 3600

    for i in range(len(args) - 1):
        if args[i].strip() == "--path": # relative path to a folder (with respect to the data home) where to save the pools
            path = args[i+1].strip()
        elif args[i].strip() == "--block-number": # the block number to start from
            block_number = int(args[i+1].strip())
        elif args[i].strip() == "--number-of-blocks": # the number of blocks to download
            number_of_blocks = int(args[i+1].strip())
        elif args[i].strip() == "--block-number-last": # the last block number to download
            block_number_last = int(args[i+1].strip())
        elif args[i].strip() == "--look-back": # the number of #TODO to look back in the past to find related transactions 
            look_back = int(args[i+1].strip())
            
    # resolve the path to the where to save the pools
    full_path_to_pools_dir = os.path.join(get_data_home(), 'pools')
    full_path_to_pools_dir = os.path.join(full_path_to_pools_dir, path)

    # resolve the path to the where to save the archives
    full_path_to_archive_dir = os.path.join(get_data_home(), 'archives')

    download_main(
        full_path_to_pools_dir,
        full_path_to_archive_dir,
        block_number,
        number_of_blocks,
        block_number_last,
        look_back
    )




def get_number_of_orders(args):
    for i, arg in enumerate(args):
        if arg == '-n':
            try:
                return int(args[i+1])
            except:
                print(f"Error parsing number of orders {args[i+1]}")
                sys.exit(1)
    return 100

def ordgen_command(args):
    pool_files = get_processed_pool_files(args)
    generate_n_orders = get_number_of_orders(args)

    for rel_path, filename in pool_files:
        logger.info(f"Generating orders for {os.path.join(rel_path, filename)}")
        # get the corresponding path
        corresponding_path = get_corresponding_path(os.path.join(rel_path, filename), 'orders')
        logger.info(f"Orders will be saved in {corresponding_path}")
        
        # get the full path        
        full_path = os.path.join(get_data_home(), 'pools', rel_path, filename)

        ordgen_main(
            full_path,  # where to read the pool file
            int(filename.split('_')[2].split('.')[0]), # block number
            corresponding_path, # where to save the orders
            generate_n_orders # the number of orders to generate
        )


def build_hardhat_cache(args, config_json):
    pool_files = get_processed_pool_files(args)
    path_to_hardhat_config = ensure_hardhat_config()

    warmup_ports = parse_warmup_ports(args)
    need_warmpup = len(warmup_ports) > 0

    for rel_path, filename in pool_files:
        if need_warmpup:
            print("building hardhat cache", file=sys.stderr)
            time_start = time.time()
            # during the warmup we execute all txs in the pool in a block with single transaction
            rel_path_to_tmp = get_corresponding_path(os.path.join(rel_path, filename), 'tmp')
            abs_path_to_tmp = os.path.join(get_data_home(), rel_path_to_tmp)
            path_to_pool = os.path.join(get_data_home(), 'pools', rel_path, filename)

            # first we need to generate the orders for the pool
            # the order is a df with columns: block_number,order
            # the order is a list of hashes
            # the name follows the pattern: tx_pool_{block_id}_allContracts_{uuid}.csv
            block_id = int(filename.split('_')[2].split('.')[0])
            single_tx_orders_dfs = []
            pool_df = pd.read_csv(os.path.join(get_data_home(), 'pools', rel_path, filename))

            for i, row in pool_df.iterrows():
                tx_hash = row['hash']
                single_tx_orders_dfs.append(pd.DataFrame({'block_number': [block_id], 'order': [tx_hash]}))

            # now need to save each to the tmp folder
            ensure_dir_exists(abs_path_to_tmp)
            for i, df in enumerate(single_tx_orders_dfs):
                tx_hash = df.iloc[0]['order']
                if tx_hash.startswith('0x'):
                    tx_hash = tx_hash[2:]
                uuid_hash_derived = tx_hash
                df.to_csv(os.path.join(abs_path_to_tmp, f"tx_pool_{block_id}_allContracts_{uuid_hash_derived}.csv"), index=False)

            path_to_warmpup_orders = os.path.join(get_data_home(), rel_path_to_tmp)  
            path_to_warmpup_executions = os.path.join(path_to_warmpup_orders, '..', 'executions')
            ensure_dir_exists(path_to_warmpup_executions)


            with HardhatEnvironment(
                warmup_ports, # ports to open
                os.path.join(get_data_home(), "hardhat.config.js"), 
                stdout_file_path=os.path.join(get_data_home(), "logs", "hardhat-logs.log"),
                stderr_file_path=os.path.join(get_data_home(), "logs", "hardhat-errors.log"),
                need_trace=False) as hardhat:
                exec_main(
                    path_to_warmpup_orders,
                    path_to_pool,
                    block_id,
                    path_to_hardhat_config,
                    {
                        'max_workers': 3,
                        'max_retry': 1
                    },
                    [('localhost', port) for port in warmup_ports], # available_hardhat_servers
                    path_to_warmpup_executions
                )

            time_to_build_cache = time.time() - time_start
            print(f"building hardhat cache took {time_to_build_cache} seconds", file=sys.stderr)
    return


def exec_command(args, config_json, open_hh_ports):
    pool_files = get_processed_pool_files(args)
    path_to_hardhat_config = ensure_hardhat_config()

    for rel_path, filename in pool_files:
        rel_path_to_orders = get_corresponding_path(os.path.join(rel_path, filename), 'orders')
        abs_path_to_orders = os.path.join(get_data_home(), rel_path_to_orders)

        rel_path_to_executions = get_corresponding_path(os.path.join(rel_path, filename), 'executions')
        abs_path_to_executions = os.path.join(get_data_home(), rel_path_to_executions)

        available_hardhat_servers = [ ('localhost', port) for port in open_hh_ports]

        exec_main(
            abs_path_to_orders,
            os.path.join(get_data_home(), 'pools', rel_path, filename),
            int(filename.split('_')[2].split('.')[0]),
            path_to_hardhat_config,
            config_json["exec"], 
            available_hardhat_servers,
            abs_path_to_executions
        )

def exec_command_with_anvil(args, config_json):
    pool_files = get_processed_pool_files(args)

    for rel_path, filename in pool_files:
        
        block_number = int(filename.split(".")[0].split("_")[-1])
        abs_path_to_pool = os.path.join(get_data_home(), 'pools', rel_path, filename)
        
        rel_path_to_orders = get_corresponding_path(os.path.join(rel_path, filename), 'orders')
        abs_path_to_orders = os.path.join(get_data_home(), rel_path_to_orders)

        order_path_list = []
        for order_file in os.listdir(abs_path_to_orders):
            order_path_list.append(os.path.join(abs_path_to_orders, order_file))


        rel_path_to_executions = get_corresponding_path(os.path.join(rel_path, filename), 'executions')
        abs_path_to_executions = os.path.join(get_data_home(), rel_path_to_executions)
    
    
        rel_path_to_caches = get_corresponding_path(rel_path, 'caches')
        abs_path_to_caches = os.path.join(get_data_home(), rel_path_to_caches)
        
        need_force = ('-f' in args) or ('--force' in args)

        # TODO: check the parallel number
        exec_w_anvil_main(
            block_number=block_number,
            fork_url=None,
            abs_path_to_pool=abs_path_to_pool,
            abs_path_to_orders_list = order_path_list,
            abs_path_to_executions=abs_path_to_executions,
            n_threads=1,
            force=need_force,
            abs_path_to_caches= abs_path_to_caches if "--cache" in args else None,
            disable_gas_limit=True
        )


def priority_exec_command(args, config_json, open_hh_ports):
    pool_files = get_processed_pool_files(args)
    path_to_hardhat_config = ensure_hardhat_config()

    print(pool_files)

    for rel_path, filename in pool_files:
        rel_path_to_priority_executions = get_corresponding_path(os.path.join(rel_path, filename), 'priority_executions')
        abs_path_to_priority_executions = os.path.join(get_data_home(), rel_path_to_priority_executions)
        logger.info(f"Executing block in {rel_path_to_priority_executions} with geth priority!")

    #     # available_hardhat_servers = [
    #     #     ('localhost', 1234),
    #     #     ('localhost', 1235),
    #     #     ('localhost', 1236),
    #     #     ('localhost', 1237),
    #     #     ('localhost', 1238),
    #     #     ('localhost', 1239),
    #     #     # ('localhost', 5001)
    #     # ]

        available_hardhat_servers = [ ('localhost', port) for port in open_hh_ports]

        priority_exec_main(
            os.path.join(get_data_home(), 'pools', rel_path, filename),
            int(filename.split('_')[2].split('.')[0]),
            path_to_hardhat_config,
            config_json["exec"], 
            available_hardhat_servers,
            abs_path_to_priority_executions
        )

def parse_port_expression(port_expression):
    if port_expression.isdigit():
        return [int(port_expression)]
    elif '-' in port_expression:
        if port_expression.count('-') == 1:
            p1, p2 = port_expression.split('-')
            if p1.isdigit() and p2.isdigit():
                return list(range(int(p1), int(p2)+1))
            else:
                logger.warning(f"Error parsing port expression {port_expression}")
                return []
        else:
            logger.warning(f"Error parsing port expression {port_expression}")
            return []

def parse_hardhat_ports(args):
    open_hh_ports = []
    for i, arg in enumerate(args):
        if arg == '-hhp' or arg == "--hhp":
            to_parse = args[i+1]
            open_hh_ports = parse_port_expression(to_parse)
    return open_hh_ports

def parse_warmup_ports(args):
    warmup_ports = []
    for i, arg in enumerate(args):
        if arg == '--warmup-ports':
            if i >= len(args) - 1:
                logger.warning(f"Error parsing warmup ports {args[i+1]}")
                return []
            to_parse = args[i+1]
            warmup_ports = parse_port_expression(to_parse)
    return warmup_ports


def instgen_command(args, config_json):
    pass

def solveinst_command(args, config_json):
    pass

def report_command(args, config_json):
    need_force = ('-f' in args) or ('--force' in args)


    abs_path_to_postverifieds = os.path.join(get_data_home(), 'postverifieds', args[0])
    abs_path_to_reports = os.path.join(get_data_home(), 'reports')
    abs_path_to_pools = os.path.join(get_data_home(), 'pools', args[0])
    abs_path_to_aggregates = os.path.join(get_data_home(), 'aggregate', args[0])
    
 
    report_main(
        abs_path_to_pools=abs_path_to_pools,
        abs_path_to_postverifieds=abs_path_to_postverifieds,
        abs_path_to_reports=abs_path_to_reports,
        abs_path_to_aggregates=abs_path_to_aggregates
    )

def aggregate_command(args, config_json):
    pool_files = get_processed_pool_files(args)
    
    # print(f"pool files: {pool_files}", file=sys.stderr) # TODO: remove this

    for rel_path, filename in pool_files:
        print(f"pool file: {os.path.join(rel_path, filename)}", file=sys.stderr) # TODO: remove this
        sys.stderr.flush()
        block_id = int(filename.split('_')[2].split('.')[0])
        # logger.info(f"Generating orders for {os.path.join(rel_path, filename)}")
        # get the corresponding path
        corresponding_path = get_corresponding_path(os.path.join(rel_path, filename), 'orders')
        logger.info(f"Aggregate will be saved in {corresponding_path}")
        # get the full path        
        full_path = os.path.join(get_data_home(), 'pools', rel_path, filename)
        path_to_executions = get_corresponding_path(os.path.join(rel_path, filename), 'executions')
        path_to_aggregate = ensure_corresponding_path(os.path.join(rel_path, filename), 'aggregate')
        
        aggregate_main(
            path_to_executions,
            block_id, 
            path_to_aggregate,
            full_path
        )

        # aggregate_main(
        #     full_path,  # where to read the pool file
        #     block_id, # block number
        #     corresponding_path, # where to save the orders
        #     config_json["ordgen"] # the configuration
        # )

def post_aggregate_command(args):
    pool_files = get_processed_pool_files(args)
    
    for rel_path, filename in pool_files:
        block_id = int(filename.split('_')[2].split('.')[0])
        full_path = os.path.join(get_data_home(), 'pools', rel_path, filename)
        path_to_aggregate = ensure_corresponding_path(os.path.join(rel_path, filename), 'aggregate')
        
        post_aggregate_main(
            block_id, 
            path_to_aggregate,
            full_path
        )


def detect_dependencies_step(args):
    # same as for the aggregate command 
    pool_files = get_processed_pool_files(args)

    for rel_path, filename in pool_files:
        
        block_id = int(filename.split('_')[2].split('.')[0])
        full_path_to_pool_folder = os.path.join(get_data_home(), 'pools', rel_path)        
        logger.info(f"Analyzing dependencies for {os.path.join(rel_path, filename)}")
        

        path_to_aggregate_logs = get_corresponding_path(os.path.join(rel_path, filename), 'aggregate')
        logger.info(f"Path to aggregate logs: {path_to_aggregate_logs}")

        where_to_save_path = os.path.abspath(os.path.join(get_data_home(), 'dependency_graphs'))
        where_to_save_path = os.path.join(where_to_save_path, rel_path)
        where_to_save_path = os.path.abspath(where_to_save_path)

        ensure_dir_exists(where_to_save_path)
               
        logger.info(f"Orders will be saved in {where_to_save_path}")

        detect_dependencies_main(
            full_path_to_pool_folder, 
            block_id,
            path_to_aggregate_logs,
            where_to_save_path
        )       

        # now we additionally rendeer that graph

        where_to_read_csv = os.path.join(where_to_save_path, f"dependencies_{block_id}.csv.gz")
        # img_path = os.path.join(where_to_save_path, 'img')
        img_path = os.path.join(where_to_save_path, './')
        
        os.makedirs(img_path, exist_ok=True)
        path_to_save_img = os.path.join(img_path, f"dependency_graph_{block_id}.png")

        visualize_dependencies_main(
            where_to_read_csv,
            path_to_save_img
        )
        

def generate_permutation_tables(args):
    pool_files = get_processed_pool_files(args)

    for rel_path, filename in pool_files:
        
        # path data
        block_id = int(filename.split('_')[2].split('.')[0])
        full_path_to_pool_folder = os.path.join(get_data_home(), 'pools', rel_path)
        full_path_to_pool_file = os.path.join(full_path_to_pool_folder, filename)

        full_path_to_orders = get_corresponding_path(os.path.join(rel_path, filename), 'orders')
        full_path_to_aggregate_folder = os.path.join(get_data_home(), 'aggregate', rel_path)
        full_path_to_graphs = os.path.join(get_data_home(), 'dependency_graphs', rel_path)
        full_path_to_tables = os.path.join(get_data_home(), 'tables', rel_path)
        # ensure the tables folder exists
        ensure_dir_exists(full_path_to_tables)
        
        graph_csv = os.path.join(full_path_to_graphs, f"dependencies_{block_id}.csv.gz")
        paths_to_orders = [os.path.join(full_path_to_orders, f) for f in os.listdir(full_path_to_orders) if (f.endswith('.csv') or f.endswith('.csv.gz'))]


        create_tables_main(
            block_id,
            full_path_to_pool_file,
            full_path_to_orders,
            full_path_to_aggregate_folder,
            graph_csv,
            paths_to_orders,
            full_path_to_tables
        )

# TODO: it's terrible idea, should be derived from objective
def get_solution_suffix(args):
    solution_suffix = ""
    for i, arg in enumerate(args):
        if arg == '--objective':
            try:
                user_choice = args[i+1]
                if user_choice == 'total-fees':
                    solution_suffix = 'fees'
                elif user_choice == 'total-gas':
                    solution_suffix = 'gas'
                elif user_choice == 'miner-revenue':
                    solution_suffix = 'miner'
                else: 
                    solution_suffix = user_choice
            except:
                print(f"Error parsing solution suffix {args[i+1]}")
        # remove all underscores and dashes from the suffix
    
    if "--only-block-txs" in args:
        solution_suffix += "poor"
    solution_suffix = solution_suffix.replace('_', '').replace('-', '')
    return solution_suffix

def use_tracer(args):
    # search for --no-tracer flag
    for i, arg in enumerate(args):
        if arg == '--no-tracer':
            return False
    return True


def solve_command(args):

    # based on this, we will have different optimization types
    optimize_type = "miner-revenue"
    for i, arg in enumerate(args):
        if arg == '--objective':
            try:
                user_choise = args[i+1]
                if user_choise == 'total-fees':
                    optimize_type = 'total-fees'
                elif user_choise == 'total-gas':
                    optimize_type = 'total-gas'
                elif user_choise == 'miner-revenue':
                    optimize_type = 'miner-revenue'

            except:
                print(f"Error parsing optimization type {args[i+1]}")

    solution_suffix = get_solution_suffix(args)

    pool_files = get_processed_pool_files(args)
    for rel_path, filename in pool_files:
        # try:
        if True:
            # path data
            block_id = int(filename.split('_')[2].split('.')[0])

            full_path_to_pool_folder = os.path.join(get_data_home(), 'pools', rel_path)
            full_path_to_pool_file = os.path.join(full_path_to_pool_folder, filename)

            full_path_to_orders = get_corresponding_path(os.path.join(rel_path, filename), 'orders')
            full_path_to_aggregate_folder = os.path.join(get_data_home(), 'aggregate', rel_path)
            full_path_to_tables = os.path.join(get_data_home(), 'tables', rel_path)
            full_path_to_solution = os.path.join(get_data_home(), 'solutions', rel_path)
            # ensure the tables folder exists
            ensure_dir_exists(full_path_to_solution)
            
            # read relevant paths
            paths_to_orders = [os.path.join(full_path_to_orders, f) for f in os.listdir(full_path_to_orders) if (f.endswith('.csv') or f.endswith('.csv.gz'))]
            path_to_tables = os.path.join(full_path_to_tables, f"table_{block_id}.csv.gz")
            path_to_aggregated_stats = os.path.join(full_path_to_aggregate_folder, f"tx_pool_{block_id}", f"aggregated_stats_{block_id}.csv.gz")
            path_to_solution = os.path.join(full_path_to_solution, f"solution_{block_id}{solution_suffix}.csv.gz")
            
            # chech if table exists
            if not os.path.exists(path_to_tables):
                logger.warning(f"Table {path_to_tables} does not exist")
                continue
            # check that table is not empty
            try:
                table_df = pd.read_csv(path_to_tables, compression='gzip' if path_to_tables.endswith('.gz') else None)
                if table_df.empty:
                    logger.warning(f"Table {path_to_tables} is empty")
                    continue
            except:
                logger.warning(f"Error reading table {path_to_tables}")
                continue


            path_to_pool = os.path.join(full_path_to_pool_folder, filename)
            # read path_to_pool
            path_to_pool_df = pd.read_csv(path_to_pool, compression='gzip' if path_to_pool.endswith('.gz') else None)
            # create mapping tx -> effective gas price
            tx_to_priority_fee_per_gas = {}
            for i, row in path_to_pool_df.iterrows(): # 0x1, 0
                if row['type'] in [2.0, '0x2', 2]:
                    tip = min(row['maxFeePerGas'] - row['block_baseFeePerGas'], row['maxPriorityFeePerGas'])
                    burnt = row['block_baseFeePerGas']

                    if optimize_type == 'total-fees':
                        tx_to_priority_fee_per_gas[row['hash']] = tip + burnt
                    elif optimize_type == 'total-gas':
                        tx_to_priority_fee_per_gas[row['hash']] = 10000
                    elif optimize_type == 'miner-revenue':
                        tx_to_priority_fee_per_gas[row['hash']] = tip
                    else: 
                        logger.warning(f"Unrecognized optimization type {optimize_type}")
                        tx_to_priority_fee_per_gas[row['hash']] = tip + burnt

                elif row['type'] in [0.0, '0x0', 0, '0x1', 1, 1.0]:
                    if optimize_type in ['total-fees', 'miner-revenue']:
                        tx_to_priority_fee_per_gas[row['hash']] = row['gasPrice']
                    elif optimize_type == 'total-gas':
                        tx_to_priority_fee_per_gas[row['hash']] = 10000
                    else: 
                        logger.warning(f"Unrecognized optimization type {optimize_type}")
                        tx_to_priority_fee_per_gas[row['hash']] = row['gasPrice']
                    
                else:
                    logger.warning(f"Unrecognized type {row['type']} for tx {row['hash']}")
                    tx_to_priority_fee_per_gas[row['hash']] = 10000

            for tx in tx_to_priority_fee_per_gas:
                tx_to_priority_fee_per_gas[tx] /= 1e4
                tx_to_priority_fee_per_gas[tx] = int(tx_to_priority_fee_per_gas[tx])
                # print(f"Tx: {tx} -> {tx_to_priority_fee_per_gas[tx]}")            

            where_to_save_constraints = os.path.join(get_data_home(), 'instances', rel_path)
            where_to_save_solution = os.path.join(get_data_home(), 'solutions', rel_path)
            ensure_dir_exists(where_to_save_constraints)
            
            # if OEM_VERBOSITY > 3:
            #     for tx in tx_to_priority_fee_per_gas:
            #         print(f"Tx: {tx} -> {tx_to_priority_fee_per_gas[tx]}")

            include_list = []
            if "--only-block-txs" in args:
                # print(f"Debuggning block {block_id}")
                block_hashes = download_block_hashes(block_id)
                # for block_hash in block_hashes['order']:
                #     print(f"Block hash: {block_hash}")
                block_hashes['order'] = block_hashes['order'].apply(lambda x: x if x.startswith('0x') else '0x' + x)
                # print(block_hashes.columns)
                include_list = block_hashes['order'].tolist()

            # print(f"Include list: {include_list} for block {block_id}")
            

            solve_main(
                block_id,
                full_path_to_pool_file,
                path_to_tables, 
                path_to_aggregated_stats,
                tx_to_priority_fee_per_gas,
                where_to_save_solution, # let for now constraints and solution be in the same folder
                path_to_solution,
                include_only_txs=include_list     
            )

        # except Exception as e:
        #     print(f"Error solving the instance: {str(e)}")
        #     continue



def download_block_hashes(block_id):
    # Connect to Ethereum node

    url = get_default_web3_url()
    w3 = Web3(Web3.HTTPProvider(url))
    
    try:
        # Get block information
        block = w3.eth.get_block(block_id)

        # print(f"Block: {block}")
        
        # Get transaction hashes
        tx_hashes = block.transactions

        # now for each transaction get its hasused
        tx_to_gas_used = {}
        tx_to_type = {}
        for tx_hash in tx_hashes:
            tx = w3.eth.get_transaction_receipt(tx_hash)
            tx_to_gas_used[tx_hash.hex()] = tx.gasUsed
            tx_to_type[tx_hash.hex()] = tx.type
        if OEM_VERBOSITY > 4:
            for tx_hash in tx_hashes:
                print(f"Tx: {tx_hash.hex()} -> {tx_to_gas_used[tx_hash.hex()]}")
        
        # pring real gas used 
        logger.info(f"Block: {block_id} Real gas used: {sum(tx_to_gas_used.values())}")
        logger.info(f"Block: {block_id} Real gas used no type 3: {sum([tx_to_gas_used[tx] for tx in tx_to_gas_used if tx_to_type[tx] != 3])}")

        # Create list of tuples (block_number, transaction_hash)
        data = [(block_id, tx_hash.hex()) for tx_hash in tx_hashes]
        
        # Create DataFrame
        df = pd.DataFrame(data, columns=['block_number', 'order'])
        return df
        
    except Exception as e:
        print(f"Error: {str(e)}")
        return None


def postverify_command(args):
    # get ports 

    # get solution suffix

    solution_suffix = get_solution_suffix(args)
    need_trace = use_tracer(args)

    open_hh_ports = parse_hardhat_ports(args)
    if not open_hh_ports:
        open_hh_ports = [1234]

    pool_files = get_processed_pool_files(args)
    for rel_path, filename in pool_files:
        node_id = int(filename.split('_')[2].split('.')[0])
        if os.path.exists(os.path.join(get_data_home(), 'solutions', rel_path, f"solution_{node_id}{solution_suffix}.csv")) or \
            os.path.exists(os.path.join(get_data_home(), 'solutions', rel_path, f"solution_{node_id}{solution_suffix}.csv.gz")): 
            # make a copy and name it solution_{node_id}full.csv

            path_to_real_block = os.path.join(get_data_home(), 'solutions', rel_path, f"solution_{node_id}real.csv.gz")
            
            os.makedirs(os.path.join(get_data_home(), 'executions', rel_path), exist_ok=True)

            # download the block if it does not exist
            # if not os.path.exists(path_to_real_block):
            # special case for the real block 
            block_hashes = download_block_hashes(node_id)
            if OEM_VERBOSITY > 7:
                # print all 'order' column
                print("what we've just downloaded for block", node_id)
                for block_hash in block_hashes['order']:
                    print(f"\thash: {block_hash}")
            block_hashes['order'] = block_hashes['order'].apply(lambda x: x if x.startswith('0x') else '0x' + x)
            block_hashes.to_csv(path_to_real_block, index=False, compression='gzip' if path_to_real_block.endswith('.gz') else None)
            with HardhatEnvironment(
                open_hh_ports, # ports to open
                os.path.join(get_data_home(), "hardhat.config.js"), 
                stdout_file_path=os.path.join(get_data_home(), "logs", "hardhat-logs.log"),
                stderr_file_path=os.path.join(get_data_home(), "logs", "hardhat-errors.log"),
                need_trace=need_trace) as hardhat:
                
                exec_main(
                    os.path.join(get_data_home(), 'solutions', rel_path),
                    os.path.join(get_data_home(), 'pools', rel_path, filename),
                    node_id, # block_id
                    os.path.join(get_data_home(), "hardhat.config.js"), # path_to_hardhat_config
                    {
                        'max_workers': 3,
                        'max_retry': 3
                    },
                    [('localhost', port) for port in open_hh_ports], # available_hardhat_servers
                    os.path.join(get_data_home(), 'executions', rel_path), # abs_path_to_executions
                    [str(node_id) + "real"]
                )

            with HardhatEnvironment(
                open_hh_ports, # ports to open
                os.path.join(get_data_home(), "hardhat.config.js"), 
                stdout_file_path=os.path.join(get_data_home(), "logs", "hardhat-logs.log"),
                stderr_file_path=os.path.join(get_data_home(), "logs", "hardhat-errors.log"),
                need_trace=need_trace) as hardhat:
                exec_main(
                    os.path.join(get_data_home(), 'solutions', rel_path),
                    os.path.join(get_data_home(), 'pools', rel_path, filename),
                    node_id, # block_id
                    os.path.join(get_data_home(), "hardhat.config.js"), # path_to_hardhat_config
                    {
                        'max_workers': 3,
                        'max_retry': 3
                    },
                    [('localhost', port) for port in open_hh_ports], # available_hardhat_servers
                    os.path.join(get_data_home(), 'executions', rel_path), # abs_path_to_executions
                    [str(node_id) + solution_suffix]
                )

        else: 
            # resolve rel_path to the full path
            print(f"No file found for {os.path.join(rel_path, filename)}")


def postverify_command_w_anvil(args):

    need_force = ('-f' in args) or ('--force' in args)

    # get solution suffix
    solution_suffix = get_solution_suffix(args)

    pool_files = get_processed_pool_files(args)
    for rel_path, filename in pool_files:
        
        rel_path_to_caches = get_corresponding_path(rel_path, 'caches')
        abs_path_to_caches = os.path.join(get_data_home(), rel_path_to_caches)

        node_id = block_number = int(filename.split('_')[2].split('.')[0])
        rel_path_to_postverifieds = get_corresponding_path(rel_path, 'postverifieds')
        abs_path_to_postverifieds = os.path.join(get_data_home(), rel_path_to_postverifieds)
        abs_path_to_pool = os.path.join(get_data_home(), 'pools', rel_path, filename)
                
        if solution_suffix == "all":            
            rel_path_to_orders = get_corresponding_path(rel_path, 'solutions')
            abs_path_to_orders = os.path.join(get_data_home(), rel_path_to_orders)

            order_path_list = []
            for order_file in os.listdir(abs_path_to_orders):
                if order_file.startswith(f"solution_") and (order_file.endswith(".csv") or order_file.endswith(".csv.gz")):
                    order_path_list.append(os.path.join(abs_path_to_orders, order_file))


            rel_path_to_executions = get_corresponding_path(rel_path, 'postverifieds')
            abs_path_to_executions = os.path.join(get_data_home(), rel_path_to_executions)
        
        

            

            # TODO: check the parallel number
            exec_w_anvil_main(
                block_number=block_number,
                fork_url=None,
                abs_path_to_pool=abs_path_to_pool,
                abs_path_to_orders_list = order_path_list,
                abs_path_to_executions=abs_path_to_executions,
                n_threads=1,
                force=need_force,
                abs_path_to_caches= abs_path_to_caches if "--cache" in args else None,
                disable_gas_limit=False
            )
            

            # This part can be a different action. We have no control over this part now
            abs_path_to_real_order = os.path.join(get_data_home(), 'solutions', rel_path, f"solution_{node_id}real.csv.gz")
            
            abs_path_to_priority_order = os.path.join(get_data_home(), 'solutions', rel_path, f"solution_{node_id}priority.csv.gz")
        
            # download the block if it does not exist
            if not os.path.exists(abs_path_to_real_order):
            # special case for the real block 
                df_real = pd.DataFrame(eth.eth_getBlockByNumber(block_number, True)['transactions'])
                df_real['order']=df_real['hash']
                df_real['block_number'] = block_number
                df_real = df_real[['order', 'block_number']]
                df_real.to_csv(abs_path_to_real_order, index=False, compression='gzip' if abs_path_to_real_order.endswith('.gz') else None)
            
            if not os.path.exists(abs_path_to_priority_order):
                df_priority = pd.read_csv(abs_path_to_pool, compression='gzip' if abs_path_to_priority_order.endswith('.gz') else None)
                df_priority['order'] = df_priority['hash']
                df_priority['block_number'] =block_number
                df_priority = df_priority[['order', 'block_number']]
                # Mainly for naming, TODO: find a less redundent way
                df_priority.to_csv(abs_path_to_priority_order, index=False, compression='gzip' if abs_path_to_priority_order.endswith('.gz') else None)
        
            # Real execution
            exec_w_anvil_main(
                block_number=block_number,
                fork_url=None,
                abs_path_to_pool=abs_path_to_pool,
                abs_path_to_orders_list = [abs_path_to_real_order],
                abs_path_to_executions=abs_path_to_postverifieds,
                n_threads=1,
                abs_path_to_caches= abs_path_to_caches if "--cache" in args else None,
                force=need_force,
                ordering='fifo',
                disable_gas_limit=False
                #default is fifo
            )
            # Priority execution
            exec_w_anvil_main(
                block_number=block_number,
                fork_url=None,
                abs_path_to_pool=abs_path_to_pool,
                abs_path_to_orders_list = [abs_path_to_priority_order],
                abs_path_to_executions=abs_path_to_postverifieds,
                n_threads=1,
                abs_path_to_caches= abs_path_to_caches if "--cache" in args else None,
                force=need_force,
                ordering='fees', #default is fifo
                disable_gas_limit=False
            )
            logging.info(f'Post verification of {block_number} is done!')
        
        
        else:
            # node_id is block number
            if os.path.exists(os.path.join(get_data_home(), 'solutions', rel_path, f"solution_{node_id}{solution_suffix}.csv")) or \
                os.path.exists(os.path.join(get_data_home(), 'solutions', rel_path, f"solution_{node_id}{solution_suffix}.csv.gz")): 
                # make a copy and name it solution_{node_id}full.csv

                # Here we download the real order if it's not exists

                
                abs_path_solution = os.path.join(get_data_home(), 'solutions', rel_path, f"solution_{str(node_id) + solution_suffix}.csv.gz")
                

                
                order_list = [
                    abs_path_solution
                ]
                
                exec_w_anvil_main(
                    block_number=block_number,
                    fork_url=None,
                    abs_path_to_pool=abs_path_to_pool,
                    abs_path_to_orders_list = order_list,
                    abs_path_to_executions=abs_path_to_postverifieds,
                    force=need_force,
                    n_threads=1,
                    abs_path_to_caches= abs_path_to_caches if "--cache" in args else None,
                    disable_gas_limit=False
                )                
            else: 
                # resolve rel_path to the full path
                print(f"No file found for {os.path.join(rel_path, filename)}")
    
        

def get_default_web3_url():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", '-u', '--json-rpc', '--fork-url', type=str, default=None)
    args, unknown = parser.parse_known_args()
    return args.url


def set_defualt_web3_url():
    
    # TODO: rewrite this using for so it follows other part of the code.
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", '-u', '--json-rpc', '--fork-url', type=str, default=None)
    args, unknown = parser.parse_known_args()
    
    eth.DEFAULT_WEB3_URL = args.url
    eth_async.DEFAULT_WEB3_URL = args.url
    if args.url:
        logger.debug(f"Default web3 URL is set to {args.url}")


def main():
    # check if help 

    if len(sys.argv) == 1:
        print(HELP_STRING)
        sys.exit(0)

    command = sys.argv[1]
    args = sys.argv[2:]

    # first if help then print and exit
    if command in ['h', '-h', '--h', 'help', '-help', '--help']:
        print(HELP_STRING)
        sys.exit(0)
    
    # set the data home
    set_data_home(args)
    ensure_home_data_structure()

    # if ls then print and exit
    if command == 'ls':
        ensure_home_data_structure()
        ls_command(args)
        sys.exit(0)


    # check args to see if it is required to set default path for web3 
    set_defualt_web3_url()
    
    open_hardhat_ports = parse_hardhat_ports(args)
    config_json = DEFAULT_CONFIG_JSON
    config_json = get_config(args)
    
    if command == 'download':
        download_step(args)
    elif command == 'preprocess':
        preprocess_step(args, config_json)
    elif command == 'ordgen':
        ordgen_command(args)
    elif command == 'report':
        report_command(args, config_json)
    elif command == 'exec':

        if "--anvil" in args:
            logger.debug("Executing using Anvil")
            exec_command_with_anvil(args, config_json)
            
        else:
            logger.debug("Executing using Hardhat")
            # first we need to `yarn link hardhat-tracer` in the hardhat folder
            cwd_saved = os.getcwd()
            os.chdir(os.path.join(get_data_home()))
            os.system("yarn link hardhat-tracer")
            os.chdir(cwd_saved)
            need_trace = use_tracer(args)

            # build_hardhat_cache(args, config_json)

            with HardhatEnvironment(
                open_hardhat_ports, # ports to open 
                os.path.join(get_data_home(), "hardhat.config.js"), 
                stdout_file_path=os.path.join(get_data_home(), "logs", "hardhat-logs.log"),
                stderr_file_path=os.path.join(get_data_home(), "logs", "hardhat-errors.log"),
                need_trace=need_trace) as hardhat:
                
                exec_command(args, config_json, open_hardhat_ports)
    
    elif command == 'priority_exec':
        # first we need to `yarn link hardhat-tracer` in the hardhat folder
        cwd_saved = os.getcwd()
        os.chdir(os.path.join(get_data_home()))
        os.system("yarn link hardhat-tracer")
        os.chdir(cwd_saved)
        need_trace = use_tracer(args)

        with HardhatEnvironment(
            open_hardhat_ports, # ports to open 
            os.path.join(get_data_home(), "hardhat.config.priority.js"), 
            stdout_file_path=os.path.join(get_data_home(), "logs", "hardhat-logs.log"),
            stderr_file_path=os.path.join(get_data_home(), "logs", "hardhat-errors.log"),
            need_trace=need_trace) as hardhat:
            
            priority_exec_command(args, config_json, open_hardhat_ports)    

    elif command == 'instgen':
        pass
    elif command == 'solveinst':
        pass
    elif command == 'report':
        pass
    elif command == 'aggregate':
        aggregate_command(args, config_json)
    elif command == 'post_aggregate':
        post_aggregate_command(args)
    elif command == 'detect_dependencies':
        detect_dependencies_step(args) 
    elif command == 'generate_permutation_tables':
        # try:
        generate_permutation_tables(args)
        # except Exception as e:
            # print(f"Error generating permutation tables: {str(e)}")
    elif command == 'solve':
        # try:
        if True:
            solve_command(args)
        # except Exception as e:
        #     print(f"Error solving the instance: {str(e)}")
    elif command == 'postverify':
        if "--anvil" in args:
            logger.debug("Verifying using Anvil")
            postverify_command_w_anvil(args)
        else:
            postverify_command(args)
    else:
        print(f"Unrecognized command {command}, for help run oem.py -h")
        sys.exit(1)

if __name__ == '__main__' :
    main()