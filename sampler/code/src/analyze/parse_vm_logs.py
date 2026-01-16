from typing import List, Tuple, Dict
from dataclasses import dataclass

def is_zero_value(value: str) -> bool:
    """Check if a hex string represents zero, handling different formats."""
    if not value:
        return True
    # Remove '0x' prefix if present and strip leading zeros
    cleaned_value = value.lower().replace('0x', '').lstrip('0')
    return not cleaned_value

@dataclass
class Call:
    type: str
    timestamp: str
    data: Dict

def get_read_write_pay_lists(calls: List[Dict]) -> Tuple[List[Tuple[str, str]], List[Tuple[str, str]], List[str]]:
    read_list = []
    write_list = []
    pay_list = []
    
    # Stack to track contract addresses during calls
    call_stack = []
    
    call_order = 0
    for call in calls:
        call_order += 1

        if call["type"] == "CALL_START" and "to" in call["data"]:
            # first, maintain the invariants 
            is_static = call["data"]["isStatic"]
            caller = call["data"]["caller"]
            to_address = call["data"]["to"]
            value = call["data"]["value"]
            if is_static:
                contract_addr = call_stack[-1] if call_stack else caller
            else:
                contract_addr = to_address
            call_stack.append(contract_addr)

            # Handle payments - check if value is non-zero
            if value and not is_zero_value(value):
                if to_address not in pay_list:  # Optional: only add if not already in list
                    pay_list.append((caller, to_address, value, call_order))
        elif call["type"] == "CALL_END":
            if call_stack:
                call_stack.pop()
        elif call["type"] == "SLOAD_REQUEST":
            if call_stack:
                contract_addr = call_stack[-1]
                storage_key = call["data"]["key"]
                read_list.append((contract_addr, storage_key, None, call_order))
        elif call["type"] == "SLOAD_RESULT":
            call_order -= 1 # not a call but a result

            result_value = call["data"]["value"]
            if read_list and read_list[-1][2] is None:
                read_list[-1] = (read_list[-1][0], read_list[-1][1], result_value, read_list[-1][3])
        
        elif call["type"] == "SSTORE":
            if call_stack:
                contract_addr = call_stack[-1]
                storage_key = call["data"]["key"]
                value = call["data"]["value"]
                write_list.append((contract_addr, storage_key, value, call_order))

    return read_list, write_list, pay_list

