// addserver.js
const http = require('http');
const fs = require('fs');
const crypto = require('crypto');
const path = require('path');

const port = process.argv[2] || 5000;

// Ensure /tmp/res directory exists
const resultDir = '/tmp/res';
if (!fs.existsSync(resultDir)){
    fs.mkdirSync(resultDir, { recursive: true });
}

const server = http.createServer((req, res) => {
    if (req.method === 'POST' && req.url === '/add') {
        let body = '';
        
        req.on('data', chunk => {
            body += chunk.toString();
        });

        req.on('end', () => {
            try {
                const data = JSON.parse(body);
                const { x, y, id } = data;

                if (x === undefined || y === undefined) {
                    res.writeHead(400, { 'Content-Type': 'application/json' });
                    res.end(JSON.stringify({ error: 'Missing x or y parameters' }));
                    return;
                }

                const result = { ans: x + y };
                
                // Generate random ID if not provided
                const resultId = id || crypto.randomBytes(32).toString('hex');
                
                // Save result to file
                const filePath = path.join(resultDir, resultId);
                fs.writeFileSync(filePath, JSON.stringify(result));

                // Random delay between 0 and 2 seconds
                const delay = Math.random() * 20;

                setTimeout(() => {
                    res.writeHead(200, { 'Content-Type': 'application/json' });
                    result.id = resultId;
                    res.end(JSON.stringify(result));
                }, delay);

            } catch (e) {
                res.writeHead(400, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ error: 'Invalid JSON' }));
            }
        });
    } else {
        res.writeHead(404, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'Not found' }));
    }
});

server.listen(port, 'localhost', () => {
    console.log(`Server running on XXXX:${port}`);
});
