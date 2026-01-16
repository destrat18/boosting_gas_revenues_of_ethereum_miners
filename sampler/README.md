## Sampler

The code is modular and it's possible to reach each sub-step separately. Below are the commands to perform each step for block number 21800000:

### Download block

```bash
python3 oem.py download --path test/21800000 -p ./data --url XXXX --block-number 21800000
```
This command downloads the necessary data for block number 21800000 and saves it to the specified path.

### Preprocess block

```bash
python3 oem.py preprocess test/21800000 -p ./data --url XXXX
```
This command preprocesses the downloaded data for block number 21800000.

### Sample Orders

```bash
python3 oem.py ordgen test/21800000 -p ./data --url XXXX -n 300
```
This command samples 300 random orders for block number 21800000. The sampling phase is crucial as it selects a subset of orders to be processed, which can help in reducing the computational load and focusing on a representative set of data.

### Execute Orders

```bash
python3 oem.py exec test/21800000 -p ./data --url XXXX --anvil --cache
```
This command executes the generated orders for block number 21800000 using the specified URL and cache.

### Aggregate Results

```bash
python3 oem.py aggregate test/21800000 -p ./data --url XXXX
```
This command aggregates the results of the executed orders for block number 21800000, making it ready for the solver phase.

