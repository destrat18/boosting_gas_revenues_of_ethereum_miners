import networkx as nx
import matplotlib.pyplot as plt
import pandas as pd
import sys
import os

def main(input_file_full_path, output_file_full_path):
    try:
        # Read the CSV file
        df = pd.read_csv(input_file_full_path)

        # Create a new graph
        G = nx.Graph()

        # Add edges from the CSV
        for _, row in df.iterrows():
            G.add_edge(row['tx_hash_1'], row['tx_hash_2'])

        # build interesting_hashes
        interesting_hashes = set()
        for _, row in df.iterrows():
            if str(row['tx1_interesting']) == '1':
                interesting_hashes.add(row['tx_hash_1'])
            if str(row['tx2_interesting']) == '1':
                interesting_hashes.add(row['tx_hash_2'])

        # Calculate the maximum degree
        max_degree = max(dict(G.degree()).values())

        # Set up the plot
        plt.figure(figsize=(15, 10))

        # Prepare node colors
        node_colors = ['#E6E6FA' if node in interesting_hashes else 'lightblue' for node in G.nodes()]

        # Draw the graph
        pos = nx.spring_layout(G, k=1, iterations=50)
        nx.draw(G, pos, 
                node_color=node_colors,
                node_size=500,
                with_labels=True,
                labels={node: node[:8] + '...' for node in G.nodes()},  # Show only first 8 chars of hash
                font_size=8,
                edge_color='gray')

        # Add title with max degree information
        plt.title(f'Transaction Graph (Maximum Degree: {max_degree})', pad=20)

        # Add legend
        from matplotlib.patches import Patch
        legend_elements = [
            Patch(facecolor='#E6E6FA', label='Interesting Transactions'),
            Patch(facecolor='lightblue', label='Regular Transactions')
        ]
        plt.legend(handles=legend_elements, loc='upper right')

        # Save the plot
        plt.savefig(output_file_full_path, bbox_inches='tight', dpi=300)
        plt.close()
        
        print(f"Graph has been saved as {output_file_full_path}")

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