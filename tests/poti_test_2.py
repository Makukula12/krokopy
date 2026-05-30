import time
from smbus2 import SMBus

ADDR = 0x68  # default MCP3426 address

bus = SMBus(1)

# MCP3426 configs for channels 1 & 2, continuous, gain=1
# format: RDY | CH1-CH2 | MODE | RESOLUTION | PGA
# RDY=1 triggers new conversion in continuous mode

CHANNELS = {
    1: 0b10010000,  # CH1, continuous, 16-bit default
    2: 0b10110000,  # CH2, continuous, 16-bit default
}

RESOLUTIONS = {
    "12bit": 0b00000000,
    "14bit": 0b00000100,
    "16bit": 0b00001000,
    "18bit": 0b00001100,
}

def decode_adc(data, resolution):
    """Decode raw bytes to signed int"""
    if resolution == "18bit":
        # 3 data bytes: MSB, CSB, LSB (18-bit uses 3 MSB of LSB)
        raw = (data[0] << 16) | (data[1] << 8) | data[2]
        # 18-bit signed
        if raw >= (1 << 17):
            raw -= 1 << 18
        return raw
    else:
        # 12/14/16-bit: 2 data bytes
        raw = (data[0] << 8) | data[1]
        max_raw = 1 << {"12bit":12,"14bit":14,"16bit":16}[resolution]
        if raw >= max_raw // 2:
            raw -= max_raw
        return raw

def get_voltage(raw, resolution):
    # full-scale voltage depends on PGA and resolution; assume PGA=1, FS=±2.048V
    fs = 2.048
    bits = {"12bit":12,"14bit":14,"16bit":16,"18bit":18}[resolution]
    return raw * fs / (2**(bits-1))

print("Starting MCP3426 diagnostic...")

while True:
    for ch, ch_cfg in CHANNELS.items():
        print(f"\n=== Channel {ch} ===")
        for res_name, res_bits in RESOLUTIONS.items():
            config = (ch_cfg & 0b11110011) | res_bits  # merge resolution
            bus.write_byte(ADDR, config)

            # Wait for conversion: 16-bit: 240ms, 18-bit: 720ms
            wait_time = {"12bit":0.02, "14bit":0.06, "16bit":0.24, "18bit":0.72}[res_name]
            time.sleep(wait_time)

            if res_name == "18bit":
                nbytes = 3
            else:
                nbytes = 3  # MCP3426 always returns 2 data + 1 status byte
            data = bus.read_i2c_block_data(ADDR, 0, nbytes)

            raw = decode_adc(data, res_name)
            voltage = get_voltage(raw, res_name)

            print(f"{res_name:5s} | bytes={data} raw={raw:6d} voltage={voltage:0.4f}V")
        break

    time.sleep(0.5)
