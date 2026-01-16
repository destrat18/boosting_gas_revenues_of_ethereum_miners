use core::hash;
use std::alloc::System;
use std::cell::Cell;
// to use Ordering
use std::cmp::Ordering;

use csv::{Reader, ReaderBuilder};
use flate2::read::GzDecoder;
use good_lp::solvers::highs;
use log::warn;
use lp_solvers::lp_format::{LpProblem, WriteToLpFileFormat};
use rustworkx_core::petgraph::Graph;
use serde::Deserialize;
use std::cmp::{max, min};
use std::collections::HashMap;
use std::hash::Hasher;
use std::mem;
use std::{
    collections::HashSet,
    env,
    error::Error,
    fmt,
    fs::File,
    hash::Hash,
    io::{BufReader, Read},
    path::Path,
    sync::{Arc, Mutex},
    time::{Duration as StdDuration, Instant},
};
use tokio::task::{self};
use uuid::Uuid;

use std::io::Write;

use linfa::Dataset;
use linfa::prelude::*;
use linfa::traits::Transformer;
use linfa_trees::{DecisionTree, SplitQuality, TreeNode};
use ndarray::{Array1, Array2};
use rand::SeedableRng;
use rand::rngs::SmallRng;

use rustworkx_core::connectivity;
use rustworkx_core::{
    connectivity::johnson_simple_cycles, petgraph::algo::toposort, petgraph::graph::DiGraph,
    petgraph::graph::EdgeIndex, petgraph::graph::NodeIndex, petgraph::graph::UnGraph,
};

use good_lp::{
    Constraint as GoodConstraint, Expression, ProblemVariables, Solution, SolverModel, Variable,
    VariableDefinition, coin_cbc, constraint, highs, solvers::scip, solvers::scip::SCIPProblem,
    variable, variables,
};

// use lp_solvers::lp_format::{Constraint as LpCons, LpObjective, LpProblem};
// use lp_solvers::problem::{Problem, StrExpression, Variable};

const DEBUG_PRINT_IF_REWARDS: bool = false;
const DEBUG_SPENDING_MODEL_TO_IF_REWARDS: bool = false;
const DEBUG_TRAIN_TX_MODEL: bool = false;
const DEBUG_BLOCK_OPTIMIZER: bool = false;
const DEBUG_VERBOSE_SOLVE: bool = false;
const DEBUG_0_1_CLASSIFICATION: bool = false;
const DEBUG_NONCE_GROUPS: bool = false;
const DEBUG_DETAILED_SOLUTION: bool = false;

const MAX_BLOCK_CAPACITY: i64 = 1800; // that's because 36000000 / 21000 = 1716
const TAKE_TOP_K_OF_THE_LOCAL_BEST: i64 = 2;
const DEF_POPULATED_BRANCH: usize = 3; // min weight of branch real satisfactions to be considered 
const NEED_SUM_FEATURE: u64 = 1;

thread_local! {
    static SETTING_MAX_GAP_ALLOWED: Cell<f64> = Cell::new(0.0);
}

#[derive(Clone)]
struct Transaction {
    tx_hash: String,
    effective_gas_price: Option<u64>,
    gas_used: Option<u64>,
    from_address: String,
    nonce: u64,
    block_index: Option<u64>,
}

// Custom implementation of PartialEq
impl PartialEq for Transaction {
    fn eq(&self, other: &Self) -> bool {
        self.tx_hash == other.tx_hash
    }
}

// Implement Eq to confirm that equality is reflexive
impl Eq for Transaction {}

// Custom implementation of Hash
impl Hash for Transaction {
    fn hash<H: Hasher>(&self, state: &mut H) {
        self.tx_hash.hash(state);
    }
}

impl Transaction {
    fn new(
        tx_hash: String,
        effective_gas_price: Option<u64>,
        gas_used: Option<u64>,
        from_address: String,
        nonce: u64,
        block_number: Option<u64>,
    ) -> Self {
        Self {
            tx_hash,
            effective_gas_price,
            gas_used,
            from_address,
            nonce,
            block_index: block_number,
        }
    }
    fn fee(&self) -> u64 {
        match (self.effective_gas_price, self.gas_used) {
            (Some(price), Some(used)) => price * used,
            _ => 0,
        }
    }
    fn from_hash(hash: &str) -> Self {
        Self {
            tx_hash: hash.to_string(),
            effective_gas_price: None,
            gas_used: None,
            from_address: "".to_string(),
            nonce: 0,
            block_index: None,
        }
    }
}

impl fmt::Display for Transaction {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let short_hash = if self.tx_hash.len() >= 8 {
            &self.tx_hash[..8]
        } else {
            &self.tx_hash
        };

        write!(
            f,
            "Tx({}..., idx={:?}, gas_price={}, gas={}, from={}, nonce={})",
            short_hash,
            self.block_index,
            self.effective_gas_price.unwrap_or(0),
            self.gas_used.unwrap_or(0),
            self.from_address,
            self.nonce
        )
    }
}

impl fmt::Debug for Transaction {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self)
    }
}

struct Block {
    pub block_id: u64,
    pub order: String,
    pub transactions: Vec<Transaction>,

    tx_hash_index: HashMap<String, u64>, // Assuming tx_hash is a String, adjust if it's a different type
}

impl Block {
    fn new(block_id: u64, order: String, transactions: Option<Vec<Transaction>>) -> Self {
        let mut block = Self {
            block_id,
            order,
            transactions: Vec::new(),
            tx_hash_index: HashMap::new(),
        };

        // Add transactions if provided and set their block indices
        if let Some(txs) = transactions {
            for (i, tx) in txs.into_iter().enumerate() {
                block.add_transaction(tx, Some(i as u64));
            }
        }

        block
    }

    fn add_transaction(&mut self, transaction: Transaction, index: Option<u64>) {
        let index = index.unwrap_or(self.transactions.len() as u64);

        // Create a copy of the transaction to avoid modifying the original
        let mut tx_copy = transaction.clone();
        tx_copy.block_index = Some(index);

        // Insert into transactions list
        let idx = index as usize;
        if idx < self.transactions.len() {
            self.transactions.insert(idx, tx_copy);
            // Update indices of subsequent transactions
            for i in idx + 1..self.transactions.len() {
                self.transactions[i].block_index = Some(i as u64);
            }
        } else {
            self.transactions.push(tx_copy);
        }

        self.tx_hash_index
            .insert(transaction.tx_hash.clone(), index);
    }

    // New method to get index by tx_hash
    fn get_transaction_index(&self, tx_hash: &str) -> Option<u64> {
        self.tx_hash_index.get(tx_hash).copied()
    }

    fn get_transaction_by_hash(&self, tx_hash: &str) -> Option<&Transaction> {
        self.tx_hash_index
            .get(tx_hash)
            .and_then(|&index| self.transactions.get(index as usize))
    }

    fn check_a_implies_b(&self, a: &Transaction, b: &Transaction) -> bool {
        let a_idx = self.get_transaction_index(&a.tx_hash);
        let b_idx = self.get_transaction_index(&b.tx_hash);

        // truth table for
        // T -> T = T
        // T -> F = F
        // F -> T = T
        // F -> F = T

        if (a_idx.is_none()) {
            // F -> T, F -> F cases
            return true;
        }

        // absence interpreted as F
        if (a_idx.is_some() && b_idx.is_none()) {
            // T -> F case
            return false;
        }
        // now we may assume that both are present
        let a_idx = a_idx.unwrap();
        let b_idx = b_idx.unwrap();
        b_idx <= a_idx
    }
}

impl fmt::Display for Block {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        writeln!(
            f,
            "Block({}, {}, txs={})",
            self.block_id,
            self.order,
            self.transactions.len()
        )?;

        for tx in &self.transactions {
            writeln!(f, "  {}", tx)?;
        }

        Ok(())
    }
}

impl fmt::Debug for Block {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self)
    }
}

fn filter_block(block: &Block, keep_only_txs: &[&Transaction]) -> Block {
    // Convert the slice to a HashSet for faster lookups
    let hash_set: HashSet<&String> = keep_only_txs.iter().map(|tx| &tx.tx_hash).collect();

    // Filter transactions
    let filtered_txs: Vec<Transaction> = block
        .transactions
        .iter()
        .filter(|tx| hash_set.contains(&tx.tx_hash))
        .cloned()
        .collect();

    // Create a new Block object with the filtered transactions
    Block::new(block.block_id, block.order.clone(), Some(filtered_txs))
}

// Implementation of filter_stats function
fn filter_stats(rows: &[AggregateRow], keep_only_hashes: Option<&[String]>) -> Vec<AggregateRow> {
    if let Some(hashes) = keep_only_hashes {
        let hash_set: HashSet<&String> = hashes.iter().collect();
        rows.iter()
            .filter(|row| hash_set.contains(&row.hash))
            .cloned()
            .collect()
    } else {
        rows.to_vec()
    }
}

// Implementation of reassemble_block function
fn reassemble_block(
    aggregated_stats_single_block: &[AggregateRow],
    hash_to_from_address: &HashMap<String, String>,
    hash_to_nonce: &HashMap<String, usize>,
) -> Result<Block, Box<dyn Error>> {
    if aggregated_stats_single_block.is_empty() {
        return Err("Empty aggregate data".into());
    }

    // Extract block information
    let block_id = aggregated_stats_single_block[0].block_number;
    let order = aggregated_stats_single_block[0].order.clone();

    // Sort by "index" column to get transactions in order
    let mut sorted_rows = aggregated_stats_single_block.to_vec();
    sorted_rows.sort_by_key(|row| row.index);

    // Check for missing indexes
    let expected_indices: HashSet<u64> = (0..sorted_rows.len() as u64).collect();
    let actual_indices: HashSet<u64> = sorted_rows.iter().map(|row| row.index).collect();

    if expected_indices != actual_indices {
        let missing_indices: Vec<u64> = expected_indices
            .difference(&actual_indices)
            .cloned()
            .collect();
        eprintln!(
            "Warning: Block {} (order {}) is missing indices: {:?}",
            block_id, order, missing_indices
        );
    }

    // Check for duplicate transaction hashes
    let mut hash_counts: HashMap<String, u32> = HashMap::new();
    for row in &sorted_rows {
        *hash_counts.entry(row.hash.clone()).or_insert(0) += 1;
    }

    let duplicate_hashes: Vec<String> = hash_counts
        .iter()
        .filter(|(_, count)| **count > 1)
        .map(|(hash, _)| hash.clone())
        .collect();

    if !duplicate_hashes.is_empty() {
        eprintln!(
            "Warning: Block {} (order {}) contains duplicate transaction hashes: {:?}",
            block_id, order, duplicate_hashes
        );
    }

    // Create transactions
    let mut transactions = Vec::new();
    for row in sorted_rows {
        // Some transaction data may be missing, so use defaults if necessary
        let tx = Transaction::new(
            row.hash.clone(),
            row.effective_gas_price,
            row.gas_used,
            hash_to_from_address
                .get(&row.hash)
                .unwrap_or(&"".to_string())
                .clone(),
            hash_to_nonce.get(&row.hash).unwrap_or(&0).clone() as u64,
            None, // block_number
        );
        if tx.gas_used.is_some() && tx.gas_used.unwrap() > 0 {
            transactions.push(tx);
        }
    }

    // Create block
    let block = Block::new(block_id, order, Some(transactions));

    Ok(block)
}

