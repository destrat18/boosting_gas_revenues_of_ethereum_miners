import networkx as nx
import time
import pandas as pd
from pandarallel import pandarallel


import logging
logger = logging.getLogger(__name__)

# Get cc types
def is_g_a_component_is_external_account(nodes, smart_contract_list, df_tx):
    for node in nodes:
        if node in smart_contract_list:
            return False
    return True

def is_g_a_one_smart_contract(nodes, smart_contract_list, df_tx):
    sc = []
    for node in nodes:
        if node in smart_contract_list:
            sc.append(node)
    if len(sc) != 1:
        return False
    sc = sc[0]
    return set(df_tx[df_tx.to == sc]['from']) == set(nodes)-set([sc])

def get_g_a_component_type(nodes, smart_contract_list, df_tx):
    if is_g_a_component_is_external_account(nodes, smart_contract_list, df_tx):
        return 'external_accounts'
    elif is_g_a_one_smart_contract(nodes, smart_contract_list, df_tx):
        return 'smart_contract'
    else:
        return 'mixed'

# Generate account graph based on transactions(df_tx)
def get_g_a_digraph(df_tx):
    g_a = nx.DiGraph()

    # add nodes
    for index, row in df_tx.iterrows():
        if row['to'] not in g_a.nodes:
            g_a.add_node(row['to'], smart_contract=row['is_smart_contract'])
        
        if row['from'] not in g_a.nodes:
            g_a.add_node(row['from'], smart_contract=False)

    # add edges
    for index, row in df_tx.iterrows():
        g_a.add_edge(row['from'], str(row['to']))
    
    return g_a

# return g_a but graph is allowed to have multi edges
def get_g_a_multi_digraph(df_tx):
    g_a_multi = nx.MultiDiGraph()

    # add nodes
    for index, row in df_tx.iterrows():
        if row['to'] not in g_a_multi.nodes:
            g_a_multi.add_node(row['to'], smart_contract=row['is_smart_contract'])
        
        if row['from'] not in g_a_multi.nodes:
            g_a_multi.add_node(row['from'], smart_contract=False)

    # add edges
    for index, row in df_tx.iterrows():
        
        g_a_multi.add_edge(str(row['from']), str(row['to']), hash=row['hash'], nonce=row['nonce'])

    return g_a_multi

# create components based on graph and transactions
def get_g_a_components(df_tx, g_a):
    
    # create list of smart-contracts
    smart_contract_list = list(df_tx[df_tx.is_smart_contract==True]['to'].unique())
    
    # decompose components
    g_a_simple = get_g_a_digraph(df_tx)
    df_g_a_c = pd.DataFrame({'nodes': list(nx.weakly_connected_components(g_a_simple))})

    # Add some statistics for componenets
    df_g_a_c.nodes = df_g_a_c.nodes.parallel_apply(list)
    df_g_a_c['n_nodes'] = df_g_a_c.nodes.parallel_apply(len)
    df_g_a_c['n_sc'] = df_g_a_c.nodes.parallel_apply(lambda nodes: len([n for n in nodes if n in smart_contract_list]))
    df_g_a_c['n_edges'] = df_g_a_c.nodes.parallel_apply(lambda nodes: len(g_a.subgraph(nodes).edges))
    # df_g_a_c['max_in_degree'] = df_g_a_c.nodes.parallel_apply(lambda nodes: max([g_a.in_degree(n) for n in nodes]))
    

    # # add statistics for cycles
    df_g_a_c['cycles'] = df_g_a_c.nodes.parallel_apply(lambda nodes: list(nx.simple_cycles(g_a.subgraph(nodes))))
    df_g_a_c['n_cycles'] = df_g_a_c.cycles.parallel_apply(lambda x: len([l for l in x if len(l)>1]))
    df_g_a_c['n_loops'] = df_g_a_c.cycles.parallel_apply(lambda x: len([l for l in x if len(l)==1]))

    # # Find type of component
    df_g_a_c['type'] = df_g_a_c.nodes.parallel_apply(lambda x: get_g_a_component_type(x, smart_contract_list, df_tx))


    df_g_a_c = df_g_a_c.sort_values(['n_nodes', 'n_sc'])
    return df_g_a_c

