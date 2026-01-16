block_id	
tx	
neighborhood -- estimated using rw-dependency + decicion tree feature selection 

gasUsed	
trainScore	
testScore	
isPresentInTrainData	
order	
row_uuid

tx 0x05320d01abec35c59738ef252a52e3aeabefb905b8f708d0da343255e87ce38a	

neighborhood 0x05320d01abec35c59738ef252a52e3aeabefb905b8f708d0da343255e87ce38a
0x30f26ebb48ce041bd8846b4d2d67d2ef46e49b6c0e0f35494320885431be7a44
0xf4a8c27a8b510a37997bef0bd4d8a4a9665c99e0c26ff97e8fe1c29f4f180811

## for neighborhood: 
1. get rw-dependency neighborhood (txa--txb <=> there is a rw edge )
2. use feature selection (remove some txs from the neighborhood as they don't affect the gas usage base on the data available)

gasUsed 275251 
txa txb [txc] 
txb txa [txc] -- if this local nbhd order not in the dataset, can predict

a) present in dataset (have it from the aggreaged data of exectuions)


tx_a -- main
tx_b, tx_c, tx_d, tx_e -- in the neighborhood
tx_r, tx_q -- irrelevant (but rw dependant on tx_a)

if tx_{b, c, d, e}; tx_a -> 15 gas
if tx_a; .... -> 10 gas 

Original data:
nbhd      | gasUsed
r a q b c | 10 
b a r c q | 15
c b q r a | 15


Feed this to decision tree
Decision tree is a classifier 
gasUsed play the role of the label

Decision tree: 
neighborhood -> gasUsed (label) + shows which features are important
After applyting the decision tree, we can remove some of the txs from the neighborhood

Cleaned neighborhoods (only important features):
nbhd      | gasUsed
a b c | 10 
b a c | 15
c b a | 15
---------- 
b c a | 15 # a preditcion


===========
# How to create an optimal block if we know all neighborhood talbes

tx_a  | gas | row_uuid
------------ 
a b c | 1   | ra1
a c b | 2   | ra2
b a c | 2   | ra3 
# c goes before [a], b goes after (or does not participate in the block)
c {a} b | 2   | ra4 
c b a | 1   | ra5 
b c a | 1   | ra6

tx_b| gas   | row_uuid
------------
b c | 15    | rb1
c b | 10    | rb2

Combinatorial task: 
select a subset of txs
for each selected txs -> one row which describes it's neighborhood

1. Each 0 <= tx_a, tx_b, tx_c <= 1
(i.e. each tx either taken to the block or not)

2. If a tx is taken, we need to determine the order of its neighbors (i.e. select a row from the table)
tx_a <= ra1 + ra2 + ... + ra6
tx_a = 1 (tx_a in the block) => in induces a neighborhood to the answer => 
one of the rows should be taken

ra1 + ra2 + ... + ra6 <= 1

a b c -> G gas
|| (always equal payoff) 
a c b -> G gas

3. conflicting rows
tx_a: 
b c [a] | 1   | ra6

tx_b:
c b | 10    | rb2

ra6, rb2 -- conflicting rows 

0 <= ra6 + rb2 <= 1

for row1 in rows 
    for row2 in rows 
        if do_conflict(row1, row2):
            add_constraint(0 <= row1 + row2 <= 1)

4. Conflicting txs (txs with same nonce from the same address)
tx_a1, tx_a2
tx_a1 + tx_a2 <= 1

5. Implications 
tx_a1 <= tx_a2

Example:
nonce(tx_a0) = 3
nonce(tx_a1) = 3

nonce(tx_a2) = 4

# TODO: fix this
tx_a2 <= tx_a1
if tx_a2 = 1 
then tx_a1 = 1

tx_a0 + tx_a1 <= 1 # guarantees no conflicts 
tx_a2 <= tx_a0 + tx_a1 # guarantees sequential order