// Implementation of reassemble_blocks function
fn reassemble_blocks<P: AsRef<Path>>(
    path_to_aggregated_stats: P,
    hash_to_from_address: &HashMap<String, String>,
    hash_to_nonce: &HashMap<String, usize>,
) -> Result<Vec<Block>, Box<dyn Error>> {
    let mut blocks = Vec::new();

    // Read the CSV file
    let rows = read_rows_from_csv::<AggregateRow, _>(path_to_aggregated_stats)?;

    if rows.is_empty() {
        return Err("Empty CSV file".into());
    }

    // Group by block_number and order
    let mut block_groups: HashMap<(u64, String), Vec<AggregateRow>> = HashMap::new();

    for row in rows {
        let key = (row.block_number, row.order.clone());
        block_groups.entry(key).or_insert_with(Vec::new).push(row);
    }

    // Process each group into a Block
    for ((block_id, order), group) in block_groups {
        match reassemble_block(&group, &hash_to_from_address, &hash_to_nonce) {
            Ok(block) => blocks.push(block),
            Err(e) => eprintln!(
                "Error processing block {} (order {}): {}",
                block_id, order, e
            ),
        }
    }

    // Sort blocks by block_id for consistency
    blocks.sort_by(|a, b| a.block_id.cmp(&b.block_id).then(a.order.cmp(&b.order)));

    Ok(blocks)
}

#[derive(Debug, Deserialize, Clone)]
struct AggregateRow {
    index: u64,
    block_number: u64,
    order: String,
    hash: String,
    fee: Option<u64>,
    // set alias for gas_used column
    #[serde(alias = "gasUsed")]
    gas_used: Option<u64>,
    #[serde(alias = "effectiveGasPrice")]
    effective_gas_price: Option<u64>,
    spread: Option<u64>,
    max_gas_used: Option<u64>,
    min_gas_used: Option<u64>,
    trace_hash: Option<String>,
}

#[derive(Debug, Deserialize, Clone)]
struct AggregatePool {
    hash: String,
    #[serde(alias = "type")]
    _type: String,
    from: String,
    to: Option<String>,
    nonce: String,
    fee: Option<u64>,
}

fn positional_encoding_full(
    tx: &Transaction,
    block: &Block,
    all_txs: &[&Transaction],
) -> Result<Vec<u64>, Box<dyn Error>> {
    // Create a mapping from tx_hash to index in the block
    let mut tx_to_idx: HashMap<Transaction, u64> = HashMap::new();

    for (i, tx) in block.transactions.iter().enumerate() {
        tx_to_idx.insert(tx.clone(), i as u64);
    }

    // Check if tx_hash is in the block
    if !tx_to_idx.contains_key(tx) {
        return Err(format!("Transaction {} not found in the block", tx).into());
    }

    let tx_idx = *tx_to_idx.get(tx).unwrap();

    // Initialize the positional vector with zeros
    let mut positional_vector: Vec<u64> = vec![0; all_txs.len()];

    // Calculate positional encoding values
    for (i, hash) in all_txs.iter().enumerate() {
        // If hash is not in the block, value is 0 (default)
        if let Some(&hash_idx) = tx_to_idx.get(hash) {
            if hash_idx <= tx_idx {
                // Current tx or tx before the main tx
                positional_vector[i] = tx_idx.saturating_sub(hash_idx).saturating_add(1);
            }
            // If hash_idx > tx_idx, value remains 0
        }
    }

    // Count the number of values >= 2 (transactions that appear 2 or more positions before)
    let num_2s = positional_vector.iter().filter(|&&x| x >= 2).count() as u64;

    positional_vector.push(num_2s * NEED_SUM_FEATURE);

    Ok(positional_vector)
}

// Add a light version that truncates values > 2 to just 2
fn positional_encoding_light(
    tx: &Transaction,
    block: &Block,
    all_txs: &[&Transaction],
) -> Result<Vec<u64>, Box<dyn Error>> {
    let full_pos = positional_encoding_full(tx, block, all_txs)?;
    let light_pos: Vec<u64> = full_pos.iter().map(|&x| x.min(2)).collect();

    Ok(light_pos)
}

struct TxSpendingModel {
    pub model: DecisionTree<f64, usize>,
    pub tx: Transaction,
    pub ordered_nbhd: Vec<Transaction>,
}

impl TxSpendingModel {
    fn new(
        model: DecisionTree<f64, usize>,
        tx: Transaction,
        ordered_nbhd: Vec<Transaction>,
    ) -> Self {
        Self {
            model,
            tx,
            ordered_nbhd,
        }
    }
}

fn cluster_gas_used(
    target_vector: &Vec<usize>,
    n_bins: usize,
    diversity_threshold: usize,
) -> Vec<usize> {
    // first check how many different
    let unique_targets = target_vector
        .iter()
        .cloned()
        .collect::<HashSet<usize>>()
        .len();

    if unique_targets <= diversity_threshold {
        return target_vector.clone();
    }

    let min_val: f64 = *target_vector.iter().min().unwrap() as f64;
    let max_val = *target_vector.iter().max().unwrap() as f64;

    let bin_size = (max_val - min_val) / n_bins as f64;
    let mut bins = vec![-INF as f64];
    for i in 1..n_bins {
        bins.push(min_val + bin_size * i as f64);
    }
    bins.push(INF as f64);

    let mut target_vector = target_vector.clone();
    for target in target_vector.iter_mut() {
        let mut bin_idx = 0;
        while *target as f64 > bins[bin_idx] {
            bin_idx += 1;
        }
        let allocated_to_bin = bin_idx;
        // now if bin_idx is 0, we assign the 1 bin
        // bin_idx is the last, we assign the last bin - 1
        // otherwise, we assign bin[bin_idx]
        if bin_idx == 0 {
            *target = bins[1] as usize;
        } else if bin_idx == bins.len() - 1 {
            *target = bins[bin_idx - 1] as usize;
        } else {
            *target = bins[bin_idx] as usize;
        }
    }

    target_vector
}

