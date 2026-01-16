import os
import pandas as pd

from src.analyze.main import add_tip_values

import logging
logger = logging.getLogger(__name__)

def is_stats_file(path):
    just_file_name = os.path.basename(path)
    return \
        just_file_name.startswith("aggregated_stats") and \
        (just_file_name.endswith(".csv") or just_file_name.endswith(".csv.gz")) and \
        os.path.isfile(path)


def get_stats_files(path_to_folder):
    return [os.path.join(path_to_folder, f) 
            for f in os.listdir(path_to_folder) 
            if is_stats_file(os.path.join(path_to_folder, f))]

def main(
        block_id,
        path_to_aggregate,
        path_to_pool_file):
    
    is_folder_given = os.path.isdir(path_to_aggregate)

    stats_files = []

    if is_folder_given:
        stats_files = get_stats_files(path_to_aggregate)
    else:
        if is_stats_file(path_to_aggregate):
            stats_files = [path_to_aggregate]

    for stats_file in stats_files:

        stats_aggregated = pd.read_csv(stats_file, compression='gzip', dtype='str')

        if 'tip' not in stats_aggregated.columns:
            stats_aggregated = add_tip_values(stats_aggregated, path_to_pool_file)

            stats_aggregated_name = f"aggregated_stats_{block_id}.csv.gz"
            stats_aggregated_path = os.path.join(path_to_aggregate, stats_aggregated_name)
            stats_aggregated.to_csv(stats_aggregated_path, index=False, compression='gzip' if stats_aggregated_name.endswith(".gz") else None)

