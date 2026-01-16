time (seq 21810500 21811000 | xargs -n 1 -P 32 -I % python3 oem.py download --path lcpu1/% -p /csproject/shen_eth/pixiu/data_lcpu1 --block-number %)


time (seq 21810500 21811000 | xargs -P 32 -I % python3 oem.py preprocess lcpu1/% -p /csproject/shen_eth/pixiu/data_lcpu1 --url XXXX)


time (seq 21810500 21811000 | xargs -n 1 -P 32 -I % echo %)