// Function to train a decision tree model for a transaction
fn train_tx_model(
    tx: &Transaction,
    blocks: &[Block],
    all_txs: &[&Transaction],
) -> Result<TxSpendingModel, Box<dyn Error>> {
    // TODO: add fast forward for the single feature cases
    let print_condition = DEBUG_TRAIN_TX_MODEL;

    // Prepare training data
    let mut feature_vectors: Vec<Vec<f64>> = Vec::new();
    let mut target_values: Vec<usize> = Vec::new();

    // we first check the diversity of the gas used to avoid building the full table
    for block in blocks {
        // Check if tx_hash is in the block
        let tx_position = block.get_transaction_index(&tx.tx_hash);
        if let Some(position) = tx_position {
            // Get gas_used as the target value
            let tx = &block.transactions[position as usize];
            let gas_used = tx.gas_used.unwrap_or(0);

            // Create a categorical label based on gas usage
            let gas_category: usize = gas_used as usize;
            target_values.push(gas_category);
        }
    }

    let diversity = target_values
        .iter()
        .cloned()
        .collect::<HashSet<usize>>()
        .len();

    if diversity == 1 {
        // When all gas values are the same, we can create a simplified model
        if print_condition {
            println!(
                "Fast-forwarding model creation -- all gas values are identical: {}",
                target_values[0]
            );
        }

        // Create a simple feature vector and dataset with just the transaction itself
        let feature_vector = vec![1.0, 0.0]; // One for tx itself, one for sum
        let features = Array2::from_shape_vec((1, 2), feature_vector)
            .map_err(|e| format!("Error creating features array: {:?}", e))?;

        let target = vec![target_values[0]];
        let targets = Array1::from_vec(target);

        // Create feature names
        let feature_names = vec![tx.tx_hash.to_string(), "sum".to_string()];

        // Create the dataset
        let dataset = Dataset::new(features, targets).with_feature_names(feature_names);

        // Create a simple decision tree model
        let model: DecisionTree<f64, usize> = DecisionTree::params()
            .split_quality(SplitQuality::Gini)
            .max_depth(Some(1)) // Simple model, just one level deep
            .fit(&dataset)
            .map_err(|e| format!("Error training simple model: {:?}", e))?;

        // Since we have only the transaction itself in the model, it's the only important feature
        let important_txs = vec![tx.clone()];

        // Create and return the model
        let ans = TxSpendingModel::new(model, tx.clone(), important_txs);

        if print_condition {
            println!(
                "Fast-forwarded model created with constant gas value: {}",
                target_values[0]
            );
        }

        return Ok(ans);
    }

    // For each block that contains the transaction, create a feature vector
    for block in blocks {
        // Check if tx_hash is in the block
        let tx_position = block.get_transaction_index(&tx.tx_hash);
        if let Some(position) = tx_position {
            // Generate positional encoding for this transaction in this block
            let encoding = positional_encoding_light(tx, block, all_txs)?;
            // Convert to f64 for the model
            let feature_vector: Vec<f64> = encoding.iter().map(|&x| x as f64).collect();
            feature_vectors.push(feature_vector);
        }
    }

    let diversity_threshold = 100;
    if diversity > diversity_threshold {
        if print_condition {
            println!("before gas used clustering: {:?}", target_values);
        }
        target_values = cluster_gas_used(&target_values, diversity_threshold, diversity_threshold);

        if print_condition {
            println!("after gas used clustering: {:?}", target_values);
        }
    }

    // println!("Found transaction in {} blocks", block_count);

    if feature_vectors.is_empty() {
        return Err("Transaction not found in any blocks".into());
    }

    // Convert features to ndarray
    let n_samples = feature_vectors.len();
    let n_features = feature_vectors[0].len();

    // println!("Training with {} samples, {} features", n_samples, n_features);

    // Create feature matrix as a 2D array
    let mut features = Array2::<f64>::zeros((n_samples, n_features - 1)); // we drop the last "sum" feature because for neighborhood detection it's better to overestimate the neighborhood

    for (i, row) in feature_vectors.iter().enumerate() {
        for (j, &val) in row.iter().enumerate() {
            if (j < n_features - 1) {
                features[[i, j]] = val;
            }
        }
    }

    // Create target array - as a 1D array
    let targets = Array1::<usize>::from_vec(target_values);

    // Create feature names for the dataset
    // the names are the hashes of the all_hashes_vec, plust 2 at the end
    // let sum_2_name = "sum".to_string();
    let names: Vec<String> = all_txs.iter().map(|s| s.tx_hash.to_string()).collect();

    let mut neighborgood_using_0_1: HashSet<&Transaction> = HashSet::new();
    let unique_targets = targets.iter().cloned().collect::<HashSet<usize>>();
    let mut rng = SmallRng::seed_from_u64(42);

    if (DEBUG_0_1_CLASSIFICATION) {
        // now let's do 0-1 encoding of each unique_target vector, train, and see what will be the result
        for target in unique_targets {
            let mut target_values_local: Vec<usize> = Vec::new();
            for target_value in targets.iter() {
                if *target_value == target {
                    target_values_local.push(1);
                } else {
                    target_values_local.push(0);
                }
            }

            // Create the Dataset using the specific type
            let dataset = Dataset::new(
                features.clone(),
                Array1::<usize>::from_vec(target_values_local),
            )
            .with_feature_names(names.clone());

            let one_count = dataset.targets().iter().filter(|&&x| x == 1).count();

            let split_ratio = if one_count < 5 {
                // If very few samples, use all for training
                1.0
            } else {
                0.95
            };
            if split_ratio >= 0.9999999 {
                warn!(
                    "Not enough samples for gas={}, {}, only training",
                    target, one_count
                );
            }

            // let's split into train/test sets
            let (train, test) = dataset.shuffle(&mut rng).split_with_ratio(split_ratio);

            // Train the model
            let model: DecisionTree<f64, usize> = DecisionTree::params()
                .split_quality(SplitQuality::Gini)
                .max_depth(Some(30))
                .min_weight_split(1.0)
                .min_weight_leaf(1.0)
                .fit(&train)
                .map_err(|e| format!("Error training model: {:?}", e))?;

            if split_ratio < 1.0 {
                // now let's test the model
                let predictions = model.predict(&test);
                let accuracy = predictions
                    .iter()
                    .zip(test.targets().iter())
                    .filter(|&(pred, actual)| pred == actual)
                    .count() as f64
                    / predictions.len() as f64;

                // also get 1 count

                if print_condition {
                    println!(
                        "Model accuracy for target {}: {:.2}%, class count: {}",
                        target,
                        accuracy * 100.0,
                        one_count
                    );
                }
            }

            for (i, x) in model.feature_importance().iter().enumerate() {
                if *x > 0.0 && i < all_txs.len() {
                    neighborgood_using_0_1.insert(all_txs[i]);
                }
            }
        }
    }

    // Create the Dataset using the specific type
    let dataset = Dataset::new(features, targets).with_feature_names(names.clone());
    let train = dataset;
    // Train the model

    let mut important_txs_set_several_trials: HashSet<&Transaction> = HashSet::new();
    let mut important_txs_set_several_trials_size_stat: Vec<usize> = Vec::new();

    // allow snake case
    #[allow(non_snake_case)]
    let TRIAL_NUMBER = 5;
    for _i in 0..TRIAL_NUMBER {
        let model: DecisionTree<f64, usize> = DecisionTree::params()
            .split_quality(SplitQuality::Gini)
            .max_depth(Some(100))
            .min_weight_split(0.0)
            .min_weight_leaf(0.1)
            .fit(&train)
            .map_err(|e| format!("Error training model: {:?}", e))?;

        // now extract important features

        let importance = model.feature_importance();

        for (i, x) in importance.iter().enumerate() {
            if *x > 0.0 {
                important_txs_set_several_trials.insert(all_txs[i]);
            }
        }
        important_txs_set_several_trials_size_stat.push(important_txs_set_several_trials.len());
    }

    if (print_condition
        && important_txs_set_several_trials_size_stat.first()
            != important_txs_set_several_trials_size_stat.last())
    {
        println!(
            "Important transactions set size stat: {:?}",
            important_txs_set_several_trials_size_stat
        );
    }

    let mut important_txs: Vec<&Transaction> =
        important_txs_set_several_trials.iter().copied().collect();
    // neighborgood_using_0_1.iter().copied().collect();

    // check that the tx is in the important_txs, if not, append it
    if !important_txs.contains(&tx) {
        important_txs.push(tx);
    }

    if print_condition {
        println!(
            "Important transactions for {:?}: {:?}",
            tx.tx_hash, important_txs
        );
    }

    let filtered_blocks = blocks
        .iter()
        .map(|block| filter_block(block, &important_txs))
        .collect::<Vec<Block>>();

    let mut feature_vector_local: Vec<Vec<f64>> = Vec::new();
    let mut target_values_local: Vec<usize> = Vec::new();

    // For each filtered block that contains the transaction, create a feature vector
    let mut block_count_local = 0;
    for block in &filtered_blocks {
        // Check if tx_hash is in the block
        let tx_position = block
            .transactions
            .iter()
            .position(|tx_other| tx_other.tx_hash == tx.tx_hash);

        if let Some(position) = tx_position {
            block_count_local += 1;

            // Generate positional encoding for this transaction in this filtered block
            let important_txs_refs: Vec<&Transaction> =
                important_txs.iter().map(|&tx| tx).collect();

            let encoding = positional_encoding_full(tx, block, &important_txs_refs)?;

            // Convert to f64 for the model
            let feature_vector: Vec<f64> = encoding.iter().map(|&x| x as f64).collect();
            feature_vector_local.push(feature_vector);

            // Get gas_used as the target value
            let tx = &block.transactions[position];
            let gas_used = tx.gas_used.unwrap_or(0);

            // Create a categorical label based on gas usage
            let gas_category: usize = gas_used as usize;

            target_values_local.push(gas_category);
        }
    }

    if print_condition {
        println!("Found transaction in {} filtered blocks", block_count_local);
    }

    // Convert features to ndarray
    let n_samples_local = feature_vector_local.len();
    let n_features_local = feature_vector_local[0].len();

    if print_condition {
        println!(
            "Training local model with {} samples, {} features",
            n_samples_local, n_features_local
        );
    }

    // Create feature matrix as a 2D array
    let mut features_local = Array2::<f64>::zeros((n_samples_local, n_features_local));
    for (i, row) in feature_vector_local.iter().enumerate() {
        for (j, &val) in row.iter().enumerate() {
            features_local[[i, j]] = val;
        }
    }

    // debug print table
    if ("0x7c9457378340e341c1a9456c5b813d12ff7d7be87fd580a9f45b5fd5baff9be9" == tx.tx_hash) {
        for i in 0..feature_vector_local.len() {
            for j in 0..feature_vector_local[i].len() {
                print!("{}, ", feature_vector_local[i][j]);
            }
            println!(" | {}", target_values_local[i]);
        }
    }

    // Create target array - as a 1D array
    let targets_local = Array1::<usize>::from_vec(target_values_local);

    // Create feature names for the dataset
    // The names are the hashes of the important_txs, plus sum_2 at the end
    let sum_2_name = "sum".to_string();
    let names_local: Vec<String> = important_txs
        .iter()
        .map(|tx| tx.tx_hash.to_string())
        .chain(std::iter::once(sum_2_name))
        .collect();

    // Create the Dataset using the specific type
    let dataset_local =
        Dataset::new(features_local, targets_local).with_feature_names(names_local.clone());

    // Split into train/test sets
    let mut rng = SmallRng::seed_from_u64(42);

    // Handle the case when we have very few samples
    let split_ratio_local = if n_samples_local < 5 {
        // If very few samples, use all for training
        1.0
    } else {
        1.0
    };

    if print_condition {
        println!("Local dataset created with filtered transactions");
    }

    let (train_local, test_local) = dataset_local
        .shuffle(&mut rng)
        .split_with_ratio(split_ratio_local);

    let train_local = train_local.with_feature_names(names_local.clone());
    let test_local = test_local.with_feature_names(names_local.clone());

    // Train the local model
    let model_local: DecisionTree<f64, usize> = DecisionTree::params()
        .split_quality(SplitQuality::Gini)
        .max_depth(Some(5))
        .min_weight_split(0.0)
        .min_weight_leaf(0.1)
        .fit(&train_local)
        .map_err(|e| format!("Error training local model: {:?}", e))?;

    // Test the local model if we have test data
    if split_ratio_local < 1.0 {
        let predictions_local = model_local.predict(&test_local);
        let accuracy_local = predictions_local
            .iter()
            .zip(test_local.targets().iter())
            .filter(|&(pred, actual)| pred == actual)
            .count() as f64
            / predictions_local.len() as f64;

        // println!("Local model accuracy: {:.2}%", accuracy_local * 100.0);
    } else {
        // println!("Not enough samples for testing local model, using all data for training");
    }

    let ans = TxSpendingModel::new(
        model_local,
        tx.clone(),
        important_txs.iter().map(|&tx| tx.clone()).collect(),
    );

    Ok(ans)
}

#[derive(Debug, Clone, Hash, PartialEq, Eq)]
struct TxPair {
    pub tx1: String,
    pub tx2: String,
}

// implement swap
impl TxPair {
    fn new(tx1: String, tx2: String) -> Self {
        Self { tx1, tx2 }
    }
    fn swap(&self) -> Self {
        Self {
            tx1: self.tx2.clone(),
            tx2: self.tx1.clone(),
        }
    }
}

struct BlockOptimizer {
    // pub all_tx_hashs: HashSet<String>,
    // pub all_tx_pairs: HashSet<TxPair>,
    pub tx_hash_to_vertex: HashMap<String, NodeIndex>,
    pub vertex_to_tx_hash: HashMap<NodeIndex, String>,

    pub tx_pair_to_edge: HashMap<TxPair, EdgeIndex>,
    pub edge_to_tx_pair: HashMap<EdgeIndex, TxPair>,

    // graph with vertives being String, and edges being TxPair's
    pub implication_graph: DiGraph<String, TxPair>,

    pub tx_hash_to_variable: HashMap<String, Variable>,
    pub variable_to_tx_hash: HashMap<Variable, String>,

    tx_hash_to_rank_variable: HashMap<String, Variable>,
    rank_variable_to_tx_hash: HashMap<Variable, String>,

    pub tx_pair_to_variable: HashMap<TxPair, Variable>,
    pub variable_to_tx_pair: HashMap<Variable, TxPair>,

    // used for storing variables which are used for conditions encoding
    pub var_nane_to_var: HashMap<String, Variable>,
    pub var_to_var_name: HashMap<Variable, String>,
    pub var_name_to_reward: HashMap<String, f64>,

    pub good_lp_constraints: Vec<GoodConstraint>,
    pub objective: Expression,
    pub problem: ProblemVariables,

    pub var_name_to_beneficiar: HashMap<String, String>,
}

impl BlockOptimizer {
    fn new() -> Self {
        Self {
            // all_tx_hashs: HashSet::new(),
            // all_tx_pairs: HashSet::new(),
            tx_hash_to_vertex: HashMap::new(),
            vertex_to_tx_hash: HashMap::new(),

            tx_pair_to_edge: HashMap::new(),
            edge_to_tx_pair: HashMap::new(),

            implication_graph: DiGraph::new(),

            tx_hash_to_variable: HashMap::new(),
            variable_to_tx_hash: HashMap::new(),

            tx_hash_to_rank_variable: HashMap::new(),
            rank_variable_to_tx_hash: HashMap::new(),

            tx_pair_to_variable: HashMap::new(),
            variable_to_tx_pair: HashMap::new(),

            var_nane_to_var: HashMap::new(),
            var_to_var_name: HashMap::new(),
            var_name_to_reward: HashMap::new(),

            good_lp_constraints: Vec::new(),
            objective: 0.into(),
            problem: ProblemVariables::new(),

            var_name_to_beneficiar: HashMap::new(),
        }
    }

    fn add_tx(&mut self, tx_hash: &String) -> (Variable, Variable) {
        if (self.tx_hash_to_variable.contains_key(tx_hash)) {
            return (
                self.tx_hash_to_variable[tx_hash],
                self.tx_hash_to_rank_variable[tx_hash],
            );
        }
        let vertex = self.implication_graph.add_node(tx_hash.clone());
        self.tx_hash_to_vertex.insert(tx_hash.clone(), vertex);
        self.vertex_to_tx_hash.insert(vertex, tx_hash.clone());

        // also create a new variable
        let variable_definition: Variable = self.problem.add(variable().binary());
        self.tx_hash_to_variable
            .insert(tx_hash.clone(), variable_definition);
        self.variable_to_tx_hash
            .insert(variable_definition, tx_hash.clone());

        // the rank can always be chosen within these bounds
        let rank_variable_definition: Variable = self.problem.add(
            variable()
                .min(-MAX_BLOCK_CAPACITY as i32)
                .max(MAX_BLOCK_CAPACITY as i32),
        );

        self.tx_hash_to_rank_variable
            .insert(tx_hash.clone(), rank_variable_definition);
        self.rank_variable_to_tx_hash
            .insert(rank_variable_definition, tx_hash.clone());

        (variable_definition, rank_variable_definition)
    }

