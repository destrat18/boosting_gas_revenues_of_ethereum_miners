import asyncio
import aiohttp
from itertools import cycle
import random

class ServerManager:
    def __init__(self, ports):
        self.servers = [f'XXXX:{port}/add' for port in ports]
        
    def split_queries(self, queries):
        # Split queries into groups based on number of servers
        query_groups = [[] for _ in self.servers]
        for i, query in enumerate(queries):
            group_idx = i % len(self.servers)
            query_groups[group_idx].append(query)
        return query_groups

async def send_query(session, server_url, x, y):
    try:
        print(f"Sending query ({x}, {y}) to {server_url}")
        async with session.post(server_url, json={'x': x, 'y': y}) as response:
            if response.status == 200:
                result = await response.json()
                print(f"Success for ({x}, {y}): {result}")
                return result
            else:
                error_text = await response.text()
                print(f"Error for ({x}, {y}): Status {response.status}, Response: {error_text}")
                return None
    except Exception as e:
        print(f"Exception for ({x}, {y}): {type(e).__name__}: {str(e)}")
        return None

async def process_server_queries(session, server_url, queries):
    results = []
    for x, y in queries:
        # Wait 200ms between queries
        await asyncio.sleep(0.2)
        result = await send_query(session, server_url, x, y)
        results.append(result)
    return results

async def process_all_queries(ports, queries):
    server_manager = ServerManager(ports)
    query_groups = server_manager.split_queries(queries)
    
    async with aiohttp.ClientSession() as session:
        all_results = []
        server_tasks = []
        
        # Process each server's queries separately
        for server_url, server_queries in zip(server_manager.servers, query_groups):
            server_tasks.append(process_server_queries(session, server_url, server_queries))
            
        # Wait for all servers to complete
        server_results = await asyncio.gather(*server_tasks)
        
        # Merge results back in original order
        for i in range(len(queries)):
            group_idx = i % len(ports)
            query_idx = i // len(ports)
            if query_idx < len(query_groups[group_idx]):
                all_results.append(server_results[group_idx][query_idx])
            
        print("\nFinal Results:")
        for (x, y), result in zip(queries, all_results):
            print(f"Query ({x}, {y}): {result}")

def main():
    queries = [
        (1, 2), (3, 4), (5, 6),
        (7, 8), (9, 10),
        (11, 12), (13, 14)
    ]
    
    ports = [5000, 5001]
    
    asyncio.run(process_all_queries(ports, queries))

if __name__ == "__main__":
    main()