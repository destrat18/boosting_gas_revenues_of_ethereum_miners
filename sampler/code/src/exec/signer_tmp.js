
const http = require('http');
const { Transaction, addr } = require('micro-eth-signer');

const port = 58540;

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
server.listen(port, 'localhost', () => {});