    fn add_directed_tx_pair(&mut self, tx_a_hash: &String, tx_b_hash: &String) -> Variable {
        // if pair in the pairs set, skip
        let tx_pair = TxPair::new(tx_a_hash.clone(), tx_b_hash.clone());
        if self.tx_pair_to_variable.contains_key(&tx_pair) {
            return self.tx_pair_to_variable[&tx_pair];
        }

        // ensure that both endpoints are present
        self.add_tx(tx_a_hash);
        self.add_tx(tx_b_hash);

        // create the edge
        let edge = self.implication_graph.add_edge(
            self.tx_hash_to_vertex[tx_a_hash],
            self.tx_hash_to_vertex[tx_b_hash],
            tx_pair.clone(),
        );

        self.tx_pair_to_edge.insert(tx_pair.clone(), edge);
        self.edge_to_tx_pair.insert(edge, tx_pair.clone());

        // create a new variable
        let variable_definition: Variable = self.problem.add(variable().binary());
        self.tx_pair_to_variable
            .insert(tx_pair.clone(), variable_definition);
        self.variable_to_tx_pair
            .insert(variable_definition, tx_pair.clone());

        // add connectivity constraint: if tx_a -> tx_b, then var(tx_b) >= 2 * var(e(tx_a, tx_b)) - var(tx_a)

        let presence_var_and_rank_var_a = self.add_tx(tx_a_hash);
        let var_a = presence_var_and_rank_var_a.0;
        let rank_a = presence_var_and_rank_var_a.1;
        // if var is taken, it has non-zero rank
        self.good_lp_constraints.push(constraint!(rank_a >= var_a));

        let presence_var_and_rank_var_b = self.add_tx(tx_b_hash);
        let var_b = presence_var_and_rank_var_b.0;
        let rank_b = presence_var_and_rank_var_b.1;
        self.good_lp_constraints.push(constraint!(rank_b >= var_b));

        let var_e = self.tx_pair_to_variable[&tx_pair];
        let connectivity_constraint = constraint!(var_b >= 2 * var_e - var_a);
        self.good_lp_constraints.push(connectivity_constraint);

        // now we ensure that if the edge is taken, the ranks are ordered accordingly
        // note, intended relation: rank_b < rank_a if var_e == 1
        let M = MAX_BLOCK_CAPACITY as i32;
        self.good_lp_constraints.push(constraint!(
            2 * M * (1 - var_e) + 2 * M * (1 - var_a) + rank_a >= rank_b + 1
        ));

        var_e
    }

    fn add_tx_pair(&mut self, tx_a_hash: &String, tx_b_hash: &String) {
        // println!("Adding pair: {} -> {}", tx_a_hash, tx_b_hash);
        // println!("Adding pair: {} -> {}", tx_b_hash, tx_a_hash);

        let tx_pair_a_b = TxPair::new(tx_a_hash.clone(), tx_b_hash.clone());
        let tx_pair_b_a = TxPair::new(tx_b_hash.clone(), tx_a_hash.clone());

        // if both are in the set, skip
        if self.tx_pair_to_variable.contains_key(&tx_pair_a_b)
            && self.tx_pair_to_variable.contains_key(&tx_pair_b_a)
        {
            return;
        }

        let e_a_b = self.add_directed_tx_pair(tx_a_hash, tx_b_hash);
        let e_b_a = self.add_directed_tx_pair(tx_b_hash, tx_a_hash);

        let constraint = constraint!(e_a_b + e_b_a <= 1);

        // println!(
        //     "For {} {} added e_a_b = {:?}, e_b_a = {:?} constr: {:?}",
        //     tx_a_hash, tx_b_hash, e_a_b, e_b_a, constraint
        // );

        self.good_lp_constraints.push(constraint);
    }

    fn add_scored_variable(&mut self, var_name: &String, score: f64, beneficiar: &String) {
        let variable_definition: Variable = self.problem.add(variable().binary());
        self.var_nane_to_var
            .insert(var_name.clone(), variable_definition);
        self.var_to_var_name
            .insert(variable_definition, var_name.clone());

        self.var_name_to_reward.insert(var_name.clone(), score);

        // add to the objective
        self.objective += score * variable_definition;

        self.var_name_to_beneficiar
            .insert(var_name.clone(), beneficiar.clone());
    }

    // we want the scored variable to be 1 iff a set of size at least taken_number arrows is taken
    fn constrain_scored_variable_to_have_tx_pairs(
        &mut self,
        var_name: &String,
        tx_pairs: Vec<TxPair>,
        taken_number: usize,
    ) {
        // first, check that var_name is in the set, if not, error with "variable not defined"
        if !self.var_nane_to_var.contains_key(var_name) {
            panic!("Variable {} is not defined", var_name);
        }

        let scored_variable = self.var_nane_to_var[var_name];

        // ensure that all tx_pairs are in the set
        for tx_pair in &tx_pairs {
            self.add_tx_pair(&tx_pair.tx1, &tx_pair.tx2);
        }

        // form an expression
        // e1 + e2 + ... + en >= var_number * scored_variable
        let mut expression: Expression = 0.into();
        for tx_pair in &tx_pairs {
            expression += self.tx_pair_to_variable[tx_pair];
        }
        self.good_lp_constraints.push(constraint!(
            expression >= (taken_number as i32) * scored_variable
        ));
    }

    fn constrain_scored_variable_to_have_tx_hash(&mut self, var_name: &String, tx_hash: &String) {
        // first, check that var_name is in the set, if not, error with "variable not defined"
        if !self.var_nane_to_var.contains_key(var_name) {
            panic!("Variable {} is not defined", var_name);
        }

        let scored_variable = self.var_nane_to_var[var_name];

        // ensure that tx_hash is in the set
        self.add_tx(tx_hash);

        let tx_var = self.tx_hash_to_variable[tx_hash];
        self.good_lp_constraints
            .push(constraint!(tx_var >= scored_variable));
    }

    fn constrain_scored_variable_to_exclude_tx_hash(
        &mut self,
        var_name: &String,
        tx_hash: &String,
    ) {
        // first, check that var_name is in the set, if not, error with "variable not defined"
        if !self.var_nane_to_var.contains_key(var_name) {
            panic!("Variable {} is not defined", var_name);
        }

        let scored_variable = self.var_nane_to_var[var_name];

        // ensure that tx_hash is in the set, even though we want to exclude it!
        self.add_tx(tx_hash);

        let tx_var = self.tx_hash_to_variable[tx_hash];
        self.good_lp_constraints
            .push(constraint!(1 - tx_var >= scored_variable));
    }

    fn constraint_nonce_dependency_conflicts(&mut self, same_from_same_nonce: &Vec<String>) {
        // ensure node for each tx exists, and add <= 1 constraint
        let mut expression: Expression = 0.into();
        for tx_hash in same_from_same_nonce {
            self.add_tx(tx_hash);
            expression += self.tx_hash_to_variable[tx_hash];
        }

        self.good_lp_constraints.push(constraint!(expression <= 1));
    }

    fn constraint_nonce_dependency_implication(
        &mut self,
        head_tx: &String,
        tail_txs: &Vec<String>,
    ) {
        // first add the head variable

        let mut constraint_expression: Expression = 0.into();
        let head_var = self.add_tx(head_tx).0;
        constraint_expression -= head_var;

        for tail_tx in tail_txs {
            let tail_var = self.add_tx(tail_tx).0;
            constraint_expression += tail_var;
        }

        self.good_lp_constraints
            .push(constraint!(constraint_expression >= 0));
    }

    fn constraint_simple_cycle(&mut self, cycle: Vec<String>) {
        // (cycle[0], cycle[1]) + (cycle[1], cycle[2]) + ... + (cycle[n-1], cycle[0]) <= len(cycle) - 1
        // check that len(cycle) >= 2
        if cycle.len() < 2 {
            panic!("Cycle must have at least 2 elements");
        }

        if DEBUG_BLOCK_OPTIMIZER {
            println!("Removing cycle: {:?}", cycle);
        }

        let mut expression: Expression = 0.into();

        for i in 0..cycle.len() {
            let tx_a = &cycle[i];
            let tx_b = &cycle[(i + 1) % cycle.len()];

            self.add_tx_pair(tx_a, tx_b);
            expression += self.tx_pair_to_variable[&TxPair::new(tx_a.clone(), tx_b.clone())];
        }

        self.good_lp_constraints
            .push(constraint!(expression <= (cycle.len() as i32) - 1));
    }

    fn constrain_no_more_than_one_reward(&mut self, var_names: Vec<String>) {
        let mut expr: Expression = 0.into();
        for var_name in &var_names {
            if !self.var_nane_to_var.contains_key(var_name) {
                panic!("Variable {} is not defined", var_name);
            }
            let var = self.var_nane_to_var[var_name];
            expr += var;
        }

        self.good_lp_constraints.push(constraint!(expr <= 1));
    }

    fn solve(&mut self) -> Result<Vec<Vec<String>>, Box<dyn Error>> {
        // create a copy of the graph but undirrected

        // println!(
        //     "variable_to_tx_hash.len() = {}",
        //     self.variable_to_tx_hash.len()
        // );
        // println!(
        //     "variable_to_tx_pair.len() = {}",
        //     self.variable_to_tx_pair.len(),
        // );

        let mut cycle_iter = johnson_simple_cycles(&self.implication_graph, None);
        let mut cycle_iter_2 = johnson_simple_cycles(&self.implication_graph, None);

        let mut cycle_count = 0;
        // while let Some(cycle) = cycle_iter_2.next(&self.implication_graph) {
        //     cycle_count += 1;
        //     if cycle_count > 1_000_000 {
        //         break;
        //     }

        //     if cycle_count % 1000 == 0 {
        //         println!("Cycle count: {}", cycle_count);
        //     }
        // }

        // println!("Cycle count: {}", cycle_count);
        // if DEBUG_BLOCK_OPTIMIZER {}

        cycle_count = 1;
        while let Some(cycle) = cycle_iter.next(&self.implication_graph) {
            cycle_count += 1;
            if cycle_count > 0 {
                break;
            }

            // if let cycle <= 2 -> skip if we handle this on creating the graph
            if cycle.len() < 2 {
                continue;
            }
            let mut cycle_tx_hashs = Vec::new();
            for vertex in cycle {
                cycle_tx_hashs.push(self.vertex_to_tx_hash[&vertex].clone());
            }
            // println!("Removing cycle: {:?}", cycle_tx_hashs);
            self.constraint_simple_cycle(cycle_tx_hashs);
        }

        // now we can solve this problem
        let problem = mem::take(&mut self.problem);
        let mut pb: SCIPProblem = problem.maximise(&self.objective).using(good_lp::scip);
        // pb.as_inner().set_int_param("display/verblevel", 10);

        let mut max_gap = 0.0;
        SETTING_MAX_GAP_ALLOWED.with(|cell| {
            max_gap = cell.get();
        });

        pb = pb.set_option("limits/gap", max_gap);
        pb = pb.set_option("propagating/vbounds/detectcycles", true);
        pb = pb.set_option("presolving/boundshift/maxrounds", 10);

        // Take ownership of constraints
        // println!("Constraints: {:?}", self.good_lp_constraints);
        let constraints = mem::take(&mut self.good_lp_constraints);
        pb = pb.with_all(constraints);
        pb = pb.set_verbose(DEBUG_VERBOSE_SOLVE);

        // pb.set_verbose(DEBUG_VERBOSE_SOLVE);

        // pb.set_presolve() todo: return
        let solution = pb.solve();

        match &solution {
            Ok(sol) => {
                // print name of all constraints which were takenm,
                // iterate over var_nane_to_var and print those who are one
                // todo: add debug if

                if DEBUG_DETAILED_SOLUTION {
                    for (var_name, var) in &self.var_nane_to_var {
                        if sol.value(*var) > 0.5 {
                            println!(
                                "beneficiar: {} active: {} expected reward: {}",
                                &self.var_name_to_beneficiar[var_name],
                                var_name,
                                &self.var_name_to_reward[var_name]
                            );
                        }
                    }
                }

                // now we need to reconstruct the graph. For that, create a new graph, and put there
                // all vertices which were taken
                // all edges which were taken
                // get the topological order of the graph
                let mut answer_graph = DiGraph::new();
                let mut answer_tx_hash_to_vertex = HashMap::new();
                let mut answer_vertex_to_tx_hash = HashMap::new();

                for (variable, tx_hash) in &self.variable_to_tx_hash {
                    if sol.value(*variable) > 0.5 {
                        let vertex = answer_graph.add_node(tx_hash.clone());
                        answer_tx_hash_to_vertex.insert(tx_hash.clone(), vertex);
                        answer_vertex_to_tx_hash.insert(vertex, tx_hash.clone());
                    }
                }
                for (variable, tx_pair) in &self.variable_to_tx_pair {
                    if sol.value(*variable) > 0.5 {
                        let tx_a = &tx_pair.tx1;
                        let tx_b = &tx_pair.tx2;

                        if DEBUG_BLOCK_OPTIMIZER {
                            println!(
                                "Debug: {} -> {} (val({:?}) = {})",
                                tx_a,
                                tx_b,
                                variable,
                                sol.value(*variable)
                            );
                        }

                        let vertex_a = answer_tx_hash_to_vertex[tx_a];
                        let vertex_b = answer_tx_hash_to_vertex[tx_b];
                        answer_graph.add_edge(vertex_a, vertex_b, tx_pair.clone());
                    }
                }

                // debug print
                // get a cycle
                let mut cycle_iter = johnson_simple_cycles(&answer_graph, None);
                let mut cycles_report: Vec<Vec<String>> = Vec::new();
                let cycle_feedback_limit = 10000;
                let mut cycle_feedback_counter = 0;

                while let Some(cycle) = cycle_iter.next(&answer_graph) {
                    cycle_feedback_counter += 1;
                    if cycle_feedback_counter > cycle_feedback_limit {
                        break;
                    }

                    // println!("Cycle: {:?}", cycle);
                    let mut to_push = Vec::new();
                    for vertex in cycle {
                        to_push.push(answer_vertex_to_tx_hash[&vertex].clone());
                        // println!("{}", answer_vertex_to_tx_hash[&vertex]);
                    }
                    cycles_report.push(to_push);
                }
                if !cycles_report.is_empty() {
                    return Ok(cycles_report);
                }

                // now get the topological order
                let mut topological_order = toposort(&answer_graph, None).unwrap();
                topological_order.reverse();

                // now we can print the recommended order
                for vertex in topological_order {
                    println!("{}", answer_vertex_to_tx_hash[&vertex]);
                }

                // // and also recommended constraints
                // for (variable, var_name) in &self.var_to_var_name {
                //     if sol.value(*variable) > 0.5 {
                //         println!("Variable {} is taken", var_name);
                //     }
                // }
            }
            Err(e) => {
                println!("Error solving problem: {}", e);
            }
        }
        // return empty vector
        Ok(Vec::new())
    }
}

