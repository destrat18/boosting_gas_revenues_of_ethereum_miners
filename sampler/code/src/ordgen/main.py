from .generate_orders import *
from src.util import hex_to_decimal, decimal_to_hex
import sys
from decimal import Decimal

def main(paht_to_pool_file, block_id, output_orders_folder, generate_n_orders):

    n_queries = generate_n_orders

    # count number of files in the output folder
    n_files_exists = len([f for f in os.listdir(output_orders_folder) if os.path.isfile(os.path.join(output_orders_folder, f)) and f.endswith('.csv')])

    df_tx = pd.read_csv(paht_to_pool_file, compression='gzip', dtype=str)
    
    df_tx['is_valid'] = df_tx['is_valid'].apply(bool)
    df_tx['from_nonce'] = df_tx['from_nonce'].apply(Decimal)
    df_tx['nonce'] = df_tx['nonce'].apply(Decimal)
    

    df_tx = df_tx[df_tx['is_valid']]
    df_tx = df_tx[df_tx['from_nonce']+1<=df_tx['nonce']]


    for order_name, orders in generate_orders_for_pool_2(
            df_tx,
            block_id,
            n_queries
        ):

        pd.DataFrame({'block_number': block_id, "order": orders}).to_csv(
            os.path.join(output_orders_folder, f"{order_name}.csv.gz"),
            index=False,
            compression='gzip'
        )
        n_files_exists += 1