# Find dependencies for external account components
def add_external_account_dependencies(df_tx, g_t, g_a_only_acc):
    for node in g_a_only_acc.nodes:
        for succ_1 in g_a_only_acc.successors(node):

            # two nodes can have many edges, so we need consider and iterate through each of them by dict
            edges_1 = g_a_only_acc.get_edge_data(node, succ_1)

            for id_1, edge_data_1 in edges_1.items():

                # get transaction data of tx_1 from node to successor (outcoming transactions)
                hash_1 = edge_data_1["hash"]
                nonce_1 = edge_data_1["nonce"]

                # check nonce of tx_1 with nonces of all other successors
                # note: we can brute force, because outdegree in G_A is small (max 4)
                for succ_2 in g_a_only_acc.successors(node):

                    edges_2 = g_a_only_acc.get_edge_data(node, succ_2)

                    for id_2, edge_data_2 in edges_2.items():
                        hash_2 = edge_data_2["hash"]
                        nonce_2 = edge_data_2["nonce"]

                        if hash_1 != hash_2 :
                            
                            # add conflict edge
                            if nonce_1 == nonce_2:
                                g_t.add_edge(hash_1, hash_2, type="conflict")

                            # add dependency edge
                            if nonce_1 < nonce_2:
                                g_t.add_edge(hash_1, hash_2, type="dependency")

                # add interference edge
                # connect each outcoming transaction with all incoming transactions (predecessors)
                for pred in g_a_only_acc.predecessors(node):

                    edges_3 = g_a_only_acc.get_edge_data(pred, node)
                    for id_3, edge_data_3 in edges_3.items():

                        hash_3 = edge_data_3["hash"]
                        g_t.add_edge(hash_1, hash_3, type="interference")


def get_g_t(df_tx, g_a, df_g_a_c):
    
    
    # Create graph in which each node is a transaction and each edge shows a dependency
    g_t = nx.Graph()
    for index, row in df_tx.iterrows():
        g_t.add_node(row['hash'], nonce=row['nonce'])

    ### For external accounts ###

    # Create list of all external accounts nodes
    external_account_components_nodes = []
    for nodes in df_g_a_c[df_g_a_c['type']=='external_accounts']['nodes']:
        external_account_components_nodes.extend(nodes)

    add_external_account_dependencies(
        df_tx,
        g_t,
        g_a.subgraph(external_account_components_nodes)
    )

    # For ERC
    
    # For smart_contract
    return g_t, nx.to_pandas_edgelist(g_t)

# create components based on graph and transactions for Graph G_T
def get_g_t_components(df_g_t, g_t):

    df_g_t_c = pd.DataFrame({'nodes': list(nx.connected_components(g_t))})

    # Add some statistics for componenets
    df_g_t_c.nodes = df_g_t_c.nodes.parallel_apply(list)
    df_g_t_c['n_nodes'] = df_g_t_c.nodes.parallel_apply(len)
    df_g_t_c['n_edges'] = df_g_t_c.nodes.parallel_apply(lambda nodes: len(g_t.subgraph(nodes).edges))
    df_g_t_c['max_degree'] = df_g_t_c.nodes.parallel_apply(lambda nodes: max([g_t.degree(n) for n in nodes]))


    # # # add statistics for cycles
    df_g_t_c['cycles'] = df_g_t_c.nodes.parallel_apply(lambda nodes: list(nx.cycle_basis(g_t.subgraph(nodes))))
    df_g_t_c['n_cycles'] = df_g_t_c.cycles.parallel_apply(lambda x: len([l for l in x if len(l)>1]))
    df_g_t_c['n_loops'] = df_g_t_c.cycles.parallel_apply(lambda x: len([l for l in x if len(l)==1]))

    # Find type of component
    # df_g_t_c = df_g_t_c.drop('cycles', axis=1)
    df_g_t_c = df_g_t_c.sort_values(['n_edges'])
    return df_g_t_c