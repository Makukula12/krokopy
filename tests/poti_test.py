import time
from smbus2 import SMBus

ADDR = 0x68  # MCP3426 default I2C address
bus = SMBus(1)

# 16-bit, continuous, gain=1
CONFIG_16BIT_CH1 = 0b10011000  # CH1, continuous, 16-bit, gain=1
CONFIG_16BIT_CH2 = 0b10111000  # CH2, continuous, 16-bit, gain=1

def read_channel(config):
    # send config
    bus.write_byte(ADDR, config)
    # wait for conversion (~240ms for 16-bit continuous)
    time.sleep(0.25)
    # read 3 bytes: MSB, LSB, status
    data = bus.read_i2c_block_data(ADDR, 0, 3)
    raw = (data[0] << 8) | data[1]
    if raw > 32767:
        raw -= 65536
    voltage = raw * 3.3 / 32768  # scale to 0-3.3V potentiometer
    percent = voltage / 3.3 * 100
    return raw, voltage, percent

print("Reading MCP3426 (16-bit, channels 1 & 2)...")

while True:
    raw1, volt1, pct1 = read_channel(CONFIG_16BIT_CH1)
    raw2, volt2, pct2 = read_channel(CONFIG_16BIT_CH2)
    
    print(f"CH1 | Raw: {raw1:6d}  Voltage: {volt1:0.4f} V  Percent: {pct1:0.1f}%")
    print(f"CH2 | Raw: {raw2:6d}  Voltage: {volt2:0.4f} V  Percent: {pct2:0.1f}%")
    print("-" * 50)
    time.sleep(0.2)
