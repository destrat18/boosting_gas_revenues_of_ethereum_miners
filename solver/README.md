### Requirements 

1. Operating system: Linux or MacOS
2. Docker


### Building the Artifacts

```bash
bash build.sh
```

### Testing 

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

which is the optimal block solution

### Organization

1. `./solver/` contains the solver
2. `./test/` contains test pools and samples 

