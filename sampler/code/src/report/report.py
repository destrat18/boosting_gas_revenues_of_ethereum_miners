import argparse, os, signal
from pathlib import Path
import pandas as pd
import random, time
from web3 import Web3, HTTPProvider
from web3.types import HexBytes
import numpy as np
from decimal import Decimal
from threading import Thread
import multiprocessing as mp
import logging
import subprocess
import socket
from src import eth
import requests
import time
import shutil
from src.util import decimal_to_hex, hex_to_decimal


def calc_miner_revenue(tx):
    if tx['type_x'] in ['0', '1', '0x0', '0x1', 0, 1]:
        return (tx['gasPrice'] - tx['block_baseFeePerGas'])*tx['gasUsed']
    elif tx['type_x'] in ['2', '0x2', 2]:
        return min(tx['maxPriorityFeePerGas'], tx['maxFeePerGas'] - tx['block_baseFeePerGas']) * tx['gasUsed']
    else:
        raise ValueError(f"Invalid type: {tx['type_x']}")


def calc_tx_fee(tx):
    if tx['type_x'] in ['0', '1', '0x0', '0x1', 0, 1]:
        return tx['gasPrice']*tx['gasUsed']
    elif tx['type_x'] in ['2', '0x2', 2]:
        return min(tx['maxPriorityFeePerGas']+tx['block_baseFeePerGas'], tx['maxFeePerGas']) * tx['gasUsed']
    else:
        raise ValueError(f"Invalid type: {tx['type_x']}")
    
