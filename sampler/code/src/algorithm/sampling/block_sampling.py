from typing import List
from copy import copy, deepcopy
from random import randint, shuffle
from itertools import permutations


def sample_from_array(arr):
    """an array of integers represents the number of transactions with same nonce. For instance, an array [3, 2, 3] means that there are 3 transactions with nonce x, 2 transactions with nonce x + 1, and 3 transactions with nonce x + 2. The function return an array with i-th index contains a random transaction with nonce x + i. The function cuts the array when the first zero occurs as the transactions must have sequentical nonce. For example, a possible output for the array [3, 2, 0, 4, 1] is [2, 0]."""
    arr.append(0)
    idx_of_first_zero = arr.index(0)
    ans_array = []
    for i in range(idx_of_first_zero):
        ans_array.append(randint(0, arr[i] - 1))
    
    return ans_array


def sample_from_array_of_arrays(arr_of_arr):
    """the array contains a summary of transactions for each account. For example, the input [[3, 2, 1], [2, 2]] means that we have two accounts, and the first one issued 3 transactions with nonce x1, 2 transactions with nonce x1 + 1, and 1 transaction with nonce x1 + 2. The second account issued 2 transactions with nonce x2 and 2 transactions with nonce x2 + 1. 
    The function returns a list of triplets [account_idx, nonce, idx_within_same_nonce] that represents the order of transactions."""
    
    # step 1: sample from each array
    sampled_arr = []
    for arr in arr_of_arr:
        sampled_arr.append(sample_from_array(arr))
    
    # step 2: convert each antry to a list [account_idx, nonce, idx_within_same_nonce]

    triplets = []
    for i in range(len(arr_of_arr)):
        for j in range(len(sampled_arr[i])):
            triplets.append([i, j, sampled_arr[i][j]])
    
    # step 3: randomly shuffle the list of triplets
    shuffled_triplets = deepcopy(triplets)
    shuffle(shuffled_triplets)

    # step 4: now some accounts we may nonce coming out of order. For each account, we find the places in the shuffled list, and sort them by the nonce
    for account_idx in range(len(arr_of_arr)):
        idxs = [idx for idx, triplet in enumerate(shuffled_triplets) if triplet[0] == account_idx]
        extract = [shuffled_triplets[idx] for idx in idxs]
        extract.sort(key=lambda x: x[1])
        # now replace the the idxs positions with the sorted extract
        for idx, triplet in zip(idxs, extract):
            shuffled_triplets[idx] = triplet
    
    return shuffled_triplets



if __name__ == "__main__":
    arr1 = [0, 3, 2, 2, 0, 4, 1]
    arr2 = [2, 2]

    arr_of_arr = [arr1, arr2]

    print(sample_from_array_of_arrays(arr_of_arr))