from eth_account import Account
from eth_utils import to_hex
from web3 import Web3, HTTPProvider
import secrets
import requests

def get_blob(versioned_hash):
    try:
        url = f'XXXX{versioned_hash}'
        response = requests.get(url)
        res = response.json()
        blob = res["blob"]
        return blob

    except requests.exceptions.RequestException as e:
        raise Exception(f"Failed to get blob data: {str(e)}")

if __name__ == "__main__":
    w3 = Web3(HTTPProvider(f"XXXX"))

    private_key = "ac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
    acct = w3.eth.account.from_key('0x' + private_key)

    versioned_hash = '0x01926109d5b8367e0a68ff2f8cc6cfaadb3caa406108303bee18113d63878b6a'
    blob = get_blob(versioned_hash)
    
    tx = {
        "type": 3,
        "chainId": 1,
        "from": acct.address,
        "to": "0x0000000000000000000000000000000000000000",
        "value": 0,
        "maxFeePerGas": 10**12,
        "maxPriorityFeePerGas": 10**12,
        "maxFeePerBlobGas": to_hex(10**12),
        "nonce": w3.eth.get_transaction_count(acct.address),
        "blobVersionedHashes": [
            versioned_hash
            ], 
        "gas": 21000,
        "data": "0x",
        "accessList": [],
    }

    signed = acct.sign_transaction(tx, blobs=[blob["data"]])
    print(signed.raw_transaction)

    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    print(tx_hash)
    # tx_receipt = w3.eth.wait_for_transaction_receipt(tx_hash)
    # print(f"Tx receipt: {tx_receipt}")