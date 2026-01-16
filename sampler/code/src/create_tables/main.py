# TODO: what happens if not all txs present in the blocks
# add an option for absence of a tx 

import pandas as pd
import os
from copy import copy
from itertools import permutations
import uuid

# for inference part
import numpy as np
from sklearn.tree import DecisionTreeClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, classification_report
from sklearn.preprocessing import LabelEncoder
from collections import defaultdict

import logging
logger = logging.getLogger(__name__)

def get_uuid():
    return str(uuid.uuid4()).split('-')[0]

def format_suborder(suborder, main_tx):
    """useful for printing table row"""
    return [tx[:8] + "..." if tx != main_tx else f"[{tx[:6] + '...'}]" for tx in suborder]


def pretty_print_table(table):
    """pretty print the table. The table has 4 columns: 
    1. the main tx
    2. the suborder
    3. the order id
    4. the gasUsed
    """
    print(" order | neighbours | gasUsed ")
    for row in table:
        print(f"{row[2][:4]}... | {' '.join(format_suborder(row[1], row[0]))} | {row[3]}")



def find_ambiguous_rows(sorted_table):
    """Find rows where same transaction ordering leads to different gas usage.
    
    Args:
        sorted_table: List of tuples (main_tx, suborder, order_id, gas_used)
    
    Returns:
        List of tuples (order_id, gas_used) representing ambiguous rows
    """
    row_to_score = defaultdict(set)  # maps row to the set of Y values
    for row in sorted_table:
        row_str = ";".join(row[1])
        row_to_score[row_str].add(row[3])
    
    ambiguous_rows = set()
    for row in sorted_table:
        row_str = ";".join(row[1])
        if len(row_to_score[row_str]) > 1:
            ambiguous_rows.add((row[2], row[3]))
            
    return list(ambiguous_rows)

# THIS FUNCTION IS OBSOLETE, DON'T USE IT
def create_position_features_3(tx, X, MainXPos, max_len, important_txs=None):
    """
    the full positional encoding: we have choose(n, 2) features where n is the number of columns + set encoding of the MainXPos 
    if important_txs is not None, then we will only consider the important txs in the row and discard the rest
    Returns:
        features: numpy array of features
        unique_strings: list of unique strings
        feature_to_pair: list where index i contains tuple (string1, string2) corresponding to feature i
    """
    return

    max_len = len(X[0]) 

    if important_txs is not None:
        unique_strings = important_txs
    else:
        unique_strings = list(set([item for seq in X for item in seq]))
    string_to_idx = {s: i for i, s in enumerate(unique_strings)}
    
    n_samples = len(X)
    n_strings = len(unique_strings)
    n_pair_features = (n_strings * (n_strings - 1)) // 2
    features = np.zeros((n_samples, n_pair_features + max_len))
    
    # Create mapping from feature index to string pairs
    feature_to_pair = []
    for idx1 in range(n_strings):
        for idx2 in range(idx1 + 1, n_strings):
            feature_to_pair.append((unique_strings[idx1], unique_strings[idx2]))
    
    # Fill in pairwise features
    for i, (seq, pos) in enumerate(zip(X, MainXPos)):
        if important_txs is not None:
            seq = [tx for tx in seq if tx in important_txs]
        
        for feature_idx, (string1, string2) in enumerate(feature_to_pair):
            if string1 in seq and string2 in seq:
                pos1 = seq.index(string1)
                pos2 = seq.index(string2)
                if pos1 < pos2:
                    features[i, feature_idx] = 1
                elif pos2 < pos1:
                    features[i, feature_idx] = -1
        
        # Add position encoding
        features[i, n_pair_features + pos] = 1

    # add position indices to feature_to_pair
    for i in range(max_len):
        feature_to_pair.append((f"MainXPos{i}", f"MainXPos{i}"))
    
    return features, feature_to_pair


def create_position_features_2(X, mainTx, neighborhood): # todo: remove max_len
    if len(X) == 0:
        return np.zeros((0, 0)), []
    
    # compute mainXPos
    MainXPos = []
    for row in X:
        MainXPos.append(row.index(mainTx))
        if mainTx not in row:
            raise ValueError(f"Main tx {mainTx} not found in row {row}")

    unique_strings = list(set(neighborhood))
    # remove the main tx from the unique strings
    main_tx = X[0][MainXPos[0]]
    unique_strings.append(main_tx)

    string_to_idx = {s: i for i, s in enumerate(unique_strings)}
    
    # Initialize feature matrix
    n_samples = len(X)
    
    # n_features = len(unique_strings) 
    n_features = len(unique_strings)

    features = np.zeros((n_samples, n_features))
    
    # Fill in features
    for i, (seq, pos) in enumerate(zip(X, MainXPos)):
        for j, string in enumerate(seq):
            if j < pos:  # string appears before MainXPos
                features[i, string_to_idx[string]] = 1
            elif j > pos:  # string appears after MainXPos
                features[i, string_to_idx[string]] = -1
            else: 
                features[i, string_to_idx[string]] = 2 # encoding for the main tx
            # if j > pos, feature remains 0
    
    return features, unique_strings