fn create_models() -> Result<(), Box<dyn Error>> {
    let args: Vec<String> = env::args().collect();
    let need_tikz = false;
    if args.len() < 2 {
        eprintln!("Usage: {} <path-to-csv-file>", args[0]);
        std::process::exit(1);
    }

    let csv_path = &args[1];

    let mut csv_path_pool: Option<String> = None;
    if args.len() > 2 {
        csv_path_pool = Some(args[2].to_string());
    }

    let mut tx_hash_to_from: HashMap<String, String> = HashMap::new();
    let mut tx_hash_to_nonce: HashMap<String, usize> = HashMap::new();

    if (csv_path_pool.is_some()) {
        let pool_rows = read_rows_from_csv::<AggregatePool, _>(csv_path_pool.unwrap())?;
        for row in pool_rows {
            // println!("Pool row: {:?}", row);
            tx_hash_to_from.insert(row.hash.clone(), row.from.clone());
            // parse usize form string
            let nonce: usize = row.nonce.parse::<usize>().unwrap();
            tx_hash_to_nonce.insert(row.hash.clone(), nonce);
        }
    }

    let max_gap = std::env::args()
        .nth(3)
        .and_then(|s| s.parse().ok())
        .unwrap_or(0.0);

    // Set the thread-local value
    SETTING_MAX_GAP_ALLOWED.with(|cell| {
        cell.set(max_gap);
    });

    // println!("Reading data from {}", csv_path);

    let blocks = reassemble_blocks(csv_path, &tx_hash_to_from, &tx_hash_to_nonce)?;

    // Collect all transactions into a HashSet
    let all_txs: HashSet<&Transaction> = blocks
        .iter()
        .flat_map(|block| block.transactions.iter())
        .collect();

    // Convert the HashSet to a Vec for indexing
    let all_txs_vec: Vec<&Transaction> = all_txs.into_iter().collect();
    let mut tx_hash_to_priority: HashMap<String, f64> = HashMap::new();
    for tx in &all_txs_vec {
        tx_hash_to_priority.insert(tx.tx_hash.clone(), tx.effective_gas_price.unwrap() as f64);
    }

    // Create mappings between transactions and indices
    let mut tx_to_idx: HashMap<&Transaction, u64> = HashMap::new();
    let mut idx_to_tx: HashMap<u64, &Transaction> = HashMap::new();
    for (i, tx) in all_txs_vec.iter().enumerate() {
        tx_to_idx.insert(*tx, i as u64);
        idx_to_tx.insert(i as u64, *tx);
    }

    // Example usage of positional encoding
    if !blocks.is_empty() && blocks.len() >= 2 {
        let first_block = &blocks[1];

        if !first_block.transactions.is_empty() {
            // Get the transaction that's definitely in the first block
            let example_tx = first_block.transactions.last().unwrap();

            // Find position in the transaction pool
            let pos_in_pool = all_txs_vec.iter().position(|&tx| tx == example_tx);
        }
    }

    let mut tx_to_if_rewards: HashMap<&String, Vec<IfReward>> = HashMap::new();

    // Train a model for each transaction
    if !all_txs_vec.is_empty() {
        for &tx in &all_txs_vec {
            match train_tx_model(tx, &blocks, &all_txs_vec) {
                Ok(spending_model) => {
                    let mut if_rewards: Vec<IfReward> = Vec::new();

                    // // todo: revert the debug
                    if spending_model.ordered_nbhd.len() > 1 {
                        if_rewards.extend(
                            spending_model_to_literal_blocks_restricted(&spending_model, &blocks), // .into_iter()
                                                                                                   // .take(1),
                        )
                    }

                    if_rewards.extend(
                        spending_model_to_if_rewards(&spending_model, &blocks), // .into_iter()
                                                                                // .filter(|if_reward| {
                                                                                //     if if_reward.constraints.len() < 4 {
                                                                                //         return true;
                                                                                //     }
                                                                                //     return false;
                                                                                // }),
                    );

                    // let if_rewards = spending_model_to_if_rewards(&spending_model, &blocks);

                    if DEBUG_PRINT_IF_REWARDS {
                        for ir in &if_rewards {
                            println!("IF reward: {}", ir);
                        }
                    }
                    tx_to_if_rewards.insert(&tx.tx_hash, if_rewards);

                    if need_tikz {
                        // get count for important features
                        let neighborhood_size = spending_model.ordered_nbhd.len();
                        if neighborhood_size > 0 {
                            let path_to_create = format!("texs/{}.tex", tx.tx_hash);
                            let mut tikz: File = File::create(path_to_create).unwrap();
                            tikz.write_all(
                                spending_model
                                    .model
                                    .export_to_tikz()
                                    .with_legend()
                                    .to_string()
                                    .as_bytes(),
                            )
                            .unwrap();
                        }
                    }
                }
                Err(e) => println!("Error training model for transaction {}: {}", tx.tx_hash, e),
            }
        }
    }

    // now it's time to create a solver instance

    let mut cycles_from_previous_iteration: Vec<Vec<String>> = Vec::new();
    let mut iter_count = 0;
    // for each transaction, register a set of constraints
    loop {
        let mut block_optimizer = BlockOptimizer::new();

        let mut from_address_to_txs: HashMap<String, Vec<Transaction>> = HashMap::new();

        for &tx in &all_txs_vec {
            // here need to add nonce dependencties
            let _from = &tx.from_address.clone();
            // assert that from is not empty
            assert!(!_from.is_empty());

            // check if present
            if from_address_to_txs.contains_key(_from) {
                // append
                from_address_to_txs
                    .get_mut(_from)
                    .unwrap()
                    .push((*tx).clone());
            } else {
                // create new
                from_address_to_txs.insert(_from.clone(), vec![(*tx).clone()]);
            }
        }
        // now let's print all the from addreses with more than one entries
        for (from, txs) in &from_address_to_txs {
            if DEBUG_NONCE_GROUPS {
                println!("from_address_to_txs from: {}", from);
                for tx in txs {
                    println!("\t{}", tx);
                }
            }

            // first, let's sort
            let mut txs_sorted = txs.clone();
            txs_sorted.sort_by(|a, b| a.nonce.cmp(&b.nonce));
            // and now let's group into vector of vectors with same nonces
            let mut txs_grouped: Vec<Vec<Transaction>> = Vec::new();
            let mut current_group: Vec<Transaction> = Vec::new();
            let mut current_nonce = txs_sorted[0].nonce;
            for tx in txs_sorted {
                if tx.nonce == current_nonce {
                    current_group.push(tx.clone());
                } else {
                    txs_grouped.push(current_group);
                    current_group = vec![tx.clone()];
                    current_nonce = tx.nonce;
                }
            }
            txs_grouped.push(current_group);

            if DEBUG_NONCE_GROUPS {
                for group in &txs_grouped {
                    println!("Group of 1: {}", from);
                    for tx in group {
                        println!("tx: {}, nonce: {}", tx.tx_hash, tx.nonce);
                    }
                    println!("---------")
                }
            }

            // now let's print the groups
            // for group in &txs_grouped {
            // need enumerate
            for (pos, group) in txs_grouped.iter().enumerate() {
                if group.len() > 1 {
                    block_optimizer.constraint_nonce_dependency_conflicts(
                        &group
                            .iter()
                            .map(|tx| tx.tx_hash.clone())
                            .collect::<Vec<String>>(),
                    );
                }

                if DEBUG_DETAILED_SOLUTION && group.len() > 1 {
                    println!("Group of 2: {}", from);
                    for tx in group {
                        println!(
                            "hash {}: nonce {}, from {}",
                            tx.tx_hash, tx.nonce, tx.from_address
                        );
                    }
                    println!("---------")
                }

                if pos > 0 {
                    // for each element in the group, constraint it to follow at least one elemnt from the previous group
                    let prev_group = &txs_grouped[pos - 1];
                    let prev_group_hashes = prev_group
                        .iter()
                        .map(|tx| tx.tx_hash.clone())
                        .collect::<Vec<String>>();

                    for elem in group {
                        if DEBUG_NONCE_GROUPS {
                            println!(
                                "Add nonce implications: {} -> {:?}",
                                elem.tx_hash, prev_group_hashes
                            );
                        }
                        block_optimizer.constraint_nonce_dependency_implication(
                            &elem.tx_hash,
                            &prev_group_hashes,
                        );
                    }
                }
            }
        }

        // exit here for now
        // std::process::exit(0);

        iter_count += 1;
        for (tx, if_rewards) in &tx_to_if_rewards {
            let mut unique_names: Vec<String> = Vec::new();
            for if_reward in if_rewards {
                let unique_name = if_reward.get_unique_name();
                unique_names.push(unique_name.clone());
                let reward = if_reward.reward;
                let effective_reward = (reward / 1e4) * (tx_hash_to_priority[*tx] / 1e4);

                // println!("Effective reward for {} is {}", tx, effective_reward);
                // TODO: set actual reward
                block_optimizer.add_scored_variable(&unique_name, effective_reward, &(**tx));

                for constraint in &if_reward.constraints {
                    match constraint.constraint_type {
                        Inclusion::Included => {
                            let tx_included = &constraint.head.tx_hash;
                            block_optimizer.constrain_scored_variable_to_have_tx_hash(
                                &unique_name,
                                &tx_included,
                            );
                        }
                        Inclusion::Excluded => {
                            let tx_excluded = &constraint.head.tx_hash;
                            block_optimizer.constrain_scored_variable_to_exclude_tx_hash(
                                &unique_name,
                                &tx_excluded,
                            );
                        }
                        Inclusion::AfterSome => {
                            let main_tx_hash = &constraint.head.tx_hash;
                            let taken_pairs: Vec<TxPair> = constraint
                                .tail
                                .iter()
                                .map(|tx| TxPair::new(main_tx_hash.clone(), tx.tx_hash.clone()))
                                .collect();
                            block_optimizer.constrain_scored_variable_to_have_tx_pairs(
                                &unique_name,
                                taken_pairs,
                                constraint.n as usize,
                            );
                        }
                        Inclusion::BeforeSome => {
                            // same thing, but reverse the order
                            let main_tx_hash = &constraint.head.tx_hash;
                            let taken_pairs: Vec<TxPair> = constraint
                                .tail
                                .iter()
                                .map(|tx| TxPair::new(tx.tx_hash.clone(), main_tx_hash.clone()))
                                .collect();
                            block_optimizer.constrain_scored_variable_to_have_tx_pairs(
                                &unique_name,
                                taken_pairs,
                                constraint.n as usize,
                            );
                        }
                    }
                }
            }
            block_optimizer.constrain_no_more_than_one_reward(unique_names);
        }
        // now add those cycles
        for cycle in &cycles_from_previous_iteration {
            block_optimizer.constraint_simple_cycle(cycle.clone());
        }

        // print!("Solving the problem...");
        let cycles_feedback = block_optimizer.solve().unwrap();
        if cycles_feedback.is_empty() {
            // println!("No cycles found");
            break;
        } else {
            println!(
                "c Cycles found: {:?}, going to the {} iter",
                cycles_feedback[0], iter_count
            );
            cycles_from_previous_iteration.extend(cycles_feedback);
            continue;
        }
    }

    Ok(())
}

