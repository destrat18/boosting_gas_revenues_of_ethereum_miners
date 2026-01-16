#!/usr/bin/env python

# this server is for debug purposes, it can emulate an RPC server with random delay 
# the server could be run as ./addserver.py --port 1234
# to request the server, you must submit a POST request to XXXX with the following JSON payload:
# {
#     "x": 1,
#     "y": 2
# }
# the server will return the sum of x and y with a random delay between 0 and 2 seconds
# response example:
# {
#     "ans": 3
# }

# the full curl command to request the server is:
# curl -X POST -H "Content-Type: application/json" -d '{"x": 5, "y": 3}' XXXX

import argparse
from flask import Flask, request, jsonify
import random
import time

app = Flask(__name__)

@app.route('/add', methods=['POST'])
def add():
    try:
        # Random delay between 0 and 2 seconds
        delay = random.uniform(0, 2)
        time.sleep(delay)
        
        data = request.get_json()
        x = data['x']
        y = data['y']
        result = {'ans': x + y}
        return jsonify(result)
    except Exception as e:
        return jsonify({'error': str(e)}), 400

def main():
    parser = argparse.ArgumentParser(description='Addition server with random delay')
    parser.add_argument('--port', type=int, default=5000, help='Port number to run the server on')
    args = parser.parse_args()
    
    # Running with threading enabled and debug mode disabled for better concurrent request handling
    app.run(host='localhost', 
            port=args.port, 
            debug=False,  # Disable debug mode
            threaded=True,  # Enable threading
            use_reloader=False)  # Disable reloader to avoid duplicate processes

if __name__ == '__main__':
    main()