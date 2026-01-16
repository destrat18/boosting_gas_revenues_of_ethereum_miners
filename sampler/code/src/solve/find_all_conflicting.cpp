#include <vector>
#include <set>
#include <map>
#include <algorithm>
#include <iostream>
#include <string>
#include <iterator>
#include <functional>


bool check_loop(const std::vector<std::pair<size_t, size_t>>& graph) {
    if (graph.empty()) {
        return false;
    }

    // Create adjacency list
    std::map<size_t, std::vector<size_t>> adj;
    for (const auto& edge : graph) {
        adj[edge.first].push_back(edge.second);
    }

    // 0 = not visited, 1 = in current DFS path, 2 = completely explored
    std::map<size_t, size_t> state;

    std::function<bool(size_t)> dfs = [&](size_t v) {
        state[v] = 1;  // Mark as being explored

        for (size_t u : adj[v]) {
            if (state[u] == 0) {  // Not visited
                if (dfs(u)) {
                    return true;
                }
            } else if (state[u] == 1) {  // Back edge found
                return true;
            }
            // If state[u] == 2, it's a forward edge or cross edge - ignore it
        }

        state[v] = 2;  // Mark as completely explored
        return false;
    };

    // Try DFS from each unvisited vertex
    for (const auto& vertex_pair : adj) {
        size_t v = vertex_pair.first;
        if (state[v] == 0 && dfs(v)) {
            return true;
        }
    }

    return false;
}



bool do_conflict(size_t tx1_idx, const std::vector<size_t>& nbhd1,
                size_t tx2_idx, const std::vector<size_t>& nbhd2) {
    
    bool have_common_tx_idx = false;
    for (const auto& tx : nbhd1) {
        for (const auto& tx2 : nbhd2) {
            if (tx == tx2) {
                have_common_tx_idx = true;
                break;
            }
        }
        if (have_common_tx_idx) {
            break;
        }
    }
    if (!have_common_tx_idx) {
        return false;
    }
    

    std::vector<std::pair<size_t, size_t>> graph;
    std::map<size_t, size_t> ref_count;

    // Find common transactions between neighborhoods
    std::set<size_t> set1(nbhd1.begin(), nbhd1.end());
    std::set<size_t> set2(nbhd2.begin(), nbhd2.end());
    std::set<size_t> common_set;
    std::set_intersection(set1.begin(), set1.end(), 
                         set2.begin(), set2.end(),
                         std::inserter(common_set, common_set.begin()));

    // Find position of transactions in neighborhoods
    auto tx1_pos = std::find(nbhd1.begin(), nbhd1.end(), tx1_idx);
    auto tx2_pos = std::find(nbhd2.begin(), nbhd2.end(), tx2_idx);
    

    // add all edges of the form nbhd1[0] <- nbhd1[1] <- ... <- nbhd1[tx1_pos]
    for (size_t i = 1; i <= tx1_pos - nbhd1.begin(); i++) {
        graph.push_back({nbhd1[i], nbhd1[i - 1]});
    }
    // each vertex in the prefix must be referenced
    for (size_t i = 0; i <= tx1_pos - nbhd1.begin(); i++) {
        ref_count[nbhd1[i]]++;
    }
    for (size_t i = 1; i <= tx2_pos - nbhd2.begin(); i++) {
        graph.push_back({nbhd2[i], nbhd2[i - 1]});
    }
    for (size_t i = 0; i <= tx2_pos - nbhd2.begin(); i++) {
        ref_count[nbhd2[i]]++;
    }

    // now we have the dangling edges, which, if referenced, also must be added to the graph
    // so we adding the link to the main_tx
    for (size_t i = tx1_pos - nbhd1.begin() + 1; i < nbhd1.size(); i++) {
        if (ref_count[nbhd1[i]] > 0) {
            graph.push_back({nbhd1[i], tx1_idx});
            ref_count[nbhd1[i]]++;
            ref_count[tx1_idx]++;
        }
    }
    for (size_t i = tx2_pos - nbhd2.begin() + 1; i < nbhd2.size(); i++) {
        if (ref_count[nbhd2[i]] > 0) {
            graph.push_back({nbhd2[i], tx2_idx});
            ref_count[nbhd2[i]]++;
            ref_count[tx2_idx]++;
        }
    }


    bool has_loop = check_loop(graph);
    return has_loop;
}

int main(int argc, char** argv) {

    std::freopen(argv[1], "r", stdin);

    size_t num_rows;
    std::cin >> num_rows;

    std::map<std::string, size_t> tx_to_idx;
    size_t next_idx = 0;

    std::vector<size_t> txs;
    std::vector<std::vector<size_t>> nbhds;

    // First pass: build index mapping
    for (size_t i = 0; i < num_rows; i++) {
        std::string tx;
        size_t n_nbhds;
        std::cin >> tx >> n_nbhds;

        // Add tx to mapping if not present
        if (tx_to_idx.find(tx) == tx_to_idx.end()) {
            tx_to_idx[tx] = next_idx++;
        }

        std::vector<size_t> nbhd;
        for (size_t j = 0; j < n_nbhds; j++) {
            std::string tx_str;
            std::cin >> tx_str;
            if (tx_to_idx.find(tx_str) == tx_to_idx.end()) {
                tx_to_idx[tx_str] = next_idx++;
            }
            nbhd.push_back(tx_to_idx[tx_str]);
        }

        txs.push_back(tx_to_idx[tx]);
        nbhds.push_back(nbhd);

        // Assert that tx is in nbhd
        if (std::find(nbhd.begin(), nbhd.end(), tx_to_idx[tx]) == nbhd.end()) {
            std::cerr << "Transaction " << tx << " not in neighborhood" << std::endl;
            return 1;
        }
    }


    std::vector<std::pair<size_t, size_t>> conflicts;

    unsigned long long num_comparisons = 0;
    for (size_t i = 0; i < num_rows; i++) {
        for (size_t j = i + 1; j < num_rows; j++) {
            num_comparisons++;
            if (num_comparisons % 1000000 == 0) {
            }
            if (do_conflict(txs[i], nbhds[i], txs[j], nbhds[j])) {
                conflicts.push_back({i, j});
            }
        }
    }

    for (const auto& conflict : conflicts) {
        std::cout << conflict.first << " " << conflict.second << std::endl;
    }

    return 0;
}