// create enum with INLCUDED, EXCLUDED, AFTER_SOME, BEFORE_SOME
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Inclusion {
    Included,
    Excluded,
    AfterSome,
    BeforeSome,
}

#[derive(Debug, Clone)]
struct Constraint {
    pub constraint_type: Inclusion,
    pub head: Transaction,
    pub tail: Vec<Transaction>,
    pub n: u64,
}

impl Constraint {
    fn new(constraint_type: Inclusion, head: Transaction, tail: Vec<Transaction>, n: u64) -> Self {
        Self {
            constraint_type,
            head,
            tail,
            n,
        }
    }
}

// Implement Display for Constraint
impl fmt::Display for Constraint {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        // Format head transaction
        write!(f, "IF({}", self.head.tx_hash)?;

        // Format constraint type
        match self.constraint_type {
            Inclusion::AfterSome => write!(f, " -> AFTER_SOME({}; ", self.n)?,
            Inclusion::BeforeSome => write!(f, " <- BEFORE_SOME({}; ", self.n)?,
            Inclusion::Included => write!(f, " ✓ INCLUDED)")?,
            Inclusion::Excluded => write!(f, " x EXCLUDED)")?,
        }

        // Format the tail transactions with brackets
        if (Inclusion::BeforeSome == self.constraint_type)
            || (Inclusion::AfterSome == self.constraint_type)
        {
            for (i, tx) in self.tail.iter().enumerate() {
                if i > 0 {
                    write!(f, ";")?;
                }
                write!(f, "{}", tx.tx_hash)?;
            }
            write!(f, ")")?;
        }

        Ok(())
    }
}

fn test_constraint(constr: &Constraint, block: &Block) -> bool {
    match constr.constraint_type {
        Inclusion::Included => block.get_transaction_index(&constr.head.tx_hash).is_some(),
        Inclusion::Excluded => block.get_transaction_index(&constr.head.tx_hash).is_none(),
        Inclusion::AfterSome => {
            // count how many times the constraint is applies
            let mut constraint_sat_count = 0;
            for tx in &constr.tail {
                constraint_sat_count += block.check_a_implies_b(&constr.head, tx) as u64;
            }
            constraint_sat_count >= constr.n
        }
        Inclusion::BeforeSome => {
            // count how many times the constraint is applies
            let mut constraint_sat_count = 0;
            for tx in &constr.tail {
                constraint_sat_count += block.check_a_implies_b(tx, &constr.head) as u64;
            }
            constraint_sat_count >= constr.n
        }
    }
}

fn test_constraints(constraints: &[Constraint], block: &Block) -> bool {
    constraints
        .iter()
        .all(|constr| test_constraint(constr, block))
}

fn test_constraints_debug(constraints: &[Constraint], block: &Block) -> bool {
    let print_enabled = block.order == "56aafbff".to_string();

    if print_enabled {
        println!("Debug for block: {}", block);
        println!("Constraints: {:?}", constraints);
    }

    let res = constraints
        .iter()
        .all(|constr| test_constraint(constr, block));

    if print_enabled {
        if !res {
            println!("Failed constraints");
            for costr in constraints {
                let check = test_constraint(costr, block);
                println!("Constraint: {}, check: {}", costr, check);
            }
        } else {
            println!("Matched???")
        }
    }

    res
}

fn tx_a_taken(tx: &Transaction) -> Constraint {
    Constraint::new(Inclusion::Included, tx.clone(), vec![], 0)
}
fn tx_a_excluded(tx: &Transaction) -> Constraint {
    Constraint::new(Inclusion::Excluded, tx.clone(), vec![], 0)
}
fn tx_a_implies_tx_b(a: &Transaction, b: &Transaction) -> Constraint {
    Constraint::new(Inclusion::AfterSome, a.clone(), vec![b.clone()], 1)
}
fn tx_a_implies_some_taken(
    a: &Transaction,
    taken: &[&Transaction],
    taken_at_least: u64,
) -> Constraint {
    Constraint::new(
        Inclusion::AfterSome,
        a.clone(),
        taken.iter().map(|&tx| tx.clone()).collect(),
        taken_at_least,
    )
}
fn tx_a_implies_some_excluded(
    a: &Transaction,
    excluded: &[&Transaction],
    excluded_at_least: u64,
) -> Constraint {
    Constraint::new(
        Inclusion::BeforeSome,
        a.clone(),
        excluded.iter().map(|&tx| tx.clone()).collect(),
        excluded_at_least,
    )
}

#[derive(Debug, Clone)]
struct IfReward {
    pub constraints: Vec<Constraint>,
    // we use reward = mean - stdev, where mean is taken over all executed blocks for the given set of constraints.
    // We want to maximize the revenue keeping the risks low
    pub reward: f64,
    pub stdev: f64,
    pub mean: f64,
    pub unique_name: String,
    pub tx_hash_initiator: Option<String>,
}

impl IfReward {
    fn new(constraints: Vec<Constraint>, reward: f64) -> Self {
        Self {
            constraints,
            reward,
            stdev: 0.0,
            mean: 0.0,
            unique_name: Uuid::new_v4().to_string(),
            tx_hash_initiator: None,
        }
    }
    // set rewards
    fn set_reward(&mut self, reward: f64) {
        self.reward = reward;
    }
    // add constraint
    fn add_constraint(&mut self, constraint: &Constraint) {
        self.constraints.push(constraint.clone());
    }
    fn from_mean_stdev(mean: f64, stdev: f64, lambda: f64, multiplier: f64) -> Self {
        Self {
            constraints: Vec::new(),
            reward: (mean - lambda * stdev) * multiplier,
            stdev,
            mean,
            unique_name: Uuid::new_v4().to_string(),
            tx_hash_initiator: None,
        }
    }
    fn set_initiator(&mut self, tx_hash: &str) {
        self.tx_hash_initiator = Some(tx_hash.to_string());
    }

    fn get_unique_name(&self) -> String {
        self.unique_name.clone()
    }
}

// Implement Display for IfReward
impl fmt::Display for IfReward {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        // Format: Var(uuid): IF[Constraint, Reward]
        write!(f, "Var({}): COND[", self.unique_name)?;

        // Add constraints
        for (i, constraint) in self.constraints.iter().enumerate() {
            if i > 0 {
                write!(f, " && ")?;
            }
            write!(f, "{}", constraint)?;
        }

        // Add reward
        write!(f, ", {}]", self.reward)?;
        // display mean, std and initiator
        write!(
            f,
            ", mean: {}, stdev: {}, initiator: {:?}",
            self.mean, self.stdev, self.tx_hash_initiator
        )?;

        Ok(())
    }
}

// signed infinity
const INF: i64 = 1000_000_000; // we will never have such big pools, right?
struct Segment {
    pub left: i64,
    pub right: i64,
}

impl fmt::Display for Segment {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.is_empty() {
            write!(f, "∅")
        } else if self.left == -INF {
            write!(f, "(-∞, {}]", self.right)
        } else if self.right == INF {
            write!(f, "[{}, ∞)", self.left)
        } else {
            write!(f, "[{}, {}]", self.left, self.right)
        }
    }
}