def process_block(block_number, abs_path_to_pools, abs_path_to_aggregates, abs_path_to_postverifieds):
    
    try:
        start_time = time.time()
        
        reports = []
        
        df_pool = pd.read_csv(os.path.join(abs_path_to_pools, str(block_number), f"tx_pool_{block_number}.csv.gz"), compression='gzip', dtype=str)
        
        df_agg = pd.read_csv(os.path.join(abs_path_to_aggregates, block_number, f"tx_pool_{block_number}", f"aggregated_stats_{block_number}.csv.gz"), compression='gzip', dtype=str)
        
        report = None
 
        
        # Add mined block for comparison
        mined_block = eth.eth_getBlockByNumber(block_number, True)
        df_mined = pd.DataFrame(mined_block['transactions'])
        if len(df_mined) > 0:
            df_mined_receipts = pd.DataFrame(eth.eth_getBlockReceipts(mined_block['hash']))
            df_ = df_mined.merge(df_mined_receipts, left_on='hash', right_on='transactionHash', how='left')
            # Ignore type 3 transactions
            df_ = df_[~df_['type_x'].isin([3, '3', '0x3'])]
            
            df_['block_baseFeePerGas'] = mined_block['baseFeePerGas']
            df_['effectiveGasPrice'] = df_['effectiveGasPrice'].apply(hex_to_decimal)
            df_['gasUsed'] = df_['gasUsed'].apply(hex_to_decimal)
            df_['block_baseFeePerGas'] = df_['block_baseFeePerGas'].apply(hex_to_decimal)
            df_['maxPriorityFeePerGas'] = df_['maxPriorityFeePerGas'].fillna('0').apply(hex_to_decimal)
            df_['maxFeePerGas'] = df_['maxFeePerGas'].fillna('0').apply(hex_to_decimal)
            df_['gasPrice'] = df_['gasPrice'].fillna('0').apply(hex_to_decimal)

            df_['tx_fee'] = df_.apply(calc_tx_fee, axis=1)                    
            df_['miner_revenue'] = df_.apply(calc_miner_revenue, axis=1)
            df_['burnt'] = df_['block_baseFeePerGas'] * df_['gasUsed']
            assert((df_['burnt']+df_['miner_revenue'] == df_['tx_fee']).all())
            
            reports.append(
                {
                    'block_number': block_number,
                    'stat_id': "mined",
                    'transactionCount': len(df_),
                    'failedTransactionCount': None,
                    'totalGasUsed': df_['gasUsed'].sum(),
                    'totalBurnt': df_['burnt'].sum(),
                    'totalTxFee': df_['tx_fee'].sum(),
                    'totalMinerRevenue': df_['miner_revenue'].sum(),
                }
            )
        
        
        max_miner_revenue = 0
        report = None
        # Add permutations to the report 
        for order_id in df_agg['order'].unique():
            df_ = df_agg[df_agg['order'] == order_id].merge(df_pool, left_on='hash', right_on='hash', how='left')
            df_['index'] = df_['index'].apply(int)
            df_ = df_.sort_values('index')
            
            df_['gasUsed']= df_['gasUsed'].apply(Decimal)
            
            df_['block_baseFeePerGas'] = df_['block_baseFeePerGas'].apply(Decimal)
            df_['maxPriorityFeePerGas'] = df_['maxPriorityFeePerGas_x'].apply(Decimal) if 'maxPriorityFeePerGas_x' in df_.columns else df_['maxPriorityFeePerGas'].apply(Decimal)
            df_['maxFeePerGas'] = df_['maxFeePerGas'].apply(Decimal) if 'maxFeePerGas' in df_.columns else df_['maxFeePerGas_x'].apply(Decimal)
            df_['gasPrice'] = df_['gasPrice'].apply(Decimal) if 'gasPrice' in df_.columns else df_['gasPrice_x'].apply(Decimal)

            df_['type_x'] = df_['type']
            df_ = df_[~df_['type_x'].isin([3, '3', '0x3'])]
            

            
            
            df_['tx_fee'] = df_.apply(calc_tx_fee, axis=1)                    
            df_['miner_revenue'] = df_.apply(calc_miner_revenue, axis=1)
            df_['burnt'] = df_['block_baseFeePerGas'] * df_['gasUsed']
            assert((df_['burnt']+df_['miner_revenue'] == df_['tx_fee']).all())
            
            df_['cumGasUsed'] = df_['gasUsed'].cumsum()
            # Cut the block if the gasUsed is more than 30m
            df_ = df_[df_['cumGasUsed'] <= int(mined_block['gasLimit'], 16)]
            
            if df_['miner_revenue'].sum() > max_miner_revenue: 
                
                max_miner_revenue = df_['miner_revenue'].sum()
                report = {
                        'block_number': block_number,
                        'stat_id': "permutations",
                        'transactionCount': len(df_),
                        'failedTransactionCount': None,
                        'totalGasUsed': df_['gasUsed'].sum(),
                        'totalBurnt': df_['burnt'].sum(),
                        'totalTxFee': df_['tx_fee'].sum(),
                        'totalMinerRevenue': df_['miner_revenue'].sum(),
                        
                    }
        
        reports.append(report)
            
        for stat_file in os.listdir(os.path.join(abs_path_to_postverifieds, block_number)):
            if stat_file.endswith('.csv') or stat_file.endswith('.csv.gz'):
                try:
                    stat_id = unique_name = stat_file.split('_')[-1].split('.')[0]
                    if str(block_number) in unique_name:
                        stat_id = unique_name = unique_name.replace(str(block_number), '')

                    df = pd.read_csv(os.path.join(abs_path_to_postverifieds, block_number, stat_file), compression='gzip')
                    transactionCount = len(df)
                    failedTransactionCount = df.gasUsed.isnull().sum()
                    df = df[df.gasUsed.notnull()]
                    
                    df_ = df_pool.merge(df, right_on='realHash', left_on='hash')
                    df_['effectiveGasPrice'] = df_['effectiveGasPrice'].apply(hex_to_decimal)
                    df_['gasUsed'] = df_['gasUsed'].apply(hex_to_decimal)
                    df_['block_baseFeePerGas'] = df_['block_baseFeePerGas'].apply(Decimal)
                    df_['maxPriorityFeePerGas'] = df_['maxPriorityFeePerGas_x'].apply(Decimal) if 'maxPriorityFeePerGas_x' in df_.columns else df_['maxPriorityFeePerGas'].apply(Decimal)
                    df_['maxFeePerGas'] = df_['maxFeePerGas'].apply(Decimal) if 'maxFeePerGas' in df_.columns else df_['maxFeePerGas_x'].apply(Decimal)
                    df_['gasPrice'] = df_['gasPrice'].apply(Decimal) if 'gasPrice' in df_.columns else df_['gasPrice_x'].apply(Decimal)

                    df_['tx_fee'] = df_.apply(calc_tx_fee, axis=1)                    
                    df_['miner_revenue'] = df_.apply(calc_miner_revenue, axis=1)
                    df_['burnt'] = df_['block_baseFeePerGas'] * df_['gasUsed']
                    assert((df_['burnt']+df_['miner_revenue'] == df_['tx_fee']).all())
                    
                    
                    report = {
                        'block_number': block_number,
                        'stat_id': stat_id,
                        'transactionCount': transactionCount,
                        'failedTransactionCount': failedTransactionCount,
                        'totalGasUsed': df_['gasUsed'].sum(),
                        'totalBurnt': df_['burnt'].sum(),
                        'totalTxFee': df_['tx_fee'].sum(),
                        'totalMinerRevenue': df_['miner_revenue'].sum(),
                        
                    }

                    reports.append(report)
                except Exception as e:
                    logging.error(f"Error in {stat_file}: {e}")
        
        logging.info(f"Block {block_number} is processed!, time: {time.time()-start_time:.2f}s")
        return reports
    except Exception as e:
        logging.error(f"Error in block {block_number}: {e}")
        logging.exception(e)
        return []


def main(
        abs_path_to_pools,
        abs_path_to_reports,
        abs_path_to_aggregates,
        abs_path_to_postverifieds
    ):    

    logging.debug(f"Generating report...")

    current_time = time.strftime("%Y%m%d_%H%M%S")
    report_path = os.path.join(abs_path_to_reports, f'report_{current_time}.csv')
    
    
    block_numbers = [bn for bn in os.listdir(abs_path_to_postverifieds) if bn.isdigit()]
# mp.cpu_count()
    batch_size = 500
    reports = []
    for i in range(0, len(block_numbers), batch_size):
        start_time = time.time()
        with mp.Pool(processes= mp.cpu_count()) as pool:
            results = pool.starmap(process_block, [(block_number, abs_path_to_pools, abs_path_to_aggregates, abs_path_to_postverifieds) for block_number in block_numbers[i:i+batch_size]])

        reports.extend([report for sublist in results for report in sublist])

        df = pd.DataFrame(reports)
        df.to_csv(report_path, index=False)
        logging.info(f'Partial report is generated at {report_path} for blocks {i} to {i+batch_size}!, time: {time.time()-start_time:.2f}s')

    logging.info(f'Final report is generated at {report_path}!')