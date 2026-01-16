import subprocess
from threading import Thread
import socket
from contextlib import closing
import requests
import subprocess
import socket
import time
import json


def find_free_port():
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
        s.bind(('', 0))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return s.getsockname()[1]

signer_code = """
const http = require('http');
const { Transaction, addr } = require('micro-eth-signer');

const port = REPLACE_ME;

// Create hash function based on method
function sign(input_data) {
    if (input_data['type'] == 'eip4844') {
        blobVersionedHashesList = []
        for (let hash of input_data['blobVersionedHashes']) {
            blobVersionedHashesList.push(hash);
        }
        const raw_data = {
            type: 'eip4844',
            nonce: BigInt(input_data['nonce']),
            maxPriorityFeePerGas: BigInt(input_data['maxPriorityFeePerGas']),
            maxFeePerGas: BigInt(input_data['maxFeePerGas']),
            gasLimit: BigInt(input_data['gasLimit']),
            value: BigInt(input_data['value']),
            data: input_data['data'],
            to: input_data['to'],
            chainId: BigInt(input_data['chainId']),
            accessList: [],
            maxFeePerBlobGas: BigInt(input_data['maxFeePerBlobGas']),
            blobVersionedHashes: blobVersionedHashesList,
        }

        console.log(raw_data);
        const tx = Transaction.prepare(raw_data);
        console.log(tx);
        const random = addr.random(); 
        const signedTx = tx.signBy(random.privateKey);
        return signedTx.toHex();
    } else {
        throw new Error('Unsupported type');
    }

}
const server = http.createServer((req, res) => {
    // Only accept POST requests
    if (req.method !== 'POST') {
        res.writeHead(405, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'Method not allowed' }));
        return;
    }

    let body = '';

    req.on('data', chunk => {
        body += chunk.toString();
    });

    req.on('end', () => {
        try {
            const requestData = JSON.parse(body);
            const tx_hash = sign(requestData);

            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ 'tx_hash': tx_hash }));
            

        } catch (error) {
            res.writeHead(400, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ error: error.message }));
        }
    });
});
server.listen(port, 'localhost', () => {});"""


class SignerThread(Thread):
    def __init__(self):
        super().__init__()
        self.port = find_free_port()
        self.local_web3_url = f"XXXX:{self.port}"
        self.process = None
        self.code = signer_code.replace("REPLACE_ME", str(self.port))

    def run(self):
        # first, write the code to a tmp file
        with open("signer_tmp.js", "w") as f:
            f.write(self.code)
            
        command = (
            f'node signer_tmp.js'
        )
        self.process = subprocess.Popen(command, shell=True, stdout=subprocess.DEVNULL)
        self.process.wait()

    def stop(self):
        if self.process:
            self.process.terminate()
            self.process.wait()

    def get_port(self):
        return self.port




def check_hex_string(s):
    return isinstance(s, str) and s.startswith("0x") and all(c in "0123456789abcdef" for c in s[2:])


def eip4844_to_signed_hash(
        type: str, 
        nonce: str,
        maxPriorityFeePerGas: str, 
        maxFeePerGas: str,
        gasLimit: str,
        value: str,
        data: str,
        to: str,
        chainId: str,
        accessList: list[str],
        maxFeePerBlobGas: str,
        blobVersionedHashes: list[str], 

        signing_port: int = 0
): 
    check_hex_string(type)
    check_hex_string(nonce)
    check_hex_string(maxPriorityFeePerGas)
    check_hex_string(maxFeePerGas)
    check_hex_string(gasLimit)
    check_hex_string(value)
    check_hex_string(data)
    check_hex_string(to)
    check_hex_string(chainId)
    for s in accessList:
        check_hex_string(s)
    check_hex_string(maxFeePerBlobGas)
    for s in blobVersionedHashes:
        check_hex_string(s)


    # create a data 
    
    payload = {
        "type": type,
        "nonce": nonce,
        "maxPriorityFeePerGas": maxPriorityFeePerGas,
        "maxFeePerGas": maxFeePerGas,
        "gasLimit": gasLimit,
        "value": value,
        "data": data,
        "to": to,
        "chainId": chainId,
        "accessList": accessList,
        "maxFeePerBlobGas": maxFeePerBlobGas,
        "blobVersionedHashes": blobVersionedHashes
    }
    
    # send http request to the signer
    # help here
    try:
        response = requests.post(
            f"XXXX:{signing_port}", 
            json=payload,  # requests will handle the JSON encoding
            headers={'Content-Type': 'application/json'}
        )
        response.raise_for_status()
        result = response.json()
        return result['tx_hash']
    except requests.exceptions.RequestException as e:
        raise Exception(f"Failed to get signature: {str(e)}")

    return 0


if __name__ == "__main__":

    # first install the signer
    cmd = "npm i micro-eth-signer -g"
    subprocess.run(cmd, shell=True)

    thread = SignerThread()
    thread.start()
    port = thread.get_port()
    # wait for the server to start
    time.sleep(1)

    
    hash = eip4844_to_signed_hash(
        type = 'eip4844',
        nonce = '0x0',
        maxPriorityFeePerGas = '0x12a05f200f',
        maxFeePerGas = '0x12a05f200f',
        gasLimit = '0x33450f',
        value = '0xbc614e',
        data = '0x',
        to = '0xffb38a7a99e3e2335be83fc74b7faa19d5531243',
        chainId = '0x1',
        accessList = [],
        maxFeePerBlobGas = '0xb2d05e00ffff',
        blobVersionedHashes = [
            '0x01b0a4cdd5f55589f5c5b4d46c76704bb6ce95c0a8c09f77f197a57808dded28',
        ], 
        signing_port=port
    )

    
    print(hash)

    thread.stop()
    thread.join()