impl Segment {
    // segments are closed, as they are int valued, if need to create open, just reduce by one.
    fn new(left: i64, right: i64) -> Self {
        Self { left, right }
    }
    fn is_empty(&self) -> bool {
        self.left > self.right
    }
    fn closed_segment(left: i64, right: i64) -> Self {
        Self { left, right }
    }
    fn open_segment(left: i64, right: i64) -> Self {
        Self {
            left: left + 1,
            right: right - 1,
        }
    }
    fn left_open_segment(left: i64, right: i64) -> Self {
        Self {
            left: left + 1,
            right,
        }
    }
    fn right_open_segment(left: i64, right: i64) -> Self {
        Self {
            left,
            right: right - 1,
        }
    }
    fn left_open_ray(left: i64) -> Self {
        Self {
            left: left + 1,
            right: INF,
        }
    }
    fn left_closed_ray(left: i64) -> Self {
        Self { left, right: INF }
    }
    fn right_open_ray(right: i64) -> Self {
        Self {
            left: -INF,
            right: right - 1,
        }
    }
    fn right_closed_ray(right: i64) -> Self {
        Self { left: -INF, right }
    }
    fn full_line() -> Self {
        Self {
            left: -INF,
            right: INF,
        }
    }
    fn intersection(&self, other: &Segment) -> Self {
        let left = self.left.max(other.left);
        let right = self.right.min(other.right);
        Self { left, right }
    }
    fn node_count(&self) -> i64 {
        if self.is_empty() {
            return 0;
        } else if (self.left == -INF) || (self.right == INF) {
            return INF;
        } else {
            return self.right - self.left + 1;
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Sign {
    GEQ,
    NEQ,
    LEQ,
}

#[derive(Debug, Clone)]
struct TreeBranch {
    pub tx_hash: String,
    pub features: Vec<String>,
    pub features_idx: Vec<usize>,
    pub thresholds: Vec<i64>,
    pub signs: Vec<Sign>,
    pub ans: usize,
}

impl TreeBranch {
    fn new(tx_hash: String) -> Self {
        Self {
            tx_hash,
            features: vec![],
            features_idx: vec![],
            thresholds: vec![],
            signs: vec![],
            ans: 0,
        }
    }
}

// display tree branch as a string of inequalities:
// (feature1 >= threshold1) && (feature2 != threshold2) && (feature3 <= threshold3) -> ans

impl fmt::Display for TreeBranch {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let mut s = String::new();
        // write that it's for the tx_hash
        s.push_str(&format!("Rule(tx_hash): {}\n", self.tx_hash));
        for i in 0..self.features.len() {
            if i > 0 {
                s.push_str(" &&\n");
            }
            let sign = match self.signs[i] {
                Sign::GEQ => ">=",
                Sign::NEQ => "!=",
                Sign::LEQ => "<=",
            };
            s.push_str(&format!(
                "({}(idx: {}) {} {})",
                self.features[i], self.features_idx[i], sign, self.thresholds[i]
            ));
        }
        write!(f, "{} -> {}", s, self.ans)
    }
}

fn traverse_tree(
    node: &TreeNode<f64, usize>,
    branches: &mut Vec<TreeBranch>,
    accum: &mut TreeBranch,
) {
    // if node is leaf, then add the branch to the branches
    if (node.is_leaf()) {
        accum.ans = node.prediction().unwrap();
        branches.push(accum.clone());
        return;
    }

    // if node is not leaf, then add the current node to the accum and traverse left and right
    let feature = node.feature_name().unwrap();

    let threshold = node.split().1;

    // this for the case 1.0 -> 1.0, we need 2.0 as the inequality is strict
    let mut threshold_round_up = (threshold).ceil();
    if threshold_round_up - threshold < 1e-8 {
        threshold_round_up += 1.0;
    }

    let threshold_round_down = threshold.floor();

    // for left, we have FEATURE <= THRESHOLD
    // for right we haev FEATURE > THRESHOLD

    accum.features.push(node.feature_name().unwrap().clone());
    accum.features_idx.push(node.split().0);
    accum.thresholds.push(threshold_round_down.round() as i64);
    accum.signs.push(Sign::LEQ);
    let left_child: &TreeNode<f64, usize> = node.children()[0].as_ref().unwrap();
    traverse_tree(left_child, branches, accum);
    accum.features.pop();
    accum.features_idx.pop();
    accum.thresholds.pop();
    accum.signs.pop();

    let right_child: &TreeNode<f64, usize> = node.children()[1].as_ref().unwrap();
    accum.features.push(node.feature_name().unwrap().clone());
    accum.features_idx.push(node.split().0);
    accum.thresholds.push(threshold_round_up.round() as i64);
    accum.signs.push(Sign::GEQ);
    traverse_tree(right_child, branches, accum);
    accum.features.pop();
    accum.features_idx.pop();
    accum.thresholds.pop();
    accum.signs.pop();
}

fn a_happens_before_b(a: &Segment, b: &Segment, tol: i64) -> bool {
    // tol allow to handle the cases of "almost" non-intersecting phragments,
    // it often happens that the decision tree has the rulst
    // tx_a \in (-inf, -5]
    // tx_b \in [-6, +inf)
    // this means that tx_a almost goes before tx_b, but the case [tx_a, tx_b] is not common for the dataset

    a.right - tol < b.left
}

fn a_happens_after_b(a: &Segment, b: &Segment, tol: i64) -> bool {
    a_happens_before_b(b, a, tol)
}

fn spending_model_to_literal_blocks(
    spending_model: &TxSpendingModel,
    blocks: &[Block],
) -> Vec<IfReward> {
    // recording literal orders in case of huge uncertainty
    let tx_hash_to_tx = spending_model
        .ordered_nbhd
        .iter()
        .map(|tx| (tx.tx_hash.clone(), tx.clone()))
        .collect::<HashMap<String, Transaction>>();

    let mut extracted_constraints: Vec<Vec<Constraint>> = Vec::new();
    let mut known_rewards: Vec<f64> = Vec::new();

    let mut if_rewards: Vec<IfReward> = Vec::new();

    for block in blocks {
        let main_tx = spending_model.tx.clone();
        let main_tx_hash = main_tx.tx_hash.clone();

        let tx_in_the_block = block.get_transaction_by_hash(&main_tx_hash);
        if tx_in_the_block.is_none() {
            continue;
        }

        let main_tx_pos = block.get_transaction_index(&main_tx_hash).unwrap() as usize;

        let mut neighborhood_ordering_constraints: Vec<Constraint> = vec![];
        // now let's iterate through the transactions and say that they must be included in the exact order

        let n: usize = block.transactions.len();

        for i in 1..n {
            // for j in 0..i {
            let tx_a = &block.transactions[i];
            let tx_b = &block.transactions[i - 1];
            neighborhood_ordering_constraints.push(tx_a_implies_tx_b(tx_a, tx_b));
            neighborhood_ordering_constraints.push(tx_a_taken(tx_a));
            neighborhood_ordering_constraints.push(tx_a_taken(tx_b));
            // }
        }

        // for (i, tx) in block.transactions.iter().enumerate() {
        //     if (i == 0) {
        //         continue;
        //     }
        //     let prev_tx = &block.transactions[i - 1];
        //     neighborhood_ordering_constraints.push(tx_a_implies_tx_b(tx, prev_tx));
        //     // also that tx is taken
        //     neighborhood_ordering_constraints.push(tx_a_taken(tx));
        // }

        let avg_reward = tx_in_the_block.unwrap().gas_used.unwrap() as f64;
        let std_dev = 0.0;

        // create the new if reward
        let mut ir = IfReward::from_mean_stdev(avg_reward, std_dev, 1.0, 1.0);
        for constr in &neighborhood_ordering_constraints {
            ir.add_constraint(constr);
        }
        ir.set_initiator(&main_tx_hash);
        if_rewards.push(ir);
    }

    // ir.reward -> max
    // let max_reward = if_rewards
    //     .iter()
    //     .map(|ir| ir.reward)
    //     .max_by(|a, b| a.partial_cmp(b).unwrap())
    //     .unwrap();

    // // take only max_reward - 1 or more
    // let ans = if_rewards
    //     .iter()
    //     .filter(|ir| ir.reward >= max_reward - 1.0)
    //     .cloned()
    //     .collect();

    if_rewards
}

fn spending_model_to_literal_blocks_restricted(
    spending_model: &TxSpendingModel,
    blocks: &[Block],
) -> Vec<IfReward> {
    // recording literal orders in case of huge uncertainty
    let tx_hash_to_tx = spending_model
        .ordered_nbhd
        .iter()
        .map(|tx| (tx.tx_hash.clone(), tx.clone()))
        .collect::<HashMap<String, Transaction>>();

    let mut extracted_constraints: Vec<Vec<Constraint>> = Vec::new();
    let mut known_rewards: Vec<f64> = Vec::new();

    let mut if_rewards: Vec<IfReward> = Vec::new();

    for block in blocks {
        let main_tx = spending_model.tx.clone();

        let main_tx_hash = main_tx.tx_hash.clone();

        let tx_in_the_block = block.get_transaction_by_hash(&main_tx_hash);
        if tx_in_the_block.is_none() {
            continue;
        }

        let nbhd = &spending_model
            .ordered_nbhd
            .iter()
            .map(|tx| tx.tx_hash.clone())
            .collect::<HashSet<String>>();

        let mut nbhd_in_block: Vec<Transaction> = Vec::new();

        for tx in block.transactions.iter() {
            if nbhd.contains(&tx.tx_hash) {
                nbhd_in_block.push(tx.clone());
            }
        }
        let main_tx_idx_in_nbhd = nbhd_in_block
            .iter()
            .position(|tx| &tx.tx_hash == &main_tx_hash)
            .unwrap();

        let mut neighborhood_ordering_constraints: Vec<Constraint> = vec![];
        // now let's iterate through the transactions and say that they must be included in the exact order

        for i in 1..nbhd_in_block.len() {
            if i <= main_tx_idx_in_nbhd {
                let tx_before = &nbhd_in_block[i - 1];
                let tx_now = &nbhd_in_block[i];
                neighborhood_ordering_constraints.push(tx_a_implies_tx_b(tx_now, tx_before));
                neighborhood_ordering_constraints.push(tx_a_taken(tx_now));
                neighborhood_ordering_constraints.push(tx_a_taken(tx_before));
            } else {
                let tx_after = &nbhd_in_block[i];
                neighborhood_ordering_constraints.push(tx_a_implies_tx_b(tx_after, &main_tx)); // but not strictly, we don't require 
                // tx_after to be taken
            }
        }

        let avg_reward = tx_in_the_block.unwrap().gas_used.unwrap() as f64;
        let std_dev = 0.0;

        // create the new if reward
        let mut ir = IfReward::from_mean_stdev(avg_reward, std_dev, 1.0, 1.0);
        for constr in &neighborhood_ordering_constraints {
            ir.add_constraint(constr);
        }
        ir.set_initiator(&main_tx_hash);
        if_rewards.push(ir);
    }

    // sort first by the reward, decreasing, then by the neighborhood size, increasing

    if_rewards.sort_by(|a, b| {
        if a.reward > b.reward {
            return Ordering::Less;
        } else if a.reward < b.reward {
            return Ordering::Greater;
        } else {
            let a_nbhd_size = a.constraints.len();
            let b_nbhd_size = b.constraints.len();
            if a_nbhd_size < b_nbhd_size {
                return Ordering::Less;
            } else if a_nbhd_size > b_nbhd_size {
                return Ordering::Greater;
            } else {
                return Ordering::Equal;
            }
        }
    });

    // now take only 10 top
    if_rewards.truncate(TAKE_TOP_K_OF_THE_LOCAL_BEST as usize);

    if_rewards
}

fn spending_model_to_if_rewards(
    spending_model: &TxSpendingModel,
    blocks: &[Block],
) -> Vec<IfReward> {
    // tx_hash_to_tx
    let tx_hash_to_tx = spending_model
        .ordered_nbhd
        .iter()
        .map(|tx| (tx.tx_hash.clone(), tx.clone()))
        .collect::<HashMap<String, Transaction>>();

    let mut if_rewards: Vec<IfReward> = Vec::new();

    // here we need to traverse the decision tree and create the constraints
    let tree_node = spending_model.model.root_node();

    let mut branches: Vec<TreeBranch> = Vec::new();
    let mut accum = TreeBranch::new(spending_model.tx.tx_hash.clone());

    traverse_tree(&tree_node, &mut branches, &mut accum);

    let mut extracted_constraints: Vec<Vec<Constraint>> = Vec::new();
    // print the branches
    for branch in &branches {
        let print_condition = branch.features.len() > 0 && DEBUG_SPENDING_MODEL_TO_IF_REWARDS;

        if print_condition {
            println!("\n--------------------------------------\n{}", branch);
        }

        // now for each constraint we need to do
        let mut feature: Vec<String> = vec![];
        let mut left_pos: Vec<i64> = vec![];
        let mut right_pos: Vec<i64> = vec![];
        let mut feature_to_idx: HashMap<String, usize> = HashMap::new();

        for i in 0..branch.features.len() {
            let curr_hash = branch.features[i].clone();
            // if curr_hash is hash and not in the dict, add it
            if !feature_to_idx.contains_key(&curr_hash) {
                feature_to_idx.insert(curr_hash.clone(), feature.len());
                feature.push(curr_hash.clone());
                left_pos.push(-INF);
                right_pos.push(INF);
            }

            let curr_threshold = branch.thresholds[i];
            let curr_sign = branch.signs[i];

            match curr_sign {
                Sign::GEQ => {
                    if curr_threshold > left_pos[feature_to_idx[&curr_hash]] {
                        left_pos[feature_to_idx[&curr_hash]] = curr_threshold;
                    }
                }
                Sign::LEQ => {
                    if curr_threshold < right_pos[feature_to_idx[&curr_hash]] {
                        right_pos[feature_to_idx[&curr_hash]] = curr_threshold;
                    }
                }
                Sign::NEQ => {
                    // must never happen
                    panic!("NEQ sign is not supported");
                }
            }
        }
        // now we are finally change the sign for non "sum"

        for i in 0..feature.len() {
            if feature[i] != "sum" {
                std::mem::swap(&mut left_pos[i], &mut right_pos[i]);
                left_pos[i] = -left_pos[i];
                right_pos[i] = -right_pos[i];
            }
        }

        if print_condition {
            println!("Collected segments: ");
            for i in 0..feature.len() {
                println!(
                    "{}: {}",
                    feature[i],
                    Segment::new(left_pos[i], right_pos[i])
                );
            }
        }

        // now we can infer the rules
        let mut neighborhood_ordering_constraints: Vec<Constraint> = vec![];
        let mut have_at_least_some_constraint: Option<Constraint>;
        let mut have_at_most_some_constraint: Option<Constraint>;
        let mut excluded_hashes: HashSet<String> = HashSet::new();

        let main_tx = spending_model.tx.clone();
        let main_tx_hash = main_tx.tx_hash.clone();
        let SEGMENT_COMPARE_TOLERANCE = 0;

        // first add that the main_tx is taken
        neighborhood_ordering_constraints.push(tx_a_taken(&main_tx));

        for feature_a_idx in 0..feature.len() {
            let feature_a_name: &String = &feature[feature_a_idx];
            let feature_a_seg = Segment::new(left_pos[feature_a_idx], right_pos[feature_a_idx]);

            if feature_a_name == "sum" {
                // now we need to handle two caes, if "sum" has finite lower and upper bound
                // lower bound implies LessThan constraint
                // upper bound implies GreaterThan constraint
                if feature_a_seg.left >= 1 {
                    let constraint = tx_a_implies_some_taken(
                        &main_tx,
                        spending_model
                            .ordered_nbhd
                            .iter()
                            .filter(|tx| tx.tx_hash != main_tx_hash)
                            .collect::<Vec<&Transaction>>()
                            .as_slice(),
                        feature_a_seg.left as u64,
                    );
                    have_at_least_some_constraint = Some(constraint.clone());
                    neighborhood_ordering_constraints.push(constraint.clone());
                }
                if feature_a_seg.right < INF {
                    let excluded_number = max(0, feature_a_seg.right);
                    let neighborhood_size = (spending_model.ordered_nbhd.len()) as i64;
                    // so sum <= excluded_number means that at least (neighborhood - excluded_number) are excluded
                    let to_exclude = max((neighborhood_size - excluded_number - 1), 0); // -1 because we inlude the tx as its neighbor

                    let constraint = tx_a_implies_some_excluded(
                        &main_tx,
                        spending_model
                            .ordered_nbhd
                            .iter()
                            .filter(|tx| tx.tx_hash != main_tx_hash)
                            .collect::<Vec<&Transaction>>()
                            .as_slice(),
                        to_exclude as u64,
                    );
                    have_at_most_some_constraint = Some(constraint.clone());
                    neighborhood_ordering_constraints.push(constraint.clone());
                }
            } else {
                let tx_a_hash = feature_a_name;
                let tx_a = tx_hash_to_tx[tx_a_hash].clone();

                // if segment is empty, we continue
                if feature_a_seg.is_empty() {
                    continue;
                }

                if feature_a_seg.left >= -1
                    || (feature_a_seg.right >= INF - 1 && feature_a_seg.left != -INF)
                {
                    // effectively, means that a must go after the main tx, and we don't care about it anymore
                    let constraint = tx_a_implies_some_excluded(&main_tx, &[&tx_a], 1);
                    neighborhood_ordering_constraints.push(constraint);
                    continue;
                }
                // now we can say that tx_a is included after main tx
                let constraint = tx_a_implies_tx_b(&main_tx, &tx_a);
                neighborhood_ordering_constraints.push(constraint);

                for feature_b_idx in (feature_a_idx + 1)..feature.len() {
                    let feature_b_name = &feature[feature_b_idx];
                    if feature_b_name == "sum" {
                        // we handle this in the outer loop
                        continue;
                    }

                    let tx_b_hash = feature_b_name;
                    let tx_b = tx_hash_to_tx[tx_b_hash].clone();
                    let feature_b_seg =
                        Segment::new(left_pos[feature_b_idx], right_pos[feature_b_idx]);

                    if feature_b_seg.is_empty() {
                        continue;
                    }

                    if a_happens_after_b(&feature_a_seg, &feature_b_seg, SEGMENT_COMPARE_TOLERANCE)
                    {
                        let constraint: Constraint = tx_a_implies_tx_b(&tx_a, &tx_b);
                        neighborhood_ordering_constraints.push(constraint);
                    } else if a_happens_before_b(
                        &feature_a_seg,
                        &feature_b_seg,
                        SEGMENT_COMPARE_TOLERANCE,
                    ) {
                        let constraint = tx_a_implies_tx_b(&tx_b, &tx_a);
                        neighborhood_ordering_constraints.push(constraint);
                    }
                }
            }
        }

        if print_condition {
            println!(
                "Collected constraints: (len = {})",
                neighborhood_ordering_constraints.len()
            );
        }

        // now we can print the collected constraints
        if print_condition {
            for constr in &neighborhood_ordering_constraints {
                println!("{}", constr);
            }
        }

        if print_condition {
            println!("Expected gas used: {}", branch.ans);
        }

        // now we can iterate over the blocks and test the constraints
        let mut real_revards: Vec<u64> = vec![];
        for block in blocks.iter() {
            if test_constraints(&neighborhood_ordering_constraints, block) {
                let tx_in_block = block.get_transaction_by_hash(&main_tx_hash);
                if let Some(tx) = tx_in_block {
                    real_revards.push(tx.gas_used.unwrap_or(0));
                }
            }
        }
        if print_condition {
            println!("Real rewards: {:?}", real_revards);
        }

        if real_revards.len() >= DEF_POPULATED_BRANCH {
            // compute avg
            let avg_reward: f64 =
                real_revards.iter().sum::<u64>() as f64 / real_revards.len() as f64;
            let std_dev: f64 = real_revards
                .iter()
                .map(|&x| (x as f64 - avg_reward).powi(2))
                .sum::<f64>()
                .sqrt()
                / real_revards.len() as f64;

            if print_condition {
                println!("Avg reward: {}", avg_reward);
                println!("Std dev: {}", std_dev);
            }

            let number_of_constraints = neighborhood_ordering_constraints.len();
            let number_of_constraints_to_multiplier =
                vec![1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.1, 0.1];

            let multiplier = *number_of_constraints_to_multiplier
                .get(number_of_constraints)
                .unwrap_or(&0.1);

            // create the new if reward
            let mut ir = IfReward::from_mean_stdev(avg_reward, std_dev, 1.0, 1.0);
            for constr in &neighborhood_ordering_constraints {
                ir.add_constraint(constr);
            }
            ir.set_initiator(&main_tx_hash);

            // add ir to the answer
            if_rewards.push(ir);
        }

        // push all the constraints
        extracted_constraints.push(neighborhood_ordering_constraints.clone());
    }

    // report blocks which did'n fit any branches (which is probably a bug)

    if true {
        for block in blocks.iter() {
            let mut found = false;
            for constr in extracted_constraints.clone() {
                if test_constraints(&constr, block) {
                    // if block
                    //     .get_transaction_by_hash(
                    //         "0x9cf1263523f8c2b715334ea92c78ab71623073a2aa842a33b55d24b00169b51a",
                    //     )
                    //     .unwrap()
                    //     .gas_used
                    //     .unwrap()
                    //     == 235299
                    // {
                    //     let filtered_block = filter_block(
                    //         &block,
                    //         &spending_model.ordered_nbhd.iter().collect::<Vec<_>>(),
                    //     );
                    //     println!("needle found");
                    //     println!("filtered block: {}", filtered_block);
                    //     println!("Branch: {:?}", &constr);
                    // }

                    found = true;
                    break;
                }
            }
            let mut nbhd_to_filter = spending_model.ordered_nbhd.iter().collect::<Vec<_>>();
            // if tx not in the filter, add it to the list
            nbhd_to_filter.push(&spending_model.tx.clone());
            let filtered_block = filter_block(
                &block,
                &spending_model.ordered_nbhd.iter().collect::<Vec<_>>(),
            );
            if !found
                && filtered_block
                    .get_transaction_by_hash(&spending_model.tx.tx_hash)
                    .is_some()
            {
                // should be a warning
                warn!("Block which didn't fit any branch: {:?}", filtered_block);
            }
        }
    }

    if_rewards
}

fn example_find_cycles() {
    let mut g: rustworkx_core::petgraph::Graph<String, String> = DiGraph::new();

    let name_a = "a".to_string();
    let name_b = "b".to_string();
    let mut name_to_idx: HashMap<String, rustworkx_core::petgraph::prelude::NodeIndex> =
        HashMap::new();
    name_to_idx.insert(name_a.clone(), g.add_node(name_a.clone()));
    name_to_idx.insert(name_b.clone(), g.add_node(name_b.clone()));

    g.add_edge(
        name_to_idx[&name_a],
        name_to_idx[&name_b],
        "a->b".to_string(),
    );
    g.add_edge(
        name_to_idx[&name_b],
        name_to_idx[&name_a],
        "b->a".to_string(),
    );

    let mut cycle_iter = johnson_simple_cycles(&g, None);

    while let Some(cycle) = cycle_iter.next(&g) {
        println!("{:?}", cycle);
    }
}

fn solver() -> Result<(), Box<dyn Error>> {
    // variables! {
    //     vars:
    //            a <= 1 (integer);
    //            2 <= b <= 4;
    // } // variables can also be added dynamically

    // now dinamically create many variables

    // exmample below
    // let mut problem = ProblemVariables::new();

    // let x = problem.add(variable().binary());

    // let mut var_vec: Vec<Variable> = Vec::new();

    // // stress test
    // for _i in 0..1000000 {
    //     var_vec.push(problem.add(variable().binary()));
    // }

    // let mut obj: Expression = 0.into();
    // let mut expr2: Expression = 0.into();

    // // now let's add all the variables to the expr

    // for i in 0..1000000 {
    //     obj += var_vec[i] * (i as f64);
    //     expr2 += var_vec[i] * (1000000 as f64 - i as f64);
    // }

    // let constr1 = constraint!(expr2 <= 100);
    // let constr_vec = vec![constr1];

    // let mut pb = problem
    //     .maximise(obj)
    //     .using(highs)
    //     .with_all(constr_vec)
    //     .solve()
    //     .unwrap();

    // for i in 0..1000000 {
    //     if pb.value(var_vec[i]) > 0.5 {
    //         println!("{} is taken", i);
    //     }
    // }

    Ok(())
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn Error>> {
    // exit for now
    // return Ok(());

    // it works, it creates models, and extracts the rules from the decision trees
    create_models()?;

    // let tx_a = "0xa".to_string();
    // let tx_b = "0xb".to_string();
    // let tx_pair_1 = TxPair::new(tx_a.clone(), tx_b.clone());
    // let tx_pair_2 = TxPair::new(tx_a.clone(), tx_b.clone());

    // let mut hash_map: HashSet<TxPair> = HashSet::new();
    // hash_map.insert(tx_pair_1);
    // hash_map.insert(tx_pair_2);

    // println!("{:?}", hash_map);

    // now find all cycles

    // println!("running solver");
    // solver();
    // println!("solver done");

    // let tx_a = Transaction::from_hash("0xa");
    // let tx_b = Transaction::from_hash("0xb");
    // let tx_c = Transaction::from_hash("0xc");

    // // a goes after some b, c
    // let constr_1 = tx_a_implies_some_taken(&tx_a, &[&tx_b, &tx_c], 1);

    // // b is included
    // let constr_2 = tx_a_excluded(&tx_c);

    // let mut ir = IfReward::new(vec![], 0);
    // ir.set_reward(23);
    // ir.add_constraint(constr_1);
    // ir.add_constraint(constr_2);

    // println!("{}", ir);

    Ok(())
}

fn read_rows_from_csv<T, P: AsRef<Path>>(path: P) -> Result<Vec<T>, Box<dyn Error>>
where
    T: for<'de> Deserialize<'de>,
{
    let path_ref = path.as_ref();
    let path_str = path_ref.to_string_lossy();

    // Create a file reader based on file extension
    let file = File::open(path_ref)?;

    // Use dynamic dispatch to create a reader that works for both types
    let reader: Box<dyn Read> = if path_str.ends_with(".gz") {
        Box::new(GzDecoder::new(file))
    } else {
        Box::new(file)
    };

    // Create a buffered reader
    let buf_reader = BufReader::new(reader);

    // Create the CSV reader from the buffered reader
    let mut csv_reader = ReaderBuilder::new().from_reader(buf_reader);

    // Parse records into the desired struct
    let mut rows: Vec<T> = Vec::new();
    for result in csv_reader.deserialize() {
        let row: T = result?;
        rows.push(row);
    }

    Ok(rows)
}
