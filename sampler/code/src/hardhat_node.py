import threading
import subprocess
import sys 
import time
import logging
import os
logger = logging.getLogger(__name__)


class HardhatEnvironment:
    def __init__(self, 
                 ports, 
                 config_path, 
                 stdout_file_path=None, 
                 stderr_file_path=None,
                 need_trace=True):
        self.config_path = config_path
        self.ports = ports
        self.stdout_file_path = stdout_file_path
        self.stderr_file_path = stderr_file_path
        self.hardhat_processes = []
        self.log_files = []
        self.need_trace = need_trace

        # TODO: @Soroush instead of writing a new file, just have a different config file
        if not need_trace:
            logger.info("Config was ignored because trace was not needed")
            # create a new file notrace.hardhat.config.js in the folder where the config file is
            containing_folder = os.path.dirname(config_path)
            new_config_path = os.path.join(containing_folder, "notrace.hardhat.config.js")
            # check if the file already exists
            if not os.path.exists(new_config_path):

                to_write = """
                module.exports = {
                solidity: "0.8.25",
                networks:{
                    hardhat:{
                    throwOnTransactionFailures: false,
                    throwOnCallFailures: false,
                    chainId: 1,
                    mining: {
                        mempool: {
                        order: "fifo"
                        }
                    },
                    accounts: {
                        count: 2
                    }
                    }
                }
                };
                """             
                with open(new_config_path, "w") as f:
                    f.write(to_write)
            self.config_path = new_config_path

    def __enter__(self):
        for port in self.ports:
            # we allow 50 GB of memory for each hardhat node
            if self.need_trace:
                command = ["npx", "--node-arg=--max-old-space-size=50000", "hardhat", "node", "--trace", "--opcodes", "SSTORE", 
                        "--port", str(port), "--config", self.config_path]
            else:
                command = ["npx", "--node-arg=--max-old-space-size=50000", "hardhat", "node", 
                        "--port", str(port), "--config", self.config_path]
                

            if self.stdout_file_path:
                stdout_file = open(f"{self.stdout_file_path}-{port}.log", "a")
                self.log_files.append(stdout_file)
                stdout = stdout_file
            else:
                stdout = sys.stdout

            if self.stderr_file_path:
                stderr_file = open(f"{self.stderr_file_path}-{port}.log", "a")
                self.log_files.append(stderr_file)
                stderr = stderr_file
            else:
                stderr = sys.stderr

            logger.info(f"running command: {' '.join(command)}")
            process = subprocess.Popen(
                command,
                stdout=stdout,
                stderr=stderr,
            )
            self.hardhat_processes.append(process)
        
        # Wait for servers to initialize
        time.sleep(5)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        # free the resources no matter what 
        for process in self.hardhat_processes:
            try:
                process.terminate()
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                logger.error(f"Hardhat process {process.pid} did not terminate, killing it")
            finally:
                process.wait()
        
        for file in self.log_files:
            file.close()
