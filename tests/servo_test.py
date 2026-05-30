import time
import board
import busio
from adafruit_pca9685 import PCA9685


class Servo:
    def __init__(self, channel, min_us=500, max_us=2500, freq=50):
        self.channel = channel
        self.freq = freq

        # convert microseconds to PCA9685 ticks
        period_us = 1000000 // freq      # 20,000 us at 50 Hz
        self.min_tick = (min_us * 4096) // period_us
        self.max_tick = (max_us * 4096) // period_us

    def set_angle(self, angle):
        angle = max(0, min(180, angle))

        tick = self.min_tick + (angle * (self.max_tick - self.min_tick) // 180)

        # convert 12-bit tick to 16-bit duty_cycle expected by library
        self.channel.duty_cycle = tick << 4


# I2C setup
i2c = busio.I2C(board.SCL, board.SDA)

# PCA9685 setup
pca = PCA9685(i2c)
pca.frequency = 50

servo = Servo(pca.channels[0])

servo.set_angle(0)
time.sleep(1)
servo.set_angle(90)
time.sleep(1)
servo.set_angle(180)
time.sleep(1)
servo.set_angle(90)
time.sleep(10)

while True:

    # forward sweep
    for angle in range(0, 181, 2):
        servo.set_angle(angle)
        time.sleep(0.010)

    # backward sweep
    for angle in range(180, -1, -2):
        servo.set_angle(angle)
        time.sleep(0.010)
