import argparse
from src import eth
import logging, time
import pandas as pd
import threading, os, random
import concurrent.futures
from urllib.request import urlretrieve
from datetime import timedelta

def parse_log_file(log_file):
    try:
        data = {
            "block": [],
            "gap_value": [],
            "real_time": [],
            "user_time": [],
            "sys_time": [],
            "status": []
        }

        gap_value = None
        real_time = None
        user_time = None
        sys_time = None
        status = None


        with open(log_file, 'r') as file:
            lines = file.readlines()

        current_block = None
        for line in lines:
            if "solving:" in line:
                current_block = line.split(":")[1].strip()
            elif "Trying with gap value:" in line:
                gap_value = float(line.split(":")[1].strip())
            elif "real" in line:
                real_time = line.split("\t")[1].strip()
            elif "user" in line:
                user_time = line.split("\t")[1].strip()
            elif "sys" in line:
                sys_time = line.split("\t")[1].strip()
            elif "Execution completed successfully" in line:
                status = "success"
            elif "Completed and compressed block" in line:
                data["block"].append(current_block)
                data["gap_value"].append(gap_value)
                data["real_time"].append(real_time)
                data["user_time"].append(user_time)
                data["sys_time"].append(sys_time)
                data["status"].append(status)
                gap_value = None
                real_time = None
                user_time = None
                sys_time = None
                status = None
                
        return pd.DataFrame(data)


    except Exception as e:
        logging.error(f"Error processing log file {log_file}: {e}")
        logging.exception(e)
        return pd.DataFrame()

if __name__== "__main__":
    
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(
        prog='Mega Miners',
        description='Increase ethereum miners revenue'
        )

    parser.add_argument("--path", help="Path to the logs", type=str)
    parser.add_argument("--output", help="Path to the output", type=str)
    
    args = parser.parse_args()


    df_list = []
    log_files = sorted([os.path.join(args.path, log_file) for log_file in os.listdir(args.path) if log_file.endswith(".log")])

    with concurrent.futures.ProcessPoolExecutor() as executor:
        results = executor.map(parse_log_file, log_files)
    
    df_list.extend(results)
    
    pd.concat(df_list).to_csv(args.output, index=False)