def stratified_split(X, y, test_size=0.2):
    # Create label-based indices
    label_indices = defaultdict(list)
    for i, label in enumerate(y):
        label_indices[label].append(i)
    
    train_indices = []
    test_indices = []
    
    # Split each label's indices
    for label, indices in label_indices.items():
        n_test = max(1, int(len(indices) * test_size))
        
        # Randomly shuffle indices for this label
        np.random.shuffle(indices)
        
        # Split indices
        test_indices.extend(indices[:n_test])
        train_indices.extend(indices[n_test:])
    
    return train_indices, test_indices



def train_and_evaluate(
        block_id,
        X, 
        mainTx,
        neighborhood,
        Y, 
        position_features, 
        keyword="", 
        verbosity=2):
    
    # Create features
    features, feature_names = position_features(X, mainTx, neighborhood)
    
    # Convert Y to numeric labels
    le = LabelEncoder()
    y_encoded = le.fit_transform(Y)
    
    # Custom stratified split
    train_idx, test_idx = stratified_split(features, y_encoded, test_size=0.2)
    
    # Split the data
    X_train = features[train_idx]
    X_test = features[test_idx]
    y_train = y_encoded[train_idx]
    y_test = y_encoded[test_idx]
    
    # Train model
    clf = DecisionTreeClassifier(random_state=42)
    clf.fit(X_train, y_train)
    
    # Evaluate
    train_accuracy = clf.score(X_train, y_train)
    test_accuracy = clf.score(X_test, y_test)
    
    if train_accuracy < 0.8:
        logger.warning(f"block_id: {block_id} training-accuracy-{keyword}: {train_accuracy:.4f} tx: {mainTx}")
    else: 
        logger.info(f"block_id: {block_id} training-accuracy-{keyword}: {train_accuracy:.4f} tx: {mainTx}")
    if test_accuracy < 0.8:
        logger.warning(f"block_id: {block_id} testing-accuracy-{keyword}: {test_accuracy:.4f} tx: {mainTx}")
    else: 
        logger.info(f"block_id: {block_id} testing-accuracy-{keyword}: {test_accuracy:.4f} tx: {mainTx}")

    if verbosity >= 1:
        print("Number of labels:", len(np.unique(y_encoded)))

    if verbosity >= 3:
        print("\nLabel distribution:")
        print("Training set:")

        for label in np.unique(y_encoded):
            count = np.sum(y_train == label)
            print(f"Label {le.inverse_transform([label])[0]}: {count}")
    
        print("\nTesting set:")
        for label in np.unique(y_encoded):
            count = np.sum(y_test == label)
            print(f"Label {le.inverse_transform([label])[0]}: {count}")
    
    importance_scores = clf.feature_importances_
    if verbosity >= 1:
        print(f"Number of columns: {len(importance_scores)}")

    # find features with positive importance
    positive_importance = np.where(importance_scores > 0)[0]
    important_features_txs = set()
    for idx in positive_importance:
        important_features_txs.add(feature_names[idx])

    if verbosity >= 2:
        print(f"Number of features with positive importance: {len(positive_importance)}")

        # print the names of the features with positive importance
        print("\nFeatures with positive importance:")
        for idx in positive_importance:
            print(f"Feature {idx}: {feature_names[idx]}")

    if verbosity >= 4:
        print("\nTop 10 Important Features:")
        sorted_importance = sorted(enumerate(importance_scores), key=lambda x: x[1], reverse=True)[:10]
        for feature, importance in sorted_importance:
            print(f"Feature {feature}: {importance:.4f}")
    
    answer = {
        "clf": clf,
        "le": le,
        "important_features_txs": important_features_txs,
        "train_accuracy": train_accuracy,
        "test_accuracy": test_accuracy,
    }
    return answer


