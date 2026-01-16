# Boosting Gas Revenues of Ethereum Miners 

This tool is a project designed to optimize transaction-fee revenues for Ethereum miners. This tool includes two main phases: Sampler and Solver.

The purpose of this README is to provide an overview of the project and instructions on how to run the code for the submission data availability section. Due to the limitations of the Anonymous GitHub Service, we only provide a toy example for the solver, as the full dataset is too large. We will submit the project with the full dataset and more detailed instructions during Artifact Evaluation.

## Requirements
We have prepared a Dockerfile to build images for each part and install the required dependencies.

1. Operating System: Linux or macOS
2. Docker

## Sampler
The sampler is a crucial component responsible for preprocessing transaction pools, generating random orders, executing those orders, and aggregating results for the solving phase. To ensure optimal performance, the sampler requires a locally running Ethereum node and a high-speed internet connection. We utilized [Erigon](XXXX) for this purpose, which demands substantial resources: at least 400GB of storage and 64GB of RAM, and requires around 12 hours to sync.

Given the complexity of the setup, during Artifact Evaluation, we will provide the necessary sampling results to ensure the solver functions effectively. For transparency and completeness, we include the current version of the sampler for reference. This allows to understand the preprocessing steps and the methodology used to generate the dataset.

## Solver

### Building the Image
To build the solver artifacts, run the following command:

```bash
bash cd solver
```

```bash
bash build.sh
```

### Testing
To test the solver, execute the following command:

```bash
bash run.sh ./test/running-example/samples-test.csv.gz ./test/running-example/pool-test.csv.gz
```

The test is expected to output:

```
0x3
0x6
0x1
0x5
0x2
0x4
```

which represents the optimal block solution.

### Organization
1. `./solver/` contains the solver.
2. `./test/` contains test pools and samples.

## Additional Information
For more detailed instructions and information about the project, please refer to the following documents:
- [sampler/README.md](sampler/README.md)
- [solver/README.md](solver/README.md)
