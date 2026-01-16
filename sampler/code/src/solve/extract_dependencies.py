import pandas as pd


def take_contintous_prefix(arr):
    """takes a list and returns a prefix of it that is continous"""
    for i in range(1, len(arr)):
        if not (arr[i] == arr[i-1] or arr[i] == arr[i-1] + 1):
            return arr[:i]
    return arr


def clean_df(df_tx):
    df_tx = df_tx[df_tx['is_valid']]

    # we are interested in all transactions, even in externally owned accounts
    # df_tx = df_tx[df_tx['is_smart_contract']]

    # cast nonce, from_nonce to int
    df_tx['nonce'] = df_tx['nonce'].apply(int)
    df_tx['from_nonce'] = df_tx['from_nonce'].apply(int)

    # gather all nonces of the sender, accumulate in all_outgoing_nonces
    df_tx['all_outgoing_nonces'] = df_tx['from'].apply(lambda x: list(df_tx[df_tx['from']==x]['nonce']))
    df_tx['all_outgoing_nonces'] = df_tx['all_outgoing_nonces'].apply(lambda x: [int(i) for i in x]).apply(lambda x: sorted(x))
    
    # remove transactions with empty nonces
    df_tx = df_tx[df_tx['all_outgoing_nonces'].apply(lambda x: len(x) > 0)]
    
    # take continous prefix of the list
    df_tx['continous_nonces'] = df_tx['all_outgoing_nonces'].apply(take_contintous_prefix)
    df_tx['first_nonce'] = df_tx['continous_nonces'].apply(lambda x: x[0] if len(x) > 0 else -1)
    df_tx['last_nonce'] = df_tx['continous_nonces'].apply(lambda x: x[-1] if len(x) > 0 else -1)

    # drop transactions with 'from_nonce' + 1 != 'first_nonce'
    df_tx = df_tx[df_tx['from_nonce'] + 1 == df_tx['first_nonce']]

    # drop transactions falling outside of the continous prefix
    df_tx = df_tx[df_tx['nonce'] >= df_tx['first_nonce']]
    df_tx = df_tx[df_tx['nonce'] <= df_tx['last_nonce']]

    return df_tx
