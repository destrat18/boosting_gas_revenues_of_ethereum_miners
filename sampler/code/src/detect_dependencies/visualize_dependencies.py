import networkx as nx
import matplotlib.pyplot as plt
import pandas as pd
import sys
import os

exclude_addresses = [
    '0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2', # WETH
    '0x3fc91a3afd70395cd496c647d5a6cc9d4b2b7fad' # idk but creates a lot of dependencies
]

def main(input_file_full_path, output_file_full_path):
    return
    try:
        # Read the CSV file
        df = pd.read_csv(input_file_full_path)
        # if empty, return 
        if len(df) == 0:
            return

        # Create two graphs - one for regular edges and one for excluded
        G = nx.Graph()
        G_excluded = nx.Graph()

        # First collect all nodes
        all_nodes = set()
        for _, row in df.iterrows():
            all_nodes.add(row['tx_hash_1'])
            all_nodes.add(row['tx_hash_2'])

        # Add all nodes to both graphs
        G.add_nodes_from(all_nodes)
        G_excluded.add_nodes_from(all_nodes)

        # Add edges from the CSV
        for _, row in df.iterrows():
            common_contract_addresses_called = row['data'].split(';')
            if all(address in exclude_addresses for address in common_contract_addresses_called):
                G_excluded.add_edge(row['tx_hash_1'], row['tx_hash_2'])
            else:
                G.add_edge(row['tx_hash_1'], row['tx_hash_2'])

        # build interesting_hashes
        interesting_hashes = set()
        for _, row in df.iterrows():
            if str(row['tx1_interesting']) == '1':
                interesting_hashes.add(row['tx_hash_1'])
            if str(row['tx2_interesting']) == '1':
                interesting_hashes.add(row['tx_hash_2'])

        # Calculate the maximum degree using only regular edges
        max_degree = max(dict(G.degree()).values())

        # Set up the plot
        plt.figure(figsize=(15, 10))

        # Get connected components from combined graphs
        combined_graph = nx.compose(G, G_excluded)
        connected_components = list(nx.connected_components(combined_graph))
        
        # Calculate layout for each component separately
        pos = {}
        x_offset = 0
        y_offset = 0
        max_width = 4  # Maximum number of components in a row
        
        for i, component in enumerate(connected_components):
            # Create subgraph for the component
            subgraph = combined_graph.subgraph(component)
            
            # Calculate position for this component
            component_pos = nx.spring_layout(subgraph, k=1, iterations=50)
            
            # Normalize and shift the positions
            x_values = [coord[0] for coord in component_pos.values()]
            y_values = [coord[1] for coord in component_pos.values()]
            x_min, x_max = min(x_values), max(x_values)
            y_min, y_max = min(y_values), max(y_values)
            width = x_max - x_min
            height = y_max - y_min
            
            # Apply offset
            for node in component_pos:
                x = component_pos[node][0]
                y = component_pos[node][1]
                pos[node] = (x + x_offset, y + y_offset)
            
            # Update offset for next component
            x_offset += width + 2  # Add spacing between components
            
            # Move to next row if we've placed max_width components
            if (i + 1) % max_width == 0:
                x_offset = 0
                y_offset -= height - 2  # Move down and add spacing

        # Draw regular edges
        nx.draw(G, pos,
                node_color=['#E6E6FA' if node in interesting_hashes else 'lightblue' for node in G.nodes()],
                node_size=500,
                with_labels=True,
                labels={node: node[:8] + '...' for node in G.nodes()},
                font_size=8,
                edge_color='gray')

        # Draw excluded edges with dashed lines
        nx.draw_networkx_edges(G_excluded, pos, 
                             edge_color='gray',
                             style='dashed')

        # Add title with max degree and component information
        title = f'Transaction Graph\nMaximum Degree (excluding filtered edges): {max_degree}\n'
        title += f'Number of Connected Components: {len(connected_components)}\n\n'
        title += 'Excluded addresses:\n'
        for addr in exclude_addresses:
            title += f'{addr}\n'
            
        plt.title(title, pad=20)

        # Add legend
        from matplotlib.patches import Patch
        from matplotlib.lines import Line2D
        legend_elements = [
            Patch(facecolor='#E6E6FA', label='Interesting Transactions'),
            Patch(facecolor='lightblue', label='Regular Transactions'),
            Line2D([0], [0], color='gray', linestyle='--', label='Edges with excluded addresses only')
        ]
        plt.legend(handles=legend_elements, loc='upper right')

        # Save the plot
        plt.savefig(output_file_full_path, bbox_inches='tight', dpi=300)
        plt.close()
        
        print(f"Graph has been saved as {output_file_full_path}")
        print(f"Number of connected components: {len(connected_components)}")

    except FileNotFoundError:
        print(f"Error: File '{input_file_full_path}' not found")
        sys.exit(1)
    except Exception as e:
        print(f"An error occurred: {str(e)}")
        sys.exit(1)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        print("Usage: python script.py <input_csv_filename> <output_image_filename>")
        print("Example: python script.py data.csv graph.png")
        sys.exit(1)

    input_file = sys.argv[1]
    output_file = sys.argv[2]

    # resolve the full path
    input_file_full_path = os.path.join(os.getcwd(), input_file)
    output_file_full_path = os.path.join(os.getcwd(), output_file)

    main(input_file_full_path, output_file_full_path)