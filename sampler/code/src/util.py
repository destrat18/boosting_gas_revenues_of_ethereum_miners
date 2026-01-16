from decimal import Decimal


def decimal_to_hex(decimal_value):
    # Copilot wrote this function
    if not isinstance(decimal_value, Decimal):
        raise TypeError("Input must be a decimal.Decimal instance: {}".format(decimal_value))
    
    if decimal_value == 0:
        return "0x0"
    
    sign, digits, exponent = decimal_value.as_tuple()
    hex_value = ""
    value = sum(d * (10 ** i) for i, d in enumerate(digits[::-1])) * (10 ** exponent)
    
    while value > 0:
        hex_digit = value % 16
        if hex_digit < 10:
            hex_value = chr(hex_digit + 48) + hex_value
        else:
            hex_value = chr(hex_digit + 87) + hex_value
        value //= 16
    
    if sign:
        hex_value = "-" + hex_value
    
    return "0x" + hex_value


def hex_to_decimal(hex_value):
    if not isinstance(hex_value, str):
        raise TypeError("Input must be a string: {}".format(hex_value))

    if hex_value.startswith("0x"):
        hex_value = hex_value[2:]

    sign = 1
    if hex_value.startswith("-"):
        sign = -1
        hex_value = hex_value[1:]

    decimal_value = Decimal(0)
    for i, digit in enumerate(hex_value[::-1]):
        if '0' <= digit <= '9':
            decimal_value += Decimal(ord(digit) - 48) * (Decimal(16) ** i)
        elif 'a' <= digit <= 'f':
            decimal_value += Decimal(ord(digit) - 87) * (Decimal(16) ** i)
        elif 'A' <= digit <= 'F':
            decimal_value += Decimal(ord(digit) - 55) * (Decimal(16) ** i)
        else:
            raise ValueError("Invalid hex digit: {}".format(digit))

    return decimal_value * sign
