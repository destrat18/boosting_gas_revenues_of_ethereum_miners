from web3 import Web3
import os, random, json
from src import db  


import logging
logger = logging.getLogger(__name__)


def decode_tx_input(tx):
    try:
        if not tx['is_smart_contract'] or not tx['is_verified']:
            return None, None
        
        ABI = None
        contract_json_path = os.path.join(db.CODE_DIR, f"{tx['to']}.json")
        with open(contract_json_path) as f:
            json_data =  json.loads(f.read())
            ABI = json_data['ABI']
            if ABI == "Contract source code not verified":
                return None, None
            if type(ABI) == str:
                ABI = json.loads(ABI)


        w3 = Web3()
        contract = w3.eth.contract(abi=ABI, address=Web3.to_checksum_address(tx['to']))


        func, params = contract.decode_function_input(tx['input'])
        return str(func).split(" ")[-1][:-1], params
    
    except Exception as e:
        logger.debug(f'{tx["hash"]}:{str(e)}')
    
    return None, None