def main(
        block_id,
        full_path_to_pool_file,
        full_path_to_orders,
        full_path_to_aggregate_folder,
        graph_csv,
        paths_to_orders, 
        full_path_to_tables):
    
    # reading csv files
    try: 
        graph_df = pd.read_csv(graph_csv, compression='gzip' if graph_csv.endswith('.gz') else None)
        # if pandas.errors.EmptyDataError, create an empty table 
    except pd.errors.EmptyDataError:
        logger.error("Empty graph csv file for block_id: " + str(block_id))
        graph_df = pd.DataFrame(columns=['tx_hash_1', 'tx_hash_2', 'dep', 'tx1_interesting', 'tx2_interesting', 'data'])

    pool_df = pd.read_csv(full_path_to_pool_file, compression='gzip' if full_path_to_pool_file.endswith('.gz') else None)

    
    aggregated_stats_df_path = os.path.join(full_path_to_aggregate_folder, f"tx_pool_{block_id}", f"aggregated_stats_{block_id}.csv")
    aggregated_stats_df_path_gz = os.path.join(full_path_to_aggregate_folder, f"tx_pool_{block_id}", f"aggregated_stats_{block_id}.csv.gz")

    if os.path.exists(aggregated_stats_df_path):
        aggregated_stats_df = pd.read_csv(aggregated_stats_df_path)
    elif os.path.exists(aggregated_stats_df_path_gz):
        aggregated_stats_df = pd.read_csv(aggregated_stats_df_path_gz, compression='gzip')
    else:
        raise FileNotFoundError(f"File not found: {aggregated_stats_df_path}")

    # aggregated_stats_df = pd.read_csv(os.path.join(full_path_to_aggregate_folder, f"tx_pool_{block_id}", f"aggregated_stats_{block_id}.csv.gz"))
    
    
    orderid_to_df = dict()
    for file in paths_to_orders:
        if file.endswith('.csv') or file.endswith('csv.gz'):
            order_df = pd.read_csv(os.path.join(full_path_to_orders, file), compression='gzip' if file.endswith('.gz') else None)
            order_id = file.split('_')[-1].split('.')[0]
            orderid_to_df[order_id] = order_df

    # the new csv table file path 
    table_file = os.path.join(full_path_to_tables, f"table_{block_id}.csv.gz")
    table_to_write_data = []

    # data preparation
    order_hash_to_gas_used = dict() 
    for i, row in aggregated_stats_df.iterrows():
        key = (row['order'], row['hash'])
        value = row['gasUsed']
        order_hash_to_gas_used[key] = value
    
    interesting_tx = set()
    for i, row in graph_df.iterrows():
        if str(row['tx1_interesting']) == '1':
            interesting_tx.add(row['tx_hash_1'])
        if str(row['tx2_interesting']) == '1':
            interesting_tx.add(row['tx_hash_2'])

    boring_tx_to_gas_used_order = dict()
    for i, row in aggregated_stats_df.iterrows():
        if row['hash'] not in interesting_tx:
            boring_tx_to_gas_used_order[row['hash']] = {
                'gasUsed': row['gasUsed'],
                'order': row['order']
            }

            
    all_tx = set(pool_df['hash'])

    if False:
        print("Interesting tx")
        print([e[:6] + "..." for e in interesting_tx])

        print("All tx")
        print([e[:6] + "..." for e in all_tx])


    def get_neighbours(tx):
        neighbours = set()
        for i, row in graph_df.iterrows():
            if row['tx_hash_1'] == tx:
                neighbours.add(row['tx_hash_2'])
            if row['tx_hash_2'] == tx:
                neighbours.add(row['tx_hash_1'])
        return list(neighbours)


    for tx in interesting_tx:
        tx_neighbours = get_neighbours(tx)
        tx_and_neighbours = set([tx] + tx_neighbours)
        
        order_to_suborder = dict()
        for order_id, order_df in orderid_to_df.items():
            order_tx = list(order_df['order'])
            common_tx = [e for e in order_tx if e in tx_and_neighbours]
            order_to_suborder[order_id] = common_tx


        
        table = []
        for order_id, suborder in order_to_suborder.items():
            if (order_id, tx) not in order_hash_to_gas_used:
                continue

            gas_used_by_tx = order_hash_to_gas_used[(order_id, tx)]
            
            zero_column = tx
            first_column = copy(suborder)
            second_column = copy(order_id)
            third_column = gas_used_by_tx

            table.append((zero_column, first_column, second_column, third_column))

            # print(f"{" ".join(format_suborder(first_column, zero_column))} | {second_column[:4]}... | {third_column}")

        sorted_table = sorted(table, key=lambda x: x[3], reverse=True)

        if True:
            # pretty_print_table(sorted_table)
            # detect inconsistencies 
            ambiguous_rows = find_ambiguous_rows(sorted_table)
            if len(ambiguous_rows) > 0:
                logger.error("Ambiguous rows B:" + str(len(ambiguous_rows)))
                for row in ambiguous_rows:
                    logger.error(f"row: {row}")

        # now we can do training on this table
        # first, create the X table 
        X = []
        for row in sorted_table:
            X.append(row[1])
        # now we need to create the MainXPos 
        MainXPos = []
        # for this we need to find the position of the main tx in the row 
        for row in sorted_table:
            MainXPos.append(row[1].index(row[0]))
        
        # now we need to create the Y table
        Y = []
        for row in sorted_table:
            Y.append(row[3])


        if False: # develop time only           
            inference_main(tx, X, MainXPos, Y)

        # print("#### Decision Tree Method ####")
        result = train_and_evaluate(
            block_id,
            X, 
            tx,
            tx_neighbours,
            Y, 
            create_position_features_2, 
            "A", 
            0
        )

        interesting_txs = list(result["important_features_txs"])

        logger.info(f"Number of interesting txs: {len(interesting_txs)} for block: {block_id}")
        logger.debug(f"Interesting txs: {interesting_txs}")

        # classifier = result["clf"]
        # le = result["le"]


        # clean the interesting txs
        X_after_cleaning = []
        for row in X:
            X_after_cleaning.append([tx_ for tx_ in row if tx_ in interesting_txs or tx_ == tx])
        MainXPos2 = []
        for row in X_after_cleaning:
            MainXPos2.append(row.index(tx))

        # tain and evaluate on the cleaned table again
        result = train_and_evaluate(
            block_id,
            X_after_cleaning, 
            tx, 
            interesting_txs,
            Y, 
            create_position_features_2, 
            "B", 
            0
        )
        classifier = result["clf"]
        le = result["le"]


        # record the results to the table 
        for i, row in enumerate(X_after_cleaning):
            table_to_write_data.append({
                'block_id': block_id,
                'tx': tx,
                'neighborhood': ";".join(row),
                'gasUsed': Y[i],
                'trainScore': result["train_accuracy"],
                'testScore': result["test_accuracy"],
                'isPresentInTrainData': 1,
                'order': sorted_table[i][2],
                'row_uuid': get_uuid()
            })



        existing_rows = set() 
        for row in X_after_cleaning:
            existing_rows.add("".join(row))
        
        X2_complement = []
        MainXPos2_complement = []

        if len(interesting_txs) <= 5:            
            for perm in permutations(interesting_txs + [tx]):
                perm = list(perm)
                if "".join(perm) not in existing_rows:
                    X2_complement.append(perm)
                    MainXPos2_complement.append(perm.index(tx))
            logger.info(f"Number of new rows: {len(X2_complement)}")
            if len(X2_complement) > 0:
                # encode features
                features, feature_names = create_position_features_2(X2_complement, tx, interesting_txs)
                predictions = classifier.predict(features)
                YComplement = le.inverse_transform(predictions)

                # prepare for pretty print
                sorted_table2 = []
                for i, row in enumerate(X2_complement):
                    sorted_table2.append((tx, row, f"none", YComplement[i]))
                # pretty_print_table(sorted_table2)

                # detect inconsistencies
                ambiguous_rows = find_ambiguous_rows(sorted_table2)
                if len(ambiguous_rows) > 0:
                    logger.error("Ambiguous rows B:" + str(len(ambiguous_rows)))
                    for row in ambiguous_rows:
                        logger.error(f"row: {row}")

                # record the results to the table
                for i, row in enumerate(X2_complement):
                    table_to_write_data.append({
                        'block_id': block_id,
                        'tx': tx,
                        'neighborhood': ";".join(row),
                        'gasUsed': YComplement[i],
                        # get the score from the classifier
                        'trainScore': result["train_accuracy"],
                        'testScore': result["test_accuracy"],
                        'isPresentInTrainData': False,
                        'order': "none",
                        'row_uuid': get_uuid()
                    })

        else: 
            logger.warning(f"Too many interesting txs: {interesting_txs}, no table complement generated")


    # finally, add the boring txs to the table
    for tx, data in boring_tx_to_gas_used_order.items():
        table_to_write_data.append({
            'block_id': block_id,
            'tx': tx,
            'neighborhood': tx,
            'gasUsed': data['gasUsed'],
            'trainScore': 1.0,
            'testScore': 1.0,
            'isPresentInTrainData': True,
            'order': data['order'],
            'row_uuid': get_uuid()
        })

    table_to_write_df = pd.DataFrame(table_to_write_data)

    # table_to_write_df = table_to_write_df.drop_duplicates(
    #     subset=['block_id', 'tx', 'neighborhood', 'gasUsed'],
    #     keep='first'
    # )

    table_to_write_df.to_csv(table_file, index=False, compression='gzip' if table_file.endswith('.gz') else None)


    # # order first by block_id, then by tx, then by gasUsed
    # table_to_write_df = table_to_write_df.sort_values(by=['block_id', 'tx', 'gasUsed'])
    # table_to_write_df.to_csv(table_file